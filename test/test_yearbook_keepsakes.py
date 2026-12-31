"""ON-08：排印与传播边界；只用合成输入。"""
from io import BytesIO
from pathlib import Path
from secrets import token_hex
from unittest.mock import patch

from PIL import Image
import pytest

from core.title_defs import TITLE_DEFS
from core.yearbook_format import REPORT, TEMPLATES
from scripts.yearbook import keepsakes
from scripts.yearbook.edition_context import BookContext


def sample():
    ctx = BookContext(stats={'cutoff_ms': 1798536394000}, names={'owner': '在灯塔旁等海风吹来的纸飞机'})
    pages: dict[str, dict] = {k: dict(key=k, title='个人主题 '+k) for k in REPORT}
    ctx.people['owner'] = pages
    pages['B14']['blocks'] = [dict(key='summary', items=[dict(key=k, label=name, value=n) for k, name, n in (
        ('days', '活跃天数', '326'), ('messages', '发言条数', '1234567'),
        ('characters', '文字字数', '123456789'), ('stickers', '表情包次数', '0'))])]
    pages['B06']['blocks'] = [dict(key='words', items=[dict(label=w, value='6 次') for w in ('春风', '秋雨', '站内词')]),
                             dict(key='sentences', items=[dict(label='站内句子')])]
    pages['B12']['blocks'] = [dict(key='bookends', items=[dict(label='年内首次发言', value='1 月 2 日', note='站内原话')])]
    ctx.facts.update(words_share={'春风': 26}, words_offline={'秋雨': 36},
                     wins={'owner': ['话痨', '深夜居民']}, wins_share={'owner': ['话痨']}, wins_offline={'owner': ['深夜居民']})
    ctx.chapters['A01'] = dict(blocks=[dict(key='members-volume', items=[dict(values=[120, 7, 23])])])
    ctx.chapters['C01'] = dict(blocks=[dict(key='summary', items=[dict(label='我说过的话', value='72 条')])])
    ctx.chapters['C03'] = dict(blocks=[dict(key='deploy', items=[dict(label='有回执的成功拉取', value='12 次')])])
    ctx.media = {'x': '不可用于分享', 'y': '净化图'}
    ctx.downloads = {'y': '可保存'}
    ctx.museum = [dict(entry='first', image='不可用于分享', values=[60], value='1 月 · 20 次'),
                  dict(entry='second', image='净化图', values=[42], value='2 月 · 18 次')]
    ctx.facts['museum'] = {'x': dict(entry='first', counts={'owner': 60}),
                           'y': dict(entry='second', counts={'owner': 42})}
    ctx.chapters['A08'] = dict(blocks=[dict(key='wall', items=list(ctx.museum))])
    return ctx


def test_ticket_uses_the_transparent_barcode_without_caption():
    with Image.open(Path(keepsakes.__file__).with_name('ticket-barcode.png')) as barcode:
        assert barcode.size == (356, 76)
        alpha = barcode.getchannel('A')
        assert alpha.getextrema() == (0, 255)
        assert alpha.tobytes() == alpha.crop((0, 0, 356, 1)).tobytes() * 76
        expected = Image.new('RGBA', (712, 152), keepsakes._PAPER)
        expected.alpha_composite(barcode.resize(expected.size, Image.Resampling.NEAREST))
        actual = keepsakes._background(1).crop((364, 1670, 1076, 1822))
        assert actual.tobytes() == expected.tobytes()


def test_export_matrix():
    ctx = sample()
    files, reads = {}, []
    def put(data):
        key = token_hex(16)
        files[key] = data
        return key

    def read(url):
        reads.append(url)
        return keepsakes._png(Image.new('RGB', (53, 12), '#cc0055'))

    with patch.object(keepsakes, '_text', wraps=keepsakes._text) as paint:
        made = keepsakes.build(ctx, put, read)
    printed = [call.args[1] for call in paint.call_args_list]
    assert '第 2 名 · 42 次' in printed and '第 1 名 · 42 次' not in printed
    assert not any('站内' in s for s in printed)
    pages = [call.args[0] for call in paint.call_args_list if str(call.args[1]).startswith('个人主题 ')]
    assert len(pages) == len(REPORT)
    assert any(s.startswith('群聊统计截至 ') for s in printed)
    for page in pages:
        with pytest.raises(ValueError):
            page.getpixel((0, 0))
    assert reads == ['净化图', '净化图']
    assert [work['chapter'] for work in made['*']] == ['A01', 'A07', 'A08', 'A08', 'C01', 'C03']
    own = made['owner']
    assert [w['kind'] for w in own] == ['card', 'report', 'certificate']
    assert own[0]['label'] == '个人年度总结图'
    referenced = set()
    assert [w['label'] for w in own if w['kind'] == 'certificate'] == ['话痨 · 获奖证书']
    for work in made['*']+own:
        if work['kind'] == 'card':
            assert work['key'] not in files and tuple(work['options']) == TEMPLATES
            for layers in work['options'].values():
                referenced.update((layers['background'], layers['portrait'], layers['blank'],
                                   *layers['fields'].values(), *layers['titles'].values()))
                assert set(layers['fields']) == {'days', 'messages', 'characters', 'stickers'}
                assert set(layers['titles']) == {d['name'] for d in TITLE_DEFS.values()}
                assert layers['titles'] == work['options'][TEMPLATES[0]]['titles']
                assert Image.open(BytesIO(files[layers['portrait']])).mode == 'RGBA'
            continue
        referenced.add(work['key'])
        raw = files[work['key']]
        if work['kind'] == 'report':
            assert raw.startswith(b'%PDF-') and b'/Count 14' in raw and raw.rstrip().endswith(b'%%EOF')
        else:
            with Image.open(BytesIO(raw)) as im:
                assert im.size == (1080, 1593) and not im.info
                im.verify()
    assert referenced == files.keys()  # 不能只隐藏目录，仍写出逐页 PNG。


def test_moments_pdf_samples_the_whole_year_even_if_january_is_busy():
    items = [dict(label='这一刻', key=str(m), value=f'{m:02} 月') for m in [1] * 40 + list(range(2, 13))]
    page = dict(key='B10', title='精彩瞬间', blocks=[dict(key='moments', items=items)])
    with patch.object(keepsakes, '_lines') as write:
        keepsakes._personal_page(sample(), 'owner', page).close()
    months = [line[1] for line in write.call_args.args[1]]
    assert len(set(months)) == len(months) == 5
    assert months[0] == '01 月' and months[-1] == '12 月'
    items[:] = [dict(label='这一刻', key=str(m), value=str(m)) for m in [1] * 35 + [6] + [12] * 40]
    with patch.object(keepsakes, '_lines') as write:
        keepsakes._personal_page(sample(), 'owner', page).close()
    assert {line[1] for line in write.call_args.args[1]} == {'1', '6', '12'}


def test_word_and_award_licenses_are_independent():
    ctx = sample()
    with patch.object(keepsakes, '_text', wraps=keepsakes._text) as paint:
        for k in ('B06', 'B13'):
            keepsakes._personal_page(ctx, 'owner', ctx.people['owner'][k]).close()
    text = [call.args[1] for call in paint.call_args_list]
    assert '秋雨' in text and '深夜居民' in text
    assert '春风' not in text and '话痨' not in text
    ctx.downloads.clear()
    ctx.facts['words_share'] = {}
    assert [chapter for chapter, _, _ in keepsakes._posters(ctx, None)] == ['A01', 'C01', 'C03']


def test_top_rank_counts_hidden_first_without_promoting_second():
    ctx = sample()
    ctx.facts['museum']['x']['entry'] = ''
    ctx.media.pop('x')
    ctx.museum.pop(0)
    ctx.chapters.pop('A08')
    raw = keepsakes._png(Image.new('RGB', (32, 32), '#cc0055'))
    with patch.object(keepsakes, '_text', wraps=keepsakes._text) as paint:
        list(keepsakes._posters(ctx, lambda url: raw))
        printed = [call.args[1] for call in paint.call_args_list]
        assert '第 2 名 · 42 次' in printed and '第 1 名 · 42 次' not in printed
        for i in range(9):
            ctx.facts['museum'][i] = dict(entry='', counts={'owner': 43})
        assert not any('热门' in name for _, name, _ in keepsakes._posters(ctx, lambda url: raw))


def test_top_241_ties_print_first_twelve_without_breaking_tie():
    ctx = BookContext()
    ctx.facts['museum'] = {}
    for i in range(241):
        key = f'tied-{i}'
        ctx.facts['museum'][key] = dict(entry=key, counts={'owner': 21, 'other': 21})
        ctx.museum.append(dict(entry=key, image=key))
        ctx.media[key] = ctx.downloads[key] = key
    reads = []

    def read(url):
        reads.append(url)
        return keepsakes._png(Image.new('RGB', (32, 32), (len(reads), 25, 35)))

    with patch.object(keepsakes, '_text', wraps=keepsakes._text) as paint:
        (_, name, im), = keepsakes._posters(ctx, read)
    assert name == '年度十大热门表情包'
    with Image.open(BytesIO(keepsakes._png(im))) as image:
        assert image.size == (1080, 1593)
        image.verify()
    printed = [call.args[1] for call in paint.call_args_list]
    assert printed.count('第 1 名 · 42 次') == 12
    assert any('同频并列' in s and '同频按首次出现顺序节选' in s for s in printed)
    assert reads == [f'tied-{i}' for i in range(12)]


def test_raster_rounding_remeasures_the_full_text_before_drawing():
    text = '00 时、16 时、18 时、23 时'
    with Image.new('RGB', (520, 100)) as image:
        keepsakes._text(image, text, 260, 50, 40, 435, 'white', bold=True)
        box = image.getbbox()
        assert box and box[0] >= 42 and box[2] <= 478 and box[3] - box[1] > 16
        with pytest.raises(ValueError, match='排印文字过长'):
            keepsakes._text(image, '海岸' * 1000, 260, 50, 40, 20, 'white', bold=True)


@pytest.mark.parametrize('block,values', [
    ('periods', [f'{hour:02} 时' for hour in range(24)]),
    ('times', [f'08:00:{second:02}' for second in range(10)]),
])
def test_clock_prints_long_lists_in_order_without_dropping_the_last_row(block, values):
    items = [dict(label='发言时段', value='10 天') for _ in range(5)] if block == 'periods' else []
    items.extend([dict(label='完整时段', value='、'.join(values)), dict(label='周末', value='17 条')])
    page = dict(key='B04', title='你的生物钟', blocks=[
        dict(key='clock', items=[dict(values=[3] * 24)]), dict(key=block, items=items)])
    with patch.object(keepsakes, '_text', wraps=keepsakes._text) as paint:
        with keepsakes._personal_page(sample(), 'owner', page) as im:
            assert im.size == (1080, 1593)
    rows = [c.args for c in paint.call_args_list if c.args[2] == 756]
    assert rows[-1][1] == '17 条'
    pieces = rows[5:-1] if block == 'periods' else rows[:-1]
    assert len(pieces) > 1 and '、'.join(r[1] for r in pieces) == '、'.join(values)
    assert all(r[4] >= 20 and keepsakes._font(keepsakes._SONG, 20).getlength(r[1]) <= 435 for r in pieces)
    assert all(upper[3] + 20 < lower[3] for upper, lower in zip(rows, rows[1:]))


def test_sparse_dates_do_not_push_estimated_pages_out_of_the_report():
    totals = [dict(label='活跃', value='9 天')] * 8
    dates = [f'12 月 {day} 日' for day in range(10, 19)]
    totals.append(dict(label='出现日期', value='、'.join(dates)))
    page = dict(key='B02', title='这一年的你', blocks=[
        dict(key='totals', items=totals),
        dict(key='reading', items=[dict(label='估算阅读时长', value='27 秒'), dict(label='估算书页', value='1 页')])])
    with patch.object(keepsakes, '_text', wraps=keepsakes._text) as paint:
        keepsakes._personal_page(sample(), 'owner', page).close()
    rows = [call.args for call in paint.call_args_list if call.args[2] == 756]
    assert [r[1] for r in rows[-2:]] == ['27 秒', '1 页']
    assert '、'.join(r[1] for r in rows[8:-2]) == '、'.join(dates)
    assert rows[-1][3] < 1325


def test_page_cleanup_on_interrupted_typesetting():
    ctx = sample()
    ctx.chapters.clear()
    ctx.downloads.clear()
    first = Image.new('RGB', (8, 8))
    with patch.object(keepsakes, '_personal_page', side_effect=[first, OSError('排印中断')]):
        with pytest.raises(OSError, match='排印中断'):
            keepsakes.build(ctx, lambda data: token_hex(16), None)
    with pytest.raises(ValueError):
        first.getpixel((0, 0))


def test_unreadable_asset_aborts_build():
    with pytest.raises(OSError):
        keepsakes.build(sample(), lambda data: token_hex(16), lambda url: b'not an image')
