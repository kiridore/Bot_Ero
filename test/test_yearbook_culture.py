"""年度语言核算：只用本文件内的合成消息，按生产指纹重新生成读者投影。"""
import hashlib
import json
from datetime import datetime

import jieba

from scripts.prepare_yearbook import CN
from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.language_book import build


def _row(i, uid, text, *, month=1, day=1, seconds=None, gap=False, bot=False):
    ms = int(datetime(2026, month, day, tzinfo=CN).timestamp() * 1000)
    return dict(id=f'row-{i}', sender=uid, ms=ms + 1000 * (i if seconds is None else seconds),
                bot=bot, break_before=gap, parts=[dict(type='text', text=text)] if isinstance(text, str) else text)


def _book(rows, approve=lambda row: True, *, purposes=('excerpt',), **options):
    initial = BookContext(rows=rows, **options)
    build(initial)
    signatures = {k: fingerprint(row) for k, row in initial.candidates.items() if approve(row)}
    ctx = BookContext(rows=rows, approved={key: set(signatures) for key in purposes}, signatures=signatures, **options)
    build(ctx)
    assert initial.candidates == ctx.candidates
    return ctx


def _items(page, key):
    return next((b['items'] for b in page.get('blocks', []) if b['key'] == key), [])


def _cloud(page, span, key='words'):
    words = _items(page, key)
    return [words[i]['label'] for window in _items(page, key + '-windows') if window['key'] == span
            for i in window['values']]


def test_exact_dictionary_commands_noise_and_private_boundary():
    rows = [_row(i, '甲', s) for i, s in enumerate([
        '/打卡 指令', '！未知 疑似', '.xyz 私密', '抽签 历史功能', 'https://secret.invalid/x',
        'u_abcdefghijklmno', '61234567890', '数据\ufffd', '海鸥 https://resource.invalid', '月亮！'])]
    rows.append(_row(10, '乙', '海鸥 海鸥 未选句。'))
    rows.append(_row(11, '机器人', '不进词典', bot=True))
    sources = {'group': 'g', 'bot': {'versions': [dict(group='g', verified=True, evidence='历史菜单',
        version='a', from_ms=rows[0]['ms'], functions=[dict(category='趣味', name='抽签', aliases=['抽签'])])]}}
    ctx = _book(rows, lambda row: row['basis'].get('word') == '海鸥', sources=sources,
                clips={'row-10': 'a' * 32}, purposes=('excerpt', 'offline'))
    with jieba.Tokenizer().get_dict_file() as stream:
        assert ctx.facts['language_rules']['dictionary_sha256'] == hashlib.sha256(stream.read()).hexdigest()
    assert ctx.facts['language_rules']['hmm'] is False
    assert ctx.facts['vocabulary']['甲'] == 2
    assert ctx.facts['words_share'] == {} and ctx.facts['words_offline'] == {'海鸥': 3}
    assert all(s not in str(ctx.candidates) for s in ('私密', '历史功能', '疑似', 'resource', '61234567890', '\ufffd', '不进词典'))
    reader = json.dumps([ctx.people, ctx.chapters, ctx.entries], ensure_ascii=False)
    assert '海鸥' in reader and '未选句' not in reader and '月亮' not in reader and 'row-' not in reader
    entry, = ctx.entries.values()
    assert _items(entry, 'clips')[0]['clip'] == 'a' * 32
    altered = BookContext(rows=rows + [_row(12, '乙', '海鸥')], sources=sources,
                          approved=ctx.approved, signatures=ctx.signatures)
    build(altered)
    assert not altered.entries and not altered.facts['words_offline']


def test_four_cloud_windows_confirmed_family_and_boundaries():
    rows = [_row(0, '甲', 'ABC ABC abc 啊 啊 啊'), _row(1, '乙', 'abc abc 啊'),
            _row(2, '甲', 'ABC', month=2), _row(3, '乙', 'ABC', month=3),
            _row(4, '甲', '春天 春天', month=4), _row(5, '乙', '春天', month=4)]
    page = _book(rows).chapters['A07']
    assert not _items(page, 'families')
    assert _cloud(page, '1-12') == ['ABC', 'abc', '春天']
    assert _cloud(page, '1-3') == ['ABC', 'abc']
    assert _cloud(page, '1-1') == ['abc']
    assert _cloud(page, '1-2') == ['abc']  # ABC 三次，仍是同一人。
    assert _cloud(page, '2-4') == ['春天']
    ctx = _book(rows, word_groups={'abc': 'ABC'}, purposes=('excerpt', 'share'))
    page = ctx.chapters['A07']
    assert _cloud(page, '1-1', 'families') == ['ABC']
    family, = _items(page, 'families')
    assert family['value'] == '7 次' and family['note'] == '2 人'
    assert family['values'] == [5, 1, 1, 0] + [None] * 8
    assert {i['label'] for i in _items(ctx.entries[family['entry']], 'spellings')} == {'ABC', 'abc'}
    assert ctx.facts['words_share'] == {'ABC': 4, 'abc': 3, '春天': 3}
    assert not ctx.facts['words_offline']
    hidden = _book(rows, lambda r: r['basis'].get('word') == 'ABC', word_groups={'abc': 'ABC'})
    assert not _items(hidden.chapters['A07'], 'families')
    assert 'abc' not in str([i['label'] for i in _items(hidden.chapters['A07'], 'words')])


def test_300_cloud_limit_preserves_entry_exploration():
    line = ' '.join('term' + str(i) for i in range(301))
    ctx = _book([_row(i, str(i), line) for i in range(3)])
    page = ctx.chapters['A07']
    assert len(_cloud(page, '1-12')) == 300
    assert len(_items(page, 'words')) == len(ctx.entries) == 301


def test_relative_month_versus_highest_and_unapproved_champion():
    rows = [_row(0, '甲', '海鸥 ' * 8 + '春天 ' * 4 + '雪花 ' * 7), _row(1, '乙', '春天 海鸥'),
            _row(2, '甲', '海鸥 ' * 16, month=2), _row(3, '乙', '海鸥 ' * 4, month=2)]
    january = _items(_book(rows).chapters['A07'], 'month-1')
    assert [(i['key'], i['label']) for i in january] == [('peak', '海鸥'), ('relative', '春天')]
    assert '5/21' in january[1]['note'] and '0/20' in january[1]['note']
    hidden = _book(rows, lambda r: r['basis'].get('word') == '春天')
    assert [i['key'] for i in _items(hidden.chapters['A07'], 'month-1')] == ['relative']


def test_personal_smoothing_thresholds_clips_and_low_sample():
    rows = [_row(0, '甲', '星空 ' * 5 + '晚霞 ' * 95), _row(1, '乙', '晚霞 ' * 100)]
    ctx = _book(rows, clips={'row-0': 'b' * 32})
    page = ctx.people['甲']['B07']
    word, = _items(page, 'features')
    assert word['label'] == '星空' and word['value'] == '11 倍' and '5/100' in word['note'] and '0/100' in word['note']
    assert _items(page, 'examples')[0]['clip'] == 'b' * 32
    assert '不推断习惯' in ctx.people['甲']['B06']['note']
    assert '群体视角' in ctx.people['']['B06']['lead']
    assert not _items(ctx.people['']['B06'], 'group')
    assert _items(ctx.people['']['B06'], 'lab') == _items(ctx.chapters['A07'], 'lab')
    assert _items(ctx.people['']['B07'], 'group') and not _items(ctx.people['甲']['B06'], 'lab')
    assert '群体视角' in ctx.people['']['B07']['lead']
    for a, b, c in [(5, 94, 100), (5, 95, 99), (4, 96, 100)]:
        small = _book([_row(0, '甲', '星空 ' * a + '晚霞 ' * b), _row(1, '乙', '晚霞 ' * c)])
        assert not _items(small.people['甲']['B07'], 'features')
    empty = _book([_row(0, '甲', [dict(type='image', key='photo')]), _row(1, '乙', '/打卡')])
    for uid in ('甲', '乙', ''):
        assert '群体视角' in empty.people[uid]['B06']['lead'] and not _items(empty.people[uid]['B07'], 'features')


def test_sentence_ending_punctuation_and_standalone_interjection():
    ctx = _book([_row(i, '甲', ' 啊 ' if i < 5 else '晚霞？！', day=i // 4 + 1) for i in range(10)])
    page = ctx.people['甲']['B06']
    assert [(x['label'], x['value']) for x in _items(page, 'marks')] == [('？', '5 次'), ('！', '5 次')]
    assert {x['label'] for x in _items(page, 'endings')} == {'啊', '晚霞'}
    assert _items(page, 'singles')[0]['label'] == '啊'
    assert _items(page, 'sentences')[0]['note'] == '口头禅'
    few = _book([_row(i, '甲', '晚霞') for i in range(2)])
    assert '口头禅' not in _items(few.people['甲']['B06'], 'sentences')[0].get('note', '')
    assert [x['value'] for x in _items(page, 'length')] == ['2.5 字', '4 字', '5 条']


def test_repetition_ignores_export_breaks_but_keeps_time_and_permissions():
    image = [dict(type='image', key='a')]
    rows = [_row(0, '甲', '晨光'), _row(1, '乙', '晨光', gap=True), _row(2, '丙', '晨光', seconds=119),
            _row(3, '甲', image, seconds=120), _row(4, '乙', image, seconds=121, gap=True),
            _row(5, '丙', image, seconds=240)]
    ctx = _book(rows, lambda row: False)
    assert ctx.facts['language_rounds'] == {'文字连续复读': 1, '文字集体复读': 1, '图片连续复读': 1}
    assert not _items(ctx.chapters['A07'], 'scenes')
    rows[-1] = _row(5, '丙', image, seconds=239)
    ctx = _book(rows)
    assert ctx.facts['image_repeat_rounds'] == {'a': 1}
    assert [item['tags'] for item in _items(ctx.chapters['A07'], 'scenes')] == [
        ['文字', '连续复读'], ['文字', '集体复读']]


def test_repetition_interruption_break_and_half_open_nonoverlap():
    rows = [_row(0, '甲', '草'), _row(1, '甲', '插话'), _row(2, '乙', '草'), _row(3, '丙', ' 草 '),
            _row(4, '甲', '草'), _row(5, '甲', '草', seconds=120), _row(6, '乙', '草', seconds=121),
            _row(7, '丙', '草', seconds=122), _row(8, '丁', '草', seconds=123, gap=True, bot=True),
            _row(9, '甲', '草', seconds=124), _row(10, '乙', '草', seconds=125)]
    ctx = _book(rows)
    assert ctx.facts['repeats'] == {'甲': 2, '乙': 2, '丙': 2}
    assert ctx.facts['language_rounds'] == {'文字连续复读': 1, '文字集体复读': 2}
    assert ctx.facts['grass']['甲'] == 4
    boundary = _book([_row(0, '甲', '草'), _row(1, '乙', '草'), _row(2, '丁', '/打卡'),
                      _row(3, '丙', '草', seconds=120)])
    assert not boundary.facts['language_rounds']
    late = _book([_row(0, '甲', '草'), _row(1, '甲', '草'), _row(2, '乙', '草'), _row(3, '丙', '草', seconds=120)])
    assert late.facts['repeats'] == {'甲': 1, '乙': 1, '丙': 1}


def test_approved_image_only_and_mixed_message_not_a_repeat():
    image = [dict(type='image', key='a')]
    rows = [_row(0, '甲', image), _row(1, '乙', [dict(type='market_face', key='b')]),
            _row(2, '丙', image + [dict(type='text', text='草')]), _row(3, '丙', image)]
    assert not _book(rows).facts['image_repeat_rounds']
    ctx = _book(rows, image_groups={'b': 'a'})
    assert ctx.facts['image_repeat_rounds'] == {'a': 1} and ctx.facts['sticker_repeats'] == {'甲': 1, '乙': 1, '丙': 1}
    assert not _items(ctx.chapters['A07'], 'scenes')
    url = '/api/yearbook/2026/media/' + 'c' * 32
    linked = _book(rows, image_groups={'b': 'a'}, media={'b': url}, animated={'b'})
    scene, = _items(linked.chapters['A07'], 'scenes')
    assert scene['image'] == url and scene['tags'] == ['图片', '集体复读', '动图']


def test_rank_by_log_odds_not_by_multiple_and_excerpt_scopes():
    # 高频项优势比更高，但平滑频率倍数更小。
    rows = [_row(0, '甲', '海鸥 ' * 50 + '星光 ' * 10 + '晚霞 ' * 40),
            _row(1, '乙', '海鸥 ' * 10 + '星光 ' + '晚霞 ' * 89)]
    book = _book(rows, lambda row: 'word' in row['basis'], clips={'row-0': 'a' * 32, 'row-1': 'b' * 32})
    page = book.people['甲']['B07']
    features = _items(page, 'features')
    assert [(item['label'], item['value']) for item in features] == [('海鸥', '4.81 倍'), ('星光', '7 倍')]
    assert all(item['clip'] == 'a' * 32 for item in features)
    assert not _items(page, 'examples') and not _items(book.people['甲']['B06'], 'sentences')
    assert '海鸥 海鸥' not in str(book.people)


def test_unchanged_word_with_changed_middle_evidence_and_confirmed_grass():
    rows = [_row(0, '甲', '草 晨光'), _row(1, '乙', '草 云朵'), _row(2, '甲', '草 青草')]
    ctx = _book(rows, word_groups={'青草': '草'})
    assert ctx.facts['grass'] == {'甲': 3, '乙': 1}
    first = next(item for item in ctx.candidates.values() if item['basis'].get('word') == '草')
    assert first['anchors'] == ['row-0', 'row-2']
    rows[1] = _row(1, '乙', '草 雪花')
    changed = BookContext(rows=rows, word_groups=ctx.word_groups, approved=ctx.approved, signatures=ctx.signatures)
    build(changed)
    assert not _cloud(changed.chapters['A07'], '1-12') and not _items(changed.chapters['A07'], 'families')
