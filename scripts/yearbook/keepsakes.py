"""年报纪念品：制作机排印，交付层仅组合经许可的像素，不向读者下发排印图层。"""
from collections import Counter
from contextlib import ExitStack
from functools import lru_cache
from io import BytesIO
from math import ceil, cos, pi, sin
from pathlib import Path
from random import Random
from secrets import token_hex

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps

from core.title_defs import TITLE_DEFS
from core.yearbook_format import REPORT, SCORE_HEIGHT, SCORE_NAMES, SCORE_TITLES, TEMPLATES
from scripts.prepare_yearbook import local
from scripts.yearbook.edition_context import BookContext


_SIZE = (1440, 2124)
_PINE, _PAPER, _RUST = '#254b40', '#fff9ec', '#a64930'
_COLORS = ('#f6dfaa', _PINE, '#fff2d2')
_SONG, _HEI, _KAI, _NUM = 'simsun.ttc', 'msyh.ttc', 'simkai.ttf', 'georgia.ttf'
_NAME = '板油还不可以休息哦 · 年度回顾'


@lru_cache(maxsize=180)
def _font(face, size):
    latin = face.startswith('georgia')
    for name in (face, 'DejaVuSerif.ttf' if latin else 'NotoSerifCJK-Regular.ttc',
                 'NotoSansCJK-Regular.ttc', 'msyh.ttc', 'wqy-zenhei.ttc', 'PingFang.ttc'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    raise ValueError('制作年度纪念品需要本地中文字体。')


def _text(im, text, x, y, size, width, color, face=_SONG, *, left=False, bold=False):
    """按实际墨迹边界居中；极长昵称等比收小，不省略姓名。"""
    text = ' '.join(text.split())
    if not text:
        return
    stroke = int(bold)
    font = _font(face, size)
    a, b, c, d = font.getbbox(text, stroke_width=stroke)
    # 字形栅格化会取整，按比例估算后仍可能超出数个像素。
    while c - a > width and size > 1:
        size = max(1, int(size * (width-4) / (c - a)))
        font = _font(face, size)
        a, b, c, d = font.getbbox(text, stroke_width=stroke)
    if c - a > width:
        raise ValueError('排印文字过长，请核对纪念品。')
    ImageDraw.Draw(im).text((x-a if left else x-(a+c)//2, y-(b+d)//2), text, fill=color,
                            font=font, stroke_width=stroke)


def _png(im):
    out = BytesIO()
    im.save(out, 'PNG', compress_level=3)
    return out.getvalue()


def score_sheet():
    im = Image.new('RGB', (1080, SCORE_HEIGHT), '#faf5e6')
    draw = ImageDraw.Draw(im)
    pine, gold = '#17483c', '#a37636'
    draw.rectangle((34, 34, 1046, 1316), outline=gold, width=3)
    draw.rectangle((48, 48, 1032, 1302), outline=gold)
    for y in (566, 1014):
        draw.line((160, y, 920, y), fill=gold, width=2)
    _text(im, '2026 / 年度回忆挑战', 540, 154, 46, 900, gold, _HEI)
    _text(im, '本局答对', 540, 482, 40, 900, pine, _HEI)
    _text(im, '纪 念 称 号', 540, 1094, 34, 900, gold, _HEI)
    for i, title in enumerate(SCORE_TITLES):
        _text(im, title, 540, 1400 + 100*i, 66, 900, pine, _HEI)
    for i, name in enumerate(SCORE_NAMES.values(), len(SCORE_TITLES)):
        _text(im, name, 180, 1400 + 100*i, 46, 420, pine, _HEI, left=True)
    for i, char in enumerate('0123456789/'):
        _text(im, char, 49 + 98*i, SCORE_HEIGHT-100, 150, 96, pine, _HEI)
    return _png(im)


def _place(im, raw, x, y, width, height, *, circle=False):
    with Image.open(BytesIO(raw)) as src:
        thumb = ImageOps.contain(src.convert('RGBA'), (width, height), Image.Resampling.LANCZOS)
    if circle:
        mask = Image.new('L', thumb.size)
        ImageDraw.Draw(mask).ellipse((0, 0, thumb.width-1, thumb.height-1), 255)
        thumb.paste((0, 0, 0, 0), mask=ImageOps.invert(mask))
    im.paste(thumb, (x-thumb.width//2, y-thumb.height//2), thumb)


@lru_cache(maxsize=1)
def _logo():
    return (Path(__file__).resolve().parents[2] / 'webapp/static/yearbook-logo.png').read_bytes()


def _shade(im, stops):
    draw = ImageDraw.Draw(im)
    for (a, start), (b, end) in zip(stops, stops[1:]):
        colors = list(zip(ImageColor.getrgb(start), ImageColor.getrgb(end)))
        for y in range(a, b):
            color = tuple(round(s+(e-s)*(y-a)/(b-a)) for s, e in colors)
            draw.line((0, y, im.width, y), color)


def _night():
    """临水小城。灯心和灯线取自同一条二次曲线，场景不随读者或显隐变化。"""
    im = Image.new('RGB', _SIZE)
    _shade(im, [(0, '#101f2e'), (710, '#143642'), (1100, '#28585e'), (1350, '#63908b'),
                (1520, '#ffb777'), (1530, '#497673'), (1710, '#235158'), (1960, '#102c36')])
    draw = ImageDraw.Draw(im, 'RGBA')
    rng = Random(1997)

    def glow(x, y, radius):
        for i in range(36, 0, -1):
            r = radius*i//36
            draw.ellipse((x-r, y-r, x+r, y+r), (255, 205, 128, 1+(36-i)//2))

    for i in range(150):
        x, y = rng.randrange(1440), rng.randrange(1110)
        if (x < 880 and y < 485) or (x < 1360 and 520 < y < 1090):
            continue
        r = rng.randint(1, 4)
        draw.ellipse((x-r, y-r, x+r, y+r), (255, 235, 185, rng.randrange(100, 230)))
        if i % 7 == 0:
            draw.line((x-9, y, x+9, y), '#ffe9b6', 2)
            draw.line((x, y-14, x, y+14), '#ffe9b6', 2)
    glow(1134, 350, 410)
    draw.ellipse((990, 206, 1278, 494), '#ffda97')
    for i in range(130, 0, -1):
        draw.ellipse((1117-i, 327-i, 1117+i, 327+i), (255, 250, 210, 4))
    draw.polygon([(930, 481), (1440, 437), (1440, 454)], '#f4c98988')
    draw.polygon([(1122, 511), (1440, 482), (1440, 496)], '#f4c98988')
    draw.polygon([(836, 220), (1140, 73), (900, 196)], '#fff2cfbb')
    draw.line((114, 483, 789, 483), '#e9c89588', 2)
    draw.polygon([(802, 483), (816, 474), (831, 483), (816, 492)], '#e9c895')
    draw.polygon([(0, 1290), (370, 1364), (510, 1337), (805, 1404), (1290, 1280),
                  (1440, 1302), (1440, 1528), (0, 1528)], '#547477')
    x = 0
    while x < 1440:
        w, y = rng.randrange(23, 68), rng.randrange(1337, 1510)
        draw.rectangle((x, y, x+w, 1526), rng.choice(('#526e70', '#607b7a', '#416064')))
        for j in range(y+11, 1517, 19):
            for k in range(x+6, x+w-3, 14):
                if rng.random() < .36:
                    draw.line((k, j, k+5, j), '#fed185', 7)
        x += w+3
    for x in (423, 729):
        draw.line((x, 1280, x, 1520), '#313e3e', 15)
        draw.ellipse((x-8, 1272, x+8, 1288), '#ffdb90')
    for x in range(190, 956):
        t = (x-423)/306
        y = int(1290+575*t*(1-t)) if 0 <= t <= 1 else 1290+int(230*(1-.4**(2*min(abs(t), abs(t-1)))))
        draw.line((x, y, x, y+6), '#313e3e')
        if x % 40 == 0:
            draw.line((x, y, x, 1520), '#313e3e', 3)
    draw.line((0, 1520, 1440, 1520), '#273c41', 14)
    for x in range(0, 1440, 21):
        draw.line((x, 1525, x+8, 1525), '#fed185', 5)
    for i in range(350):
        x, y = rng.randrange(1440), rng.randrange(1540, 1900)
        draw.line((x, y, x+rng.randrange(4, 69), y), '#99cfc149', 3)
    for center in (96, 206, 420, 723, 773, 905, 1008, 1191, 1314):
        for i in range(32):
            v = int(rng.random()**2*280)
            x = center+rng.uniform(-1, 1)*(10+v*.22)
            draw.line((x, 1540+v, x+rng.randrange(3, 43), 1540+v), (255, 190, 107, 205-v//2), 3+i%4)
    for x, y, w in [(-34, 1275, 188), (147, 1400, 124), (271, 1470, 92), (890, 1490, 92),
                    (978, 1420, 123), (1110, 1355, 178), (1294, 1230, 240)]:
        draw.rectangle((x, y, x+w, 1549), '#1d4449')
        draw.rectangle((x+.57*w, y, x+w, 1549), '#173639')
        roof = [(x-9, y), (x+.24*w, y-.22*w), (x+.8*w, y-.22*w), (x+w+9, y)]
        draw.polygon(roof, '#142d34')
        draw.line(roof[:3], '#f3b974', 4)
        for j in range(y+w//6, 1530-w//6, w//3):
            for k in (.1, .33, .62, .8):
                draw.rectangle((x+w*k, j, x+w*(k+.105), j+w*.16), rng.choice(('#ffce83', '#ffbe67', '#345858')))
            draw.line((x, j+w*.22, x+w, j+w*.22), '#112d32', 5)
    draw.polygon([(0, 1540), (286, 1540), (457, 1581), (0, 1616)], '#102932')
    draw.polygon([(1440, 1550), (928, 1550), (814, 1600), (1440, 1640)], '#102932')

    def cord(x):
        t = (x+60)/1560
        return round(1176+372*t-441*t*t)

    draw.line([(x, cord(x)) for x in range(1440)], '#111f27dc', 6)
    for x in (9, 147, 285, 432, 597, 774, 942, 1110, 1269, 1413):
        y = cord(x)
        glow(x, y, 67)
        draw.ellipse((x-10, y-10, x+10, y+10), '#ffe1a6')
    shade = '#0b202a'
    draw.rectangle((0, 1902, 1440, 2124), shade)
    draw.rectangle((0, 1716, 1440, 1740), shade)
    draw.line((0, 1715, 1440, 1715), '#c38e52', 5)
    for x in range(54, 1440, 162):
        draw.rectangle((x, 1737, x+21, 1904), shade)
    draw.line((0, 1902, 1440, 1902), '#cfab6b', 2)
    # 河岸栏杆上的猫与近景苇叶。
    draw.ellipse((951, 1610, 1097, 1740), shade)
    ears = [(967, 1648), (994, 1591), (990, 1530), (1024, 1556), (1069, 1556), (1096, 1526), (1091, 1635)]
    draw.polygon(ears, shade)
    draw.line(ears[:6], '#ffd68d', 4)
    draw.line([(995, 1695), (950, 1717), (931, 1746), (922, 1792), (905, 1810), (879, 1814)], shade, 22)
    for x, direction in ((43, 1), (192, 1), (1410, -1)):
        draw.line((x, 1950, x+18*direction, 1660), shade, 7)
        for i in range(4):
            y = 1880-60*i
            w = (120-i*8)*direction*(-1)**i
            draw.polygon([(x+10, y), (x+w*.4, y-76), (x+w, y-91), (x+w*.61, y-38)], shade)
    return im


def _background(index):
    ink = _COLORS[index]
    if index == 2:
        im = _night()
        _text(im, '2026', 108, 209, 218, 700, '#ffe5ae', _NUM, left=True)
        _text(im, _NAME, 114, 392, 55, 811, ink, left=True, bold=True)
    else:
        im = Image.new('RGBA', _SIZE, _PAPER)
        draw = ImageDraw.Draw(im)
        if index == 0:
            _shade(im, [(0, '#416454'), (2124, '#18382f')])
            draw.rectangle((0, 0, 1439, 2123), outline='#244637', width=43)
            draw.rectangle((43, 43, 1396, 2080), outline='#c5b479', width=3)
            for y in (1352, 1722):
                draw.line((95, y, 1345, y), ink, 3)
        else:
            draw.rectangle((0, 0, 1440, 510), '#ae5538')
            for x in (0, 1440):
                draw.ellipse((x-46, 1520, x+46, 1612), (0, 0, 0, 0))
            for y in (1280, 1637):
                for x in range(90, 1344, 17):
                    draw.line((x, y, x+10, y), ink, 3)
            with Image.open(Path(__file__).with_name('ticket-barcode.png')) as barcode:
                im.alpha_composite(barcode.resize((712, 152), Image.Resampling.NEAREST), (364, 1670))
        _text(im, _NAME, 720, 204 if not index else 124, 55, 1150, _PAPER if index else ink, bold=True)
        _text(im, '2026', 720, 416 if not index else 312, 199, 1100, _PAPER if index else ink, 'georgiai.ttf')
    return im


def _portrait(index, name, avatar, award):
    im = Image.new('RGBA', _SIZE)
    draw = ImageDraw.Draw(im)
    ink = _COLORS[index]
    x, y, radius = [(720, 735, 145), (720, 705, 145), (235, 679, 121)][index]
    draw.ellipse((x-radius, y-radius, x+radius, y+radius), outline=ink, width=3)
    if avatar:
        _place(im, avatar, x, y, radius*2-25, radius*2-25, circle=True)
    else:
        # 无可核实头像时使用装饰纹，不杜撰读者肖像。
        for i in range(8):
            angle = i*pi/4
            draw.line((x, y, x+cos(angle)*radius*.72, y+sin(angle)*radius*.72), ink, 5)
        draw.ellipse((x-29, y-29, x+29, y+29), ink)
    if index == 2:
        _text(im, name, 417, 601, 105, 920, ink, left=True, bold=True)
    else:
        _text(im, name, 720, 1037 if index == 0 else 982, 107, 1230, ink, bold=True)
    y = (1870, 1914, 2010)[index]
    if award:
        _text(im, '年度荣誉 · '+award, 720 if index != 2 else 828, y, 51, 1110, ink, _KAI)
    else:
        x = 820 if index == 2 else 465
        _place(im, _logo(), x, y, 106, 106)
        _text(im, '小埃同学 · 年度纪念', x+75, y, 49, 470, ink, left=True)
    return im


def _card(ctx, uid, summary, titles, wins, backgrounds, put, read_media):
    name = ctx.names.get(uid) or '年鉴读者'
    avatar = read_media(ctx.avatars[uid]) if uid and ctx.avatars.get(uid) else None
    award = wins[0]+(f' 等 {len(wins)} 项' if len(wins)>1 else '') if wins else ''
    templates = {}
    for i, template in enumerate(TEMPLATES):
        ink = _COLORS[i]
        portrait = _portrait(i, name, avatar, award)
        fields = {}
        for item in summary:
            layer = Image.new('RGBA', (300, 202))
            _text(layer, f"{int(item['value']):,}", 150, 64, 115, 263, ink, _NUM)
            _text(layer, item['label'], 150, 166, 46, 285, ink, _HEI)
            fields[item['key']] = put(_png(layer))
        blank = Image.new('RGBA', (1200, 202))
        _text(blank, '岁末珍藏  ·  来年再会', 574 if i == 2 else 600, 99, 65, 1070, ink, _KAI)
        templates[template] = dict(background=backgrounds[i], portrait=put(_png(portrait)), titles=titles,
                                   fields=fields, blank=put(_png(blank)), title_y=(1160,1100,681)[i],
                                   fields_y=(1438,1358,818)[i])
    return dict(key=token_hex(16), label='个人年度总结图', chapter='B14', kind='card', mime='image/png',
                options=templates, labels={item['key']:item['label'] for item in summary})


def _items(page, key):
    return [item for block in page.get('blocks', ()) if block['key'] == key for item in block.get('items', ())]


def _paper(ctx, section, title, lead):
    im = Image.new('RGB', (1080, 1593), _PAPER)
    draw = ImageDraw.Draw(im)
    draw.rectangle((33, 33, 1046, 1559), outline='#b49a63', width=2)
    draw.rectangle((44, 44, 1035, 1548), outline='#d3bd91', width=1)
    _text(im, '2026', 101, 145, 80, 380, _PINE, 'georgiai.ttf', left=True)
    _text(im, section, 731, 151, 33, 488, _RUST, _KAI)
    draw.line((97, 227, 983, 227), '#b49861', 2)
    _text(im, title, 540, 357, 83, 891, _PINE, bold=True)
    _text(im, lead, 540, 478, 37, 885, _RUST, _KAI)
    draw.line((97, 1392, 983, 1392), '#b49861', 2)
    _text(im, _NAME, 540, 1450, 34, 892, _PINE)
    cutoff = ctx.stats.get('cutoff_ms')
    if cutoff is not None:
        _text(im, f'群聊统计截至 {local(cutoff):%Y-%m-%d %H:%M:%S} · 北京时间', 540, 1506, 22, 879, _PINE, _HEI)
    return im


def _lines(im, lines, y=570, bottom=1325):
    if not lines:
        _place(im, _logo(), 540, (y+bottom)//2, 365, 365)
        return
    rows = []
    for label, value in lines:
        # 并列月份、钟点等按完整项换行，不把整组缩成一行小字。
        first, *rest = value.split('、')
        for part in rest:
            joined = first + '、' + part
            if _font(_SONG, 24).getlength(joined) > 430:
                rows.append((label, first))
                label, first = '', part
            else:
                first = joined
        rows.append((label, first))
    gap = min(185, (bottom-y)//len(rows))
    y = (bottom+y-(len(rows)-1)*gap)//2
    for label, value in rows:
        if value:
            _text(im, label, 314, y, min(46, gap//2), 427, _PINE, _HEI)
            _text(im, value, 756, y, min(63, gap//2), 435, _RUST, _SONG, bold=True)
        else:
            _text(im, label, 540, y, min(68, gap//2), 840, _PINE, _KAI)
        y += gap


def _chart(im, values):
    draw = ImageDraw.Draw(im)
    peak = max((v for v in values if v is not None), default=0) or 1
    if len(values) == 365:
        for i, value in enumerate(values):
            if value is None:
                continue
            x, y = 117+i//7*16, 625+i%7*16
            ink = ('#eae3d0', '#c0d6af', '#8eb297', '#53816b', _PINE)[ceil(4*(value/peak)**.5)]
            draw.rectangle((x, y, x+13, y+13), ink)
        _text(im, '逐日发言 · 颜色越深，发言越多；空白未覆盖', 540, 794, 28, 857, _PINE, _HEI)
    elif len(values) == 24:
        for hour, value in enumerate(values):
            x = 113+36*hour
            if value:
                draw.rectangle((x, 739-165*value/peak, x+25, 740), _PINE)
            if hour % 3 == 0:
                _text(im, f'{hour:02} 时', x+11, 786, 24, 90, _PINE, _HEI)
        draw.line((109, 741, 972, 741), _PINE, 2)


# 不复制章节、备注和消息，只排印数据域声明的统计位置。原话和回放图没有默认分享许可。
_REPORT_STATS = {
    'B02': ('totals', 'reading'), 'B03': ('dates',), 'B04': ('periods', 'times'), 'B05': ('day',),
    'B06': ('length', 'lab'), 'B08': ('stats',), 'B09': ('exchange',), 'B10': ('moments',),
    'B11': ('first', 'often', 'group', 'results'), 'B12': ('bookends',), 'B13': ('year',), 'B14': ('summary',),
}


def _personal_page(ctx, uid, page):
    key = page['key']
    lead = page.get('lead', '')
    lines, chart = [], []
    if key == 'B05':
        days = sum(block['key'] == 'day' for block in page.get('blocks', ()))
        if days > 1:
            lead += f'共 {days} 天并列，以下为首日。'
    if key == 'B01':
        name = ctx.names.get(uid, '')
        lines.append((f'{name}，你好。' if name else '你好，年鉴读者。', ''))
    if key in ('B03', 'B04'):
        series = _items(page, 'calendar' if key == 'B03' else 'clock')
        if series:
            chart = series[0]['values']
    for block in page.get('blocks', ()):
        if block['key'] not in _REPORT_STATS.get(key, ()):
            continue
        if key == 'B10' and len(block['items']) > 5:
            # 纸本不随刷新变化；按有现场的月份取样，避免年初的高密度发言占满整页。
            items = block['items']
            months = list({it['key']: i for i, it in enumerate(items)}.values())
            if len(months) >= 5:
                selected = [months[round(i * (len(months) - 1) / 4)] for i in range(5)]
            else:
                spread = [round(i * (len(items) - 1) / 4) for i in range(5)]
                selected = sorted(list(dict.fromkeys(months + spread))[:5])
            lines.extend((items[i]['label'], items[i]['value']) for i in selected)
            continue
        if key == 'B05':
            if chart:
                break
            lines.append((block['title'], ''))
        for item in block.get('items', ()):
            if key == 'B05' and item.get('values'):
                chart = item['values']
            if item.get('value'):
                lines.append((item['label'], item.get('value', '')))
    if key in ('B06', 'B07'):
        words = ctx.facts.get('words_offline', {})
        own = _items(page, 'words' if key == 'B06' else 'features')
        shown = [(it['label'], it['value']) for it in own if it['label'] in words]
        if key == 'B07':
            lead = '与其他群友相比的使用频率 · 平滑估算' if shown else '群体视角 · 这一年，大家常说的词'
        if not shown and not lines:
            shown = [(w, f'{n:,} 次') for w, n in Counter(words).most_common(6)]
            if not shown and key == 'B07':
                lead = '群体视角 · 这次不做个人用词比较。'
        lines.extend(shown)
    if key == 'B08' and not uid:
        lead = '群体视角 · 这一年的表情包收藏'
        counts = ctx.facts.get('museum', {})
        lines = [('藏品种类', f'{len(counts):,} 种'),
                 ('发送次数', f'{sum(sum(c["counts"].values()) for c in counts.values()):,} 次')]
    if key == 'B13':
        lines.extend(('年度荣誉', name) for name in ctx.facts.get('wins_offline', {}).get(uid, []))
    if key == 'B14':
        lead = ctx.names.get(uid, '年鉴读者')
    im = _paper(ctx, f'我的 2026 · {key[1:]} / 14', page['title'], lead)
    if chart:
        _chart(im, chart)
    if key not in ('B02', 'B04'):
        lines = lines[:6 if chart else 10]
    _lines(im, lines, 836 if chart else 570)
    return im


def _cloud(im, words):
    # 以字面宽度排布，不裁字、不重叠。字号只取本张海报的发送频次。
    entries = Counter(words).most_common()
    peak = entries[0][1]
    rows, row, used, height = [], [], 0, 0
    for word, count in entries:
        size = max(32, min(int(112*(count/peak)**.5), 848//len(word)))
        width = min(842, ceil(_font(_SONG, size).getlength(word))+6)
        if row and used+width > 864:
            rows.append(row)
            height += row[0][2]+19
            row, used = [], 0
        if height+size > 742:
            break
        row.append((word, width, size))
        used += width+28
    if row:
        rows.append(row)
        height += row[0][2]+19
    y = 949-height//2
    for j, row in enumerate(rows):
        x = 554-sum(w+28 for _, w, _ in row)//2
        for i, (word, width, size) in enumerate(row):
            _text(im, word, x+width//2, y+row[0][2]//2, size, width, (_PINE, _RUST, '#917034')[(i+j)%3], bold=True)
            x += width+28
        y += row[0][2]+19


def _posters(ctx, read_media):
    volume = _items(ctx.chapters.get('A01', {}), 'members-volume')
    if volume:
        count, speakers, days = volume[0]['values']
        im = _paper(ctx, '我们的 2026', '群聊基础数据', '这一年，我们在这里相遇。')
        _lines(im, [('群友发言', f'{count:,} 条'), ('发言人数', f'{speakers:,} 人'),
                    ('活跃天数', f'{days:,} 天'), ('估算阅读时长', f'{count*3:,} 秒')])
        yield 'A01', '群聊基础数据', im
    words = ctx.facts.get('words_share')
    if words:
        im = _paper(ctx, '我们的 2026', '年度词云', '群聊里的高频词 · 字越大，出现次数越多')
        _cloud(im, words)
        yield 'A07', '年度词云', im
    allowed = {ctx.media[key] for key in ctx.downloads}
    wall = [(it['image'], ' · '.join(filter(None, (it['value'], it.get('note')))))
            for it in _items(ctx.chapters.get('A08', {}), 'wall') if it.get('image') in allowed]
    # 按所有合格藏品计名次，不能过滤掉未获准展示的图后再排名。
    top, previous, rank = [], 0, 0
    photos = {it['entry']: it['image'] for it in ctx.museum if it.get('image') in allowed}
    counts = [(sum(it['counts'].values()), it['entry']) for it in ctx.facts.get('museum', {}).values()]
    for index, (count, entry) in enumerate(sorted(counts, key=lambda pair: -pair[0]), 1):
        if count != previous:
            rank, previous = index, count
        if rank > 10:
            break
        if entry in photos:
            top.append((photos[entry], f'第 {rank} 名 · {count:,} 次'))
    caption = '按年度发送次数 · 同频并列'
    if len(top) > 12:
        caption += ' · 同频按首次出现顺序节选，共展示十二张'
    for title, caption, pictures in [('十二个月代表表情包', '各月入选 · 同一藏品只出现一次', wall),
                                      ('年度十大热门表情包', caption, top[:12])]:
        if not pictures:
            continue
        im = _paper(ctx, '我们的 2026', title, caption)
        columns = max(3, ceil(len(pictures)**.5))
        rows = ceil(len(pictures)/columns)
        w, h = 907//columns, 819//rows
        for i, (url, label) in enumerate(pictures):
            x = 540+(2*(i%columns)+1-min(columns,len(pictures)-i//columns*columns))*w//2
            y = 547+(i//columns)*h
            _place(im, read_media(url), x, y+(h-47)//2, w-19, h-52)
            _text(im, label, x, y+h-26, 30, w-12, _PINE, _HEI)
        yield 'A08', title, im
    stats = _items(ctx.chapters.get('C01', {}), 'summary')
    if stats:
        im = _paper(ctx, '小埃的 2026', '小埃年度名片', '这一年，谢谢你们叫我的名字。')
        _place(im, _logo(), 540, 705, 255, 255)
        _lines(im, [(it['label'], it['value']) for it in stats[:5]], 878)
        yield 'C01', '小埃年度名片', im
    changes = Counter()
    for item in _items(ctx.chapters.get('C04', {}), 'features'):
        domain, action, _ = item['label'].split(' · ', 2)
        changes[domain+' · '+action] += 1
    lines = [(label, f'{count} 项') for label, count in changes.most_common(5)]
    for block in ctx.chapters.get('C03', {}).get('blocks', ()):
        if block['key'] == 'commits':
            domain = block['title'].split(' · ')[0]
            lines.extend((domain+' · '+it['label'], it['value']) for it in block['items'][:2])
        if block['key'] == 'deploy':
            lines.extend((it['label'], it['value']) for it in block['items'])
    if lines:
        im = _paper(ctx, '小埃的 2026', '小埃年度成长海报', '我把功能变化和实际更新分开记。')
        _lines(im, lines)
        yield 'C03', '小埃年度成长海报', im


def build(ctx: BookContext, put, read_media) -> dict[str, list[dict]]:
    public = [dict(key=put(_png(im)), label=label, chapter=key, kind='poster', mime='image/png')
              for key, label, im in _posters(ctx, read_media)]
    result: dict[str, list[dict]] = {'*': public}
    backgrounds = [put(_png(_background(i))) for i in range(len(TEMPLATES))]
    # 只排一次透明字模，服务端按实时佩戴顺序组合，不依赖服务器字体。
    titles = {}
    for definition in TITLE_DEFS.values():
        title = definition['name']
        layer = Image.new('RGBA', (640, 140))
        _text(layer, title, 320, 69, 85, 620, 'white', _KAI)
        titles[title] = put(_png(layer))
    for uid, pages in ctx.people.items():
        works = result[uid] = []
        wins = ctx.facts.get('wins_share', {}).get(uid, [])
        works.append(_card(ctx, uid, _items(pages['B14'], 'summary'), titles, wins, backgrounds, put, read_media))
        with ExitStack() as pages_to_close:
            collection = []
            for key in REPORT:
                im = _personal_page(ctx, uid, pages[key])
                pages_to_close.callback(im.close)
                collection.append(im)
            pdf = BytesIO()
            collection[0].save(pdf, 'PDF', resolution=150, quality=92, save_all=True, append_images=collection[1:])
        works.append(dict(key=put(pdf.getvalue()), label='个人报告收藏版', chapter='B14',
                          kind='report', mime='application/pdf'))
        for award in wins:
            im = _paper(ctx, '年度颁奖典礼', '获奖证书', '谨以此证，纪念你在群里留下的这一年。')
            _text(im, ctx.names[uid], 540, 739, 74, 821, _PINE, _KAI)
            _text(im, '荣获年度', 540, 923, 44, 818, _PINE)
            _text(im, award, 540, 1100, 110, 875, _RUST, bold=True)
            works.append(dict(key=put(_png(im)), label=award+' · 获奖证书', chapter='A11',
                              kind='certificate', mime='image/png'))
    return result
