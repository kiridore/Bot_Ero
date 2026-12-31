"""群体收藏册：只排印离线投影与封存快照，不复制站内页面和资源。"""
import base64
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from html import escape
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from core.yearbook_format import ASSET
from scripts.prepare_yearbook import checked, folded, local, require
from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.release import atomic, digest, display, opaque


_STYLE = """
*{box-sizing:border-box}body{margin:auto;max-width:54rem;background:#f6f0df;color:#214b40;
font:17px/1.8 'Microsoft YaHei','PingFang SC',sans-serif;overflow-wrap:anywhere}
header,section,footer{padding:clamp(20px,6vw,60px);background:#fffbef;border-bottom:1px solid #dac697}
header,footer{text-align:center;color:#ffe5a8;background:linear-gradient(110deg,#18372f,#29594a 65%,#17362e);
outline:3px double #d5b774;outline-offset:-13px}header{padding-block:12vh}
header img{width:9rem}h1,h2,h3,b,footer{font-family:Georgia,'Songti SC',SimSun,serif}
h1,h2,b{line-height:1.35}h1{font-size:clamp(28px,5vw,46px)}h2{font-size:1.7em;margin:0 0 1em}
b{font-size:2em;color:#a35032}header b{color:inherit;font-size:clamp(72px,12vw,116px)}
nav{display:flex;flex-wrap:wrap;justify-content:center;gap:.5em;padding:1em}a{color:inherit;padding:.4em .7em}
a:hover,a:focus-visible{background:#214b40;color:#fff}small{color:#5e624f}article{padding:1em 0;border-top:1px solid #dac697}
article p{white-space:pre-wrap;margin:.25em 0}article img{display:block;max-width:100%;max-height:20rem;margin:1em auto}
label{padding:.55em .25em;cursor:pointer}input{accent-color:#214b40}input:checked+label{font-weight:bold}
#messages:checked~.speakers,#speakers:checked~.messages{display:none}
.row{display:grid;grid-template-columns:4.5em 1fr auto;gap:.5em;align-items:center;font-variant-numeric:tabular-nums}
i{height:.68em;background:linear-gradient(to right,#2e6a58,#8daa79);border-radius:0 8px 8px 0}
.cloud{text-align:center;line-height:1.4}.cloud span{display:inline-block;max-width:100%;margin:.2em}
.cloud span:nth-child(3n+1){color:#a35032}.cloud span:nth-child(4n+2){color:#426688}.cloud small{font:14px sans-serif}
.gallery{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,140px),1fr));gap:1em}
.gallery img{width:100%;height:10em;object-fit:contain;background:#f6f0df;padding:.3em}
@page{size:A4;margin:16mm} @media print{
body{font-size:11pt;background:white;print-color-adjust:exact;-webkit-print-color-adjust:exact}
header{height:260mm;padding-top:54mm}header b{font-size:80pt}header img{width:36mm}
header{break-after:page}section{padding:8mm 6mm}#months,#bot{break-inside:avoid}nav,a,label,input{display:none}
#messages:checked~.speakers,#speakers:checked~.messages{display:block}
h2,h3{break-after:avoid}article,img,.row,footer{break-inside:avoid}footer{margin-top:10mm}
}
"""


def _picture(raw: bytes, alt: str, limit: int) -> str:
    # 只取重编码的静帧；HTML 不携带原文件、图像注释或自动播放的动图。
    with Image.open(BytesIO(raw), formats=('JPEG', 'PNG', 'GIF', 'WEBP', 'BMP')) as im:
        require(im.width * im.height <= 16_000_000, '收藏图片尺寸过大')
        pixels = ImageOps.exif_transpose(im).convert('RGBA')
    pixels.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    pixels.info.clear()
    buf = BytesIO()
    pixels.save(buf, 'PNG')
    return f'<img alt="{alt}" src="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}" />'


def _bars(months, counts, key, title):
    maximum = max((counts.get(m, {}).get(key, 0) for m in months), default=0)
    rows = []
    for month in sorted(months):
        n = counts.get(month, {}).get(key, 0)
        rows.append(f'<div class="row">{int(month[5:])} 月'
                    f'<i style="width:{100*n/(maximum or 1):.3f}%"></i>{n:,}</div>')
    return f'<div class="{key}"><h3>{title}</h3>{"".join(rows)}</div>'


def _html(ctx: BookContext, snapshot: dict) -> bytes:
    stats = ctx.stats
    members, bot, months = stats['members'], stats['bot'], stats['months']
    start, cutoff = local(stats['start_ms']), local(stats['cutoff_ms'])
    require(start.year == cutoff.year == 2026 and start <= cutoff, '群聊统计范围不符')
    logo = (Path(__file__).resolve().parents[2] / 'webapp/static/yearbook-logo.png').read_bytes()
    chapters = []
    aliases = {folded(name) for name in ctx.sources.get('aliases', [])} - {''}

    def text(value):
        safe = display(value, ctx.identities)
        if aliases:
            normalized = folded(safe)
            require(not any(name in normalized for name in aliases), '收藏正文需复核，不能出包')
        return escape(safe)

    def chapter(key, title, content):
        if content:
            chapters.append((key, title, content))

    chapter('months', '群聊的节拍', f'''
        <p><b>{members['speakers']:,}</b> 位群友在 <b>{members['active_days']:,}</b> 天里发了 <b>{members['messages']:,}</b> 条消息。</p>
        <p><small>北京时间 {start:%Y-%m-%d %H:%M:%S} 至 {cutoff:%Y-%m-%d %H:%M:%S}。群友统计不含小埃。</small></p>
        <input id="messages" type="radio" name="metric" checked><label for="messages">消息量</label>
        <input id="speakers" type="radio" name="metric"><label for="speakers">发言人数</label>
        {_bars(months, members['months'], 'messages', '每月消息 · 条')}
        {_bars(months, members['months'], 'speakers', '当月不同发言者 · 人')}''')
    words = Counter(ctx.facts.get('words_offline', {})).most_common(300)
    if words:
        cloud = ''.join(f'<span style="font-size:{1+1.6*(n/words[0][1])**.5:.2f}em">'
                        f'{text(word)} <small>{n:,} 次</small></span>' for word, n in words)
        chapter('words', '我们常说的话', f'<div class="cloud">{cloud}</div>')
    pictures = ''.join(_picture(raw, f'收藏图 {i}', 768) for i, raw in enumerate(ctx.offline_images.values(), 1))
    if pictures:
        chapter('pictures', '表情和画面', f'<div class="gallery">{pictures}</div>')
    excerpts = []
    for clip in ctx.offline_clips:
        # 每段仅摘一则文字，不还原整段回放、引用链或发言顺序。
        for msg in clip['messages']:
            if msg['text'].strip():
                excerpts.append(f'<article><strong>{text(msg["nickname"])}</strong><p>{text(msg["text"])}</p></article>')
                break
    chapter('quotes', '那天，有人说', ''.join(excerpts))
    awards = {}
    for uid, names in ctx.facts.get('wins_offline', {}).items():
        for award in names:
            awards.setdefault(award, []).append(text(ctx.names[uid]))
    chapter('awards', '年度颁奖典礼', ''.join(f'<article><strong>{text(award)}</strong> · {"、".join(names)}</article>'
                                          for award, names in awards.items()))
    requests = Counter()
    for counts in ctx.facts.get('bot_counts', {}).values():
        requests.update(counts)
    usage = ''
    if requests:
        usage = (f'<p>大家发出了 <b>{requests.total():,}</b> 条可核实的指令请求，'
                 f'涉及 {len(requests)} 种功能。请求数不等于成功次数。</p>')
    chapter('bot', '小埃的 2026', f'''
        <p>在群里发过消息的 <b>{bot['active_days']:,}</b> 天里，小埃留下了 <b>{bot['messages']:,}</b> 条消息。</p>
        {usage}{_bars(months, bot['months'], 'messages', '小埃的月历 · 消息条数')}''')
    wall = []
    for item in snapshot['items']:
        require(item.keys() == {'signature', 'text', 'image_base64'} and 1 <= len(item['text']) <= 1000, '封存留言格式不符')
        image = _picture(base64.b64decode(item['image_base64'], validate=True), '留言配图', 1280) if item['image_base64'] else ''
        wall.append(f'<article><strong>{text(item["signature"])}</strong><p>{text(item["text"])}</p>{image}</article>')
    chapter('wall', '写在年末的留言', ''.join(wall))
    links = ''.join(f'<a href="#{key}">{title}</a>' for key, title, _ in chapters)
    pages = ''.join(f'<section id="{key}"><h2>{title}</h2>{body}<p><a href="#toc">回到目录 ↑</a></p></section>'
                    for key, title, body in chapters)
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>板油还不可以休息哦 · 2026 年度回顾</title><style>{_STYLE}</style></head>
<body><header>{_picture(logo, '小埃', 384)}<h1>板油还不可以休息哦</h1><b>2026</b>
<p>年 度 回 顾　·　群 体 收 藏 版</p><p>群聊数据截至北京时间<br>{cutoff:%Y-%m-%d %H:%M:%S}</p></header>
<nav id="toc" aria-label="目录">{links}</nav><main>{pages}</main>
<footer>今年辛苦了，现在可以休息一下哦</footer></body></html>'''.encode()


_PRINT = '''
import sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser = p.chromium.launch()
    try:
        page = browser.new_page(offline=True, java_script_enabled=False)
        page.set_content(sys.stdin.buffer.read().decode('utf-8'))
        sys.stdout.buffer.write(page.pdf(prefer_css_page_size=True, print_background=True))
    finally:
        browser.close()
'''


def _pdf(html: bytes) -> bytes:
    # 制作机允许 Playwright 在独立的 Python 3.13 环境；不把本机文件名交给浏览器。
    python = [sys.executable]
    if os.name == 'nt' and importlib.util.find_spec('playwright') is None:
        python = ['py', '-3.13']
    try:
        result = subprocess.run([*python, '-c', _PRINT], input=html, capture_output=True, timeout=180)
    except subprocess.TimeoutExpired:
        raise ValueError('收藏册排印超时，请核对图片数量和大小') from None
    require(result.returncode == 0 and result.stdout.startswith(b'%PDF-') and result.stdout.rstrip().endswith(b'%%EOF'),
            '收藏册排印失败，请检查本机 Playwright、Chromium 和中文字体')
    return result.stdout


def create(ctx: BookContext, snapshot: dict, target: Path, revision: str) -> str:
    require(ASSET.fullmatch(revision) and isinstance(snapshot, dict) and snapshot.keys() == {'year', 'revision', 'items'}
            and snapshot['year'] == 2026 and isinstance(snapshot['revision'], str) and ASSET.fullmatch(snapshot['revision'])
            and isinstance(snapshot['items'], list), '需要本年已封存的留言快照和来源版次')
    target = checked(target)
    target.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=target))
    try:
        html = _html(ctx, snapshot)
        files = {'book.html': html, 'book.pdf': _pdf(html)}
        for name, raw in files.items():
            (stage / name).write_bytes(raw)
        atomic(stage / 'manifest.json', dict(format=1, year=2026, build=opaque(), revision=revision,
               cutoff_ms=ctx.stats['cutoff_ms'], seal=snapshot['revision'], snapshot_sha256=fingerprint(snapshot),
               files={name: digest(raw) for name, raw in files.items()}))
        # 操作人独立核对目录编号；上传时同时替换文件和清单也会改变此编号。
        key = digest((stage / 'manifest.json').read_bytes())[:32]
        stage.rename(target / key)
    except BaseException:
        shutil.rmtree(stage)
        raise
    return key
