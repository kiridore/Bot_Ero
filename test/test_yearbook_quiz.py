"""合成全序、头像与图族，走真实核算和用途指纹，不读取制作库。"""
import json
from datetime import datetime
from io import BytesIO

from PIL import Image, ImageDraw, PngImagePlugin

from scripts.prepare_yearbook import CN
from scripts.yearbook import museum_book, quiz_book
from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.release import digest


def _art(i):
    img = Image.new('RGB', (144, 120), ((30*i) % 255, (91*i) % 255, 177))
    draw = ImageDraw.Draw(img)
    draw.ellipse((15, 10, 133, 104), fill='#f1d27f')
    draw.line((0, 0, 143, 119), width=i+1, fill='#614655')
    out = BytesIO()
    info = PngImagePlugin.PngInfo()
    info.add_text('comment', 'must-not-appear')
    img.save(out, 'PNG', pnginfo=info)
    return out.getvalue()


def sample():
    names: dict[str, str] = dict(zip(('70101', '70102', '70103', '70104', '70105'), ('晓雾', '风筝', '橘子', '帆船', '小树')))
    actors = list(names)
    avatars = {uid: _art(i+11) for i, uid in enumerate(names)}
    images = {f'art{i}': _art(i) for i in range(6)}
    ctx = BookContext(names=names, game_avatars=avatars, game_images=images)

    def add(when, uid, text='', key=''):
        mid = 'message-' + str(len(ctx.rows))
        part = dict(type='text', text=text) if text else dict(type='image', subtype='sticker', key=key)
        ctx.rows.append(dict(id=mid, sender=uid, ms=int(when.timestamp()*1000), bot=False,
                             break_before=not ctx.rows, parts=[part]))
        ctx.game_clips[mid] = 'clip:first'

    for m in range(1, 13):
        for h in range(24):
            when = datetime(2026, m, 1, h, tzinfo=CN)
            add(when, actors[h % 5], f'云朵旅行的第{m}站，日记第{h}页')
            if m == 8 or h == 10:
                add(when, actors[0], f'广场的钟敲响了第{h}遍，编号{m}')
            if h <= 5:
                for _ in range(1+h):
                    add(when, actors[h % 5], key=f'art{h}')
    museum_book.build(ctx)
    ctx.candidates.clear()
    return ctx


def approve(ctx):
    for key, item in ctx.candidates.items():
        if item['category'] == 'game':
            ctx.approved['game'].add(key)
            ctx.signatures[key] = fingerprint(item)
    ctx.candidates.clear()
    quiz_book.build(ctx)
    return ctx.facts['questions']


def test_candidate_boundary_and_real_trends():
    ctx = sample()
    quiz_book.build(ctx)
    assert {q['kind'] for q in ctx.facts['questions']['*']} == {'D03'}
    assert not ctx.facts['question_assets']
    first = next(c for c in ctx.candidates.values() if c['basis']['question']['variant'] == 'speaker')
    assert first['deps'] == ['clip:first'] and '答案' in first['text'] and len(first['basis']['proof']) == 4
    banks = approve(ctx)
    assert not banks[''] and len(banks['70101']) >= 20
    report = ctx.facts['question_counts']
    assert all(n >= 20 for n in report['public'].values()), report
    assert all(report['variants'].values())
    assert set(report['variants']) == {'speaker', 'image', 'text', 'month', 'first', 'most', 'champion', 'crop', 'range'}
    assert 'action' not in report['candidates']
    assert report['public']['D02'] == report['variants']['text'] + report['variants']['image']
    assert report['normal'] == report['hard'] == report['public']['D03']
    champions = [q for q in banks['*'] if q['variant'] == 'champion']
    assert len(champions) == 13
    annual, = (q for q in champions if '全年' in q['prompt'])
    assert '72 次' in annual['reveal']
    assert len({c['image'] for c in annual['choices']}) == 4
    assert all(q['kind'] == 'D05' and not q['clip'] for q in banks['70101'])
    raw = json.dumps(banks['*'], ensure_ascii=False)
    assert not any(value in raw for value in ('message-', 'clip:first', 'art0', 'must-not-appear'))
    assert all(n not in json.dumps(banks['70101'], ensure_ascii=False) for n in ctx.names.values())
    months = next(q for q in banks['*'] if '00 点' in q['prompt'])
    assert months['trend'] == [2]*7 + [3] + [2]*4 and months['correct'] == 7
    crop = next(q for q in banks['*'] if q['variant'] == 'crop')
    assert len({crop['image'], crop['full'], *(c['image'] for c in crop['choices'])}) == 6
    with Image.open(BytesIO(ctx.facts['question_assets'][crop['image']])) as im:
        assert im.size == (48, 48) and not im.info
    assert all(not Image.open(BytesIO(b)).info for b in ctx.facts['question_assets'].values())
    original = first['title']
    ctx.game_avatars = {uid: _art(42) for uid in ctx.names}
    ctx.candidates.clear()
    quiz_book.build(ctx)
    assert original not in {q['prompt'] for q in ctx.facts['questions']['*']}


def test_followups_use_the_actual_next_message_with_four_distinct_choices():
    ctx = sample()
    quiz_book.build(ctx)
    rows = {r['id']: i for i, r in enumerate(ctx.rows)}
    variants = set()
    for item in ctx.candidates.values():
        q = item['basis']['question']
        if q['kind'] != 'D02':
            continue
        variants.add(q['variant'])
        first, following = item['anchors'][:2]
        assert rows[following] == rows[first] + 1
        part = ctx.rows[rows[following]]['parts'][0]
        field = part['type']
        assert q['variant'] == field
        values = [choice[field] for choice in q['choices']]
        assert len(values) == len(set(values)) == 4
        expected = part['text'] if field == 'text' else digest(quiz_book.picture(ctx.game_images[part['key']]))
        assert values[q['correct']] == expected
    assert variants == {'text', 'image'}


def test_overlapping_replays_do_not_become_early_answer_links():
    ctx = sample()
    primary, previous = 'a'*32, 'b'*32
    ctx.clips = {mid: primary for mid in ctx.game_clips}
    ctx.other_clips = {'message-0': [previous]}
    quiz_book.build(ctx)
    public = approve(ctx)['*']
    first = next(q for q in public if q['variant'] == 'speaker')
    assert first['clip'] == primary and first['also_in'] == [previous]
    assert all(not q.get('also_in') for q in public if q['kind'] == 'D03')
    assert 'message-0' not in json.dumps(public)


def test_only_actual_quotes_link_to_withdrawal_including_distractors():
    ctx = sample()
    quiz_book.build(ctx)
    seen = set()
    for row in ctx.candidates.values():
        basis = row['basis']
        variant = basis['question']['variant']
        seen.add(variant)
        if variant == 'text':
            assert len(row['anchors']) == 5
            assert basis.get('quote_ids') == row['anchors']  # 题干、正确后续和三条干扰原话
        elif variant in ('speaker', 'image'):
            assert basis.get('quote_ids') == row['anchors'][:1]
        else:
            assert not basis.get('quote_ids')
    assert {'speaker', 'text', 'image', 'champion'} <= seen
    assert 'action' not in seen


def test_skip_ambiguous_leaky_and_disconnected_candidates():
    ctx = sample()
    for mid in list(ctx.game_clips)[15:]:
        del ctx.game_clips[mid]
    ctx.rows[0]['parts'][0]['text'] = '明天山上见，晓雾'
    ctx.rows[2]['parts'][0]['text'] = '2026年3月29日'
    for row in ctx.rows:
        row['break_before'] = True
    ctx.names['70102'] = ctx.names['70103']
    for data in ctx.facts['museum'].values():
        data['counts'] = {data['first']: 10, '70105' if data['first'] != '70105' else '70101': 10}
        data['months'] = [20] + [0]*11
    quiz_book.build(ctx)
    variants = {c['basis']['question']['variant'] for c in ctx.candidates.values()}
    assert variants.isdisjoint({'speaker', 'image', 'action', 'text', 'most', 'champion'})
    ctx.names['70102'] = '玉兰'
    ctx.candidates.clear()
    quiz_book.build(ctx)
    assert any(c['basis']['question']['variant'] == 'speaker' for c in ctx.candidates.values())
    assert not any('晓雾' in c['title'] or '2026年' in c['title'] for c in ctx.candidates.values())
    before = len(ctx.candidates)
    ctx.game_clips.clear()
    ctx.candidates.clear()
    quiz_book.build(ctx)
    assert len(ctx.candidates) < before
    assert all(q['kind'] == 'D03' for q in ctx.facts['questions']['*'])


def test_unavailable_annual_winner_cannot_promote_runner_up():
    ctx = sample()
    del ctx.game_images['art5']
    quiz_book.build(ctx)
    assert not any(c['basis']['question']['variant'] == 'champion' for c in ctx.candidates.values())


def test_game_signature_and_no_data():
    empty = BookContext()
    quiz_book.build(empty)
    assert empty.facts['questions'] == {'*': [], '': []}
    ctx = sample()
    quiz_book.build(ctx)
    banks = approve(ctx)
    assert any(q['kind'] == 'D01' for q in banks['*'])
    ctx.names['70101'] = '新昵称'
    ctx.candidates.clear()
    quiz_book.build(ctx)
    assert all('新昵称' not in str(q) for q in ctx.facts['questions']['*'])


def test_historical_command_not_quoted_even_as_distractor():
    ctx = sample()
    version = dict(group='999', verified=True, evidence='测试指令清单', version='一月', from_ms=ctx.rows[0]['ms'],
                   functions=[dict(category='生活', name='测试', aliases=['打开今日菜单'])])
    ctx.sources = {'group': '999', 'bot': {'versions': [version]}}
    ctx.rows[0]['parts'][0]['text'] = '打开今日菜单 看看'
    ctx.rows[2]['parts'][0]['text'] = '窗外飘来了云朵'
    quiz_book.build(ctx)
    assert not any('打开今日菜单' in str(q) for q in ctx.candidates.values())
    assert any('窗外飘来了云朵' in q['title'] for q in ctx.candidates.values())
