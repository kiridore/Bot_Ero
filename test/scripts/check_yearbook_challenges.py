"""ON-06 / ON-08：合成全序 → 游戏用途核对 → 版本文件 → 登录浏览器接口。"""
import base64
import json
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from check_yearbook_access import AUTHOR, OTHER, READER, REPLAYS, auth, client, get, read
from yearbook_online_fixture import PUBLIC_HEADERS, PUBLIC_ORIGIN, setup

API = '/api/yearbook/2026/challenges'
CURRENT = API + '/current'


def check(f):
    from core import config
    from test.test_yearbook_quiz import approve, quiz_book, sample
    from webapp.app import app
    from webapp.yearbook import challenge

    http, other_browser = f.http, client(app)
    ctx = sample()
    clip, = read(f.folder / 'manifest.json')['clips']
    ctx.clips = {mid: clip for mid in ctx.game_clips}
    quiz_book.build(ctx)
    banks = approve(ctx)
    available = get(http, CURRENT).json()
    assert available['current'] is None and all(not c['count'] for c in available['available'])
    get(http, CURRENT, 401, None)
    get(http, CURRENT + '?user_id=' + AUTHOR, 422, OTHER)
    for key, raw in ctx.facts['question_assets'].items():
        f.replace('questions/media/' + key, raw)
    public = banks['*']
    text = next(q for q in public if q['variant'] == 'text')
    f.replace('questions/public.json', [dict(text, variant='action')])
    get(http, CURRENT, 503)
    f.replace('questions/public.json', public)
    f.replace('questions/' + f.people[AUTHOR] + '.json', banks['70101'])
    counts = get(http, CURRENT).json()['available']
    assert len(counts) == 6 and all(row['count'] >= 20 for row in counts)
    assert not get(http, CURRENT, 200, OTHER).json()['available'][-1]['count']

    def request(path, body, uid=AUTHOR, browser=http):
        return browser.request('DELETE' if path == CURRENT else 'POST', path,
                               json={'revision': f.version, **body}, headers={**auth(uid), **PUBLIC_HEADERS})

    def write(path, body, status=200, uid=AUTHOR):
        result = request(path, body, uid)
        assert result.status_code == status, (path, result.status_code, result.text[:100])
        if status == 200:
            assert result.json()['revision'] == f.version
        return result.json()

    def start(kind, size=5, mode='fixed', difficulty='normal'):
        return dict(kind=kind, size=size, mode=mode, difficulty=difficulty)

    def choose(turn):
        return dict(game=turn['game'], step=turn['step'], choice=turn['choices'][0]['key'])

    def race(path, body):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda b: request(path, body, browser=b), (http, other_browser)))
        assert sorted(r.status_code for r in results) == [200, 409], [r.status_code for r in results]
        return next(r.json() for r in results if r.status_code == 200)

    def assert_no_record():
        with closing(sqlite3.connect(config.DB_PATH)) as conn:
            assert not conn.execute('SELECT 1 FROM yearbook_progress WHERE year=? AND user_id=?', (2026, AUTHOR)).fetchall()
        now = get(other_browser, CURRENT).json()
        assert now['current'] is None and not now['reviews'] and 'score_png_base64' not in now

    turn = write(API, start('D00'))
    refused = http.post(API + '/answer', json={'revision': f.version, **choose(turn)},
                        headers={**auth(AUTHOR), 'Origin': 'https://other.example'})
    assert refused.status_code == 403 and get(other_browser, CURRENT).json()['current'] == turn
    write(CURRENT, dict(game=turn['game']))
    assert_no_record()
    write(API, start('D05'), 422, OTHER)
    write(API, start('D05'), 422, READER)
    write(API, start('D01', 4), 422)
    write(API, start('D01', difficulty='hard'), 422)
    write(API, dict(start('D04'), user_id=OTHER), 422)
    write(API, dict(start('D04'), revision='a'*32), 409)
    pool = [challenge._Question.model_validate(q) for q in public]
    for kind in ('D00', 'D04'):
        for mode in ('fixed', 'random'):
            params = challenge.ChallengeStart.model_validate(dict(revision=f.version, **start(kind, 20, mode)))
            for _ in range(12):
                order = challenge._select(pool, params)
                assert len(set(order)) == 20
                shown = set()
                for i in order:
                    q = pool[i]
                    assert not q.full or q.full not in shown
                    shown.update([q.image, *(c.image for c in q.choices)])
    fixed = {}
    months = set()
    for kind in ('D00', 'D01', 'D02', 'D03', 'D04', 'D05'):
        for mode in ('fixed', 'random'):
            for size in (5, 10, 20):
                turn = write(API, start(kind, size, mode))
                assert turn['step'] == 0 and turn['kind'] == kind and turn['size'] == size and turn['mode'] == mode
                if mode == 'fixed':
                    assert fixed.setdefault(kind, turn['prompt']) == turn['prompt']
                if kind == 'D03':
                    assert len(turn['choices']) == 4
                    if mode == 'fixed':
                        months.add(frozenset(c['text'] for c in turn['choices']))
                write(CURRENT, dict(game=turn['game']))
    assert_no_record()
    assert len(months) == 1
    print('ok: 六入口 × 两种选取 × 三档题量，固定顺序、题量不足、个人隔离与放弃')

    follow = next(q for q in public if q['kind'] == 'D02')
    quote = follow['prompt'].split('\n')[1]
    speaker = next(q for q in public if q['kind'] == 'D01' and q['prompt'].endswith(quote))
    sticker = next(q for q in public if q['variant'] == 'first')
    months_pair = [q for q in public if q['kind'] == 'D03'][:2]
    assert speaker['clip'] == follow['clip'] == sticker['clip'] == clip
    for mode in ('fixed', 'random'):
        # 同一句的发言者、后续，以及另一个题干的表情包都能回到同一片段。
        f.replace('questions/public.json', [speaker, follow, sticker, *months_pair])
        turn = write(API, start('D00', mode=mode))
        for step, kind in enumerate(('D01', 'D02', 'D03', 'D04', 'D03')):
            assert turn['category'] == kind and turn['step'] == step
            result = write(API + '/answer', choose(turn))
            assert result['review']['clip'] == (clip if kind == 'D04' else '')
            assert result['review_clips'] == ([clip, clip, '', clip, ''] if step == 4 else [])
            turn = result['current']
            if turn:
                resumed = get(other_browser, CURRENT).json()
                assert resumed['current'] == turn
                expected = [clip, clip, '', clip] if step == 3 else [''] * (step + 1)
                assert [r['clip'] for r in resumed['reviews']] == expected
        assert not turn
        assert_no_record()
    # 专项只抽前五题，第六题也关联该片段，但不应挡住首题回放。
    speakers = [q for q in public if q['kind'] == 'D01'][:6]
    f.replace('questions/public.json', [speakers[0], *(dict(q, clip='') for q in speakers[1:5]), speakers[5]])
    turn = write(API, start('D01'))
    result = write(API + '/answer', choose(turn))
    assert result['review']['clip'] == clip
    assert get(other_browser, CURRENT).json()['reviews'] == [result['review']]
    get(http, REPLAYS + clip)
    write(CURRENT, dict(game=turn['game']))
    # 后一题的主入口不同，但前一题的回放涵盖了它的来源。
    overlaps = [speakers[0], dict(speakers[1], clip='', also_in=[clip]),
                *(dict(q, clip='') for q in speakers[2:5])]
    f.replace('questions/public.json', overlaps)
    turn = write(API, start('D01'))
    result = write(API + '/answer', choose(turn))
    assert not result['review']['clip'] and 'also_in' not in json.dumps(result)
    assert not get(other_browser, CURRENT).json()['reviews'][0]['clip']
    write(API + '/answer', choose(result['current']))
    assert get(other_browser, CURRENT).json()['reviews'][0]['clip'] == clip
    write(CURRENT, dict(game=turn['game']))
    f.replace('questions/public.json', [dict(overlaps[1], also_in=['0'*32])])
    get(http, CURRENT, 503)
    f.replace('questions/public.json', public)
    print('ok: 同片段和重叠片段延迟回放，跨浏览器解除冲突，末答恢复许可入口')

    turn = race(API, start('D00', 20))
    write(API, start('D00'), 409)
    assert not get(http, CURRENT, 200, OTHER).json()['current']
    write(API + '/answer', choose(turn), 409, OTHER)
    write(API + '/answer', dict(choose(turn), choice='c'*32), 422)
    write(CURRENT, dict(game=turn['game']), 409, OTHER)
    write(CURRENT, dict(game='c'*32), 409)
    answered, history, questions, chosen = [], set(), [], []
    result = None
    for step in range(20):
        assert turn['step'] == step and turn['category'] == f'D0{1 + step%4}'
        assert not {'correct', 'answer', 'clip', 'reveal', 'trend', 'variant', 'full'} & turn.keys()
        assert all(set(c) == {'key', 'text', 'image'} for c in turn['choices'])
        assert len({c['key'] for c in turn['choices']}) == len(turn['choices'])
        assert not any(key in json.dumps(turn) for key in ctx.facts['question_assets'])
        snapshot = get(other_browser, CURRENT).json()
        assert snapshot['current'] == turn and snapshot['reviews'] == answered
        images = [c['image'] for c in turn['choices'] if c['image']]
        raw = get(http, turn['image']).content if turn['image'] else b''
        if images:
            get(http, images[0], 404, OTHER)
            get(http, images[0], 200)
        q, = [q for q in public if q['prompt'] == turn['prompt'] and ctx.facts['question_assets'].get(q['image'], b'') == raw]
        full = ctx.facts['question_assets'].get(q['full'])
        if q['variant'] == 'crop':
            get(http, '/api/yearbook/2026/media/' + q['full'], 404)
            assert raw != full and all(get(http, url).content != full for url in images)
        identity = q['prompt'], q['image']
        assert identity not in history
        history.add(identity)
        selection = choose(turn)
        first = turn['choices'][0]
        picked = get(http, first['image']).content if first['image'] else b''
        index, = [i for i,c in enumerate(q['choices']) if c['text'] == first['text'] and
                  ctx.facts['question_assets'].get(c['image'], b'') == picked]
        chosen.append(index)
        questions.append(challenge._Question.model_validate(q))
        # 末题结算不能依赖 VPS 的字体，也不能让两个并发请求都拿到成绩。
        with patch('PIL.ImageFont.truetype', side_effect=OSError('站点无字体')):
            result = race(API + '/answer', selection) if step in (0, 19) else write(API + '/answer', selection)
        answered.append(result['review'])
        assert answered[-1]['correct'] == (index == q['correct']) and answered[-1]['reveal'] == q['reveal']
        assert answered[-1]['trend'] == q['trend']
        assert answered[-1]['clip'] == (clip if step == 19 else '')
        assert result['review_clips'] == ([q.clip for q in questions] if step == 19 else [])
        if q['variant'] == 'crop':
            assert base64.b64decode(answered[-1]['image_png_base64']) == full
        if images:
            get(http, images[0], 404)
        if step < 19:
            assert not result['title'] and not result['score_png_base64']
        turn = result['current']
    assert {q.variant for q in questions if q.kind == 'D02'} == {'image', 'text'}
    assert {q.variant for q in questions if q.kind == 'D04'} == {'first', 'most', 'champion', 'range', 'crop'}
    from scripts.yearbook.keepsakes import score_sheet
    with Image.open(BytesIO(score_sheet())) as sheet:
        assert result and not turn and (result['title'], result['score_png_base64']) == challenge._score(questions, chosen, sheet)
    png = base64.b64decode(result['score_png_base64'])
    with Image.open(BytesIO(png)) as image:
        assert image.format == 'PNG' and image.size == (1080, 1350) and not image.info
        assert image.crop((34, 34, 35, 1317)).getcolors() == [(1283, (163, 118, 54))]
    assert_no_record()
    print('ok: 跨浏览器续局、同局/同位置/末答竞争、即时证据、裁切与旧链、成绩单及无完成记录')

    turn = write(API, start('D03', difficulty='hard'))
    assert len(turn['choices']) == 12
    old = dict(choose(turn), revision=f.version)
    f.apply('b')
    assert not get(http, CURRENT).json()['current']
    write(API + '/answer', old, 409)
    f.apply('a')
    assert not get(http, CURRENT).json()['current']
    write(API + '/answer', old, 409)
    turn = write(API, start('D05', mode='random'))
    for i in range(5):
        assert turn['category'] == 'D05'
        turn = write(API + '/answer', choose(turn))['current']
    assert_no_record()
    f.replace('questions/public.json', [public[0], public[0]])
    get(http, CURRENT, 503)
    print('ok: 困难十二选一、跨版及重启用失效、本人随机局、重复题拒读')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check(setup(tmp, public_origin=PUBLIC_ORIGIN))
