"""仅使用内存中的合成全序与本批核算值；不打开工作台或站点。"""
import json

from scripts.yearbook.awards_book import build
from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.edition_context import BookContext


_DAY = 86_400_000
_START = 1767196800000  # 北京时间 2026-01-01 00:00
_NAMES = {'a': '青松', 'b': '云雀', 'c': '长风', 'd': '归舟'}


def msg(at, uid='a', text='早', *, reply=(), image='', gap=False):
    parts = [dict(type='reply', id='private-' + str(i)) for i in reply]
    if text:
        parts.append(dict(type='text', text=text))
    if image:
        parts.append(dict(type='image', key=image))
    return dict(ms=_START + at, sender=uid, bot=uid == 'bot', break_before=gap, parts=parts)


def book(rows, *, facts=None, names=None, approvals=None, **options):
    ctx = BookContext(rows=[dict(r, id='private-' + str(i)) for i, r in enumerate(rows)],
                      names=_NAMES if names is None else names, facts=facts or {}, **options)
    for key, (signature, purposes) in (approvals or {}).items():
        ctx.signatures[key] = signature
        for purpose in purposes:
            ctx.approved[purpose].add(key)
    build(ctx)
    return ctx


def approve(ctx, *purposes):
    return {key: (fingerprint(item), purposes) for key, item in ctx.candidates.items()}


def test_no_contribution_no_award_or_personal_claim():
    ctx = book([msg(0, 'bot')])
    assert list(ctx.facts['awards']) == [f'R{i:02}' for i in range(1, 31) if i not in (25, 27)]
    assert all(r['reason'] and not r['winners'] for r in ctx.facts['awards'].values())
    assert all(not r['sample'] and r['reason'] for r in ctx.facts['fun'].values())
    assert not ctx.candidates and not ctx.facts['wins']
    assert 'titles' not in ctx.facts
    assert all(not page['blocks'] for page in ctx.chapters.values())


def test_r01_to_r05_and_r07_natural_days_complete_nights_and_gap_on_bot():
    h = 3_600_000
    rows = [msg(0), msg(22*h, 'b'), msg(_DAY), msg(_DAY + 6*h - 1, 'b'), msg(_DAY + 6*h),
            msg(3*_DAY, 'a'), msg(3*_DAY + 1, 'bot', gap=True), msg(4*_DAY, 'b')]
    awards = book(rows).facts['awards']
    for key, uid, n in [('R01', 'a', 4), ('R04', 'a', 3), ('R07', 'a', 3)]:
        assert awards[key]['winners'] == [uid] and awards[key]['value'] == n, key
    assert awards['R05']['winners'] == ['b', 'a'] and awards['R05']['value'] == 1
    assert awards['R02']['winners'] == ['a', 'b'] and awards['R02']['value'] == 3
    assert awards['R03']['winners'] == ['a', 'b'] and awards['R03']['value'] == 2
    partial = book([msg(1), msg(22*h+1, gap=True), msg(_DAY + 6*h)]).facts['awards']
    assert partial['R04']['reason'] and partial['R05']['value'] == 1


def test_r06_r24_quiet_exactly_half_hour_and_per_person_disjoint_windows():
    t = 1_800_000
    rows = [msg(0, 'd'), msg(t), msg(t + 10), msg(t + 20, 'b'), msg(t + 30, 'c'), msg(t + 300_000, 'd')]
    ctx = book(rows)
    assert ctx.facts['awards']['R06']['winners'] == ['a']
    assert ctx.facts['awards']['R24']['value'] == 1
    assert ctx.facts['fun']['wake']['value'] == 1
    rows[-1] = msg(t + 300_001, 'd')
    assert book(rows).facts['awards']['R06']['reason']
    rows[1]['break_before'] = True
    assert book(rows).facts['fun']['wake']['sample'] == 1
    rows[-1] = msg(t + 300_000, 'bot')
    assert book(rows).facts['awards']['R24']['reason']


def test_r08_to_r14_valid_text_thresholds_and_exact_mean():
    rows = [msg(0, text='字'*100), msg(1, text='字'*98 + ' https://resource.invalid/x 字'),
            msg(2, text='哈哈哈哈呵呵嘻嘻233笑死?？'),
            msg(3, text='/打卡 哈哈？？'), msg(4, text='/尚未识别 ？'), msg(5, text='笑死')]
    rows.extend(msg(i+6, 'b') for i in range(99))
    facts = {'grass': {'a': 1, 'b': 2}, 'repeats': {'a': 3, 'b': 1}}
    awards = book(rows, facts=facts).facts['awards']
    assert awards['R08']['value'] == 199 + len('哈哈哈哈呵呵嘻嘻233笑死?？笑死')
    assert awards['R09']['value'] == 1 and awards['R10']['reason']
    assert awards['R11']['winners'] == ['b'] and awards['R11']['value'] == 2
    assert awards['R12']['value'] == 2 and awards['R13']['value'] == 2
    assert awards['R14']['value'] == 3 and awards['R14']['winners'] == ['a']
    rows.append(msg(106, 'b', '两个'))
    rows.extend(msg(107+i, 'c', '两个' if i == 0 else '早') for i in range(101))
    best = book(rows).facts['awards']['R10']
    assert best['winners'] == ['c'] and best['ratios'] == [[102, 101]]


def test_r15_to_r19_r29_r30_without_yearbook_titles():
    facts = {'sticker_counts': {'a': {'one': 15, 'two': 5}, 'b': {'one': 19}},
             'adoptions': {'a': 1}, 'sticker_repeats': {'b': 2},
             'bot_counts': {'a': {'打卡': 10}, 'b': {'打卡': 2, '抽卡': 7}},
             'repeats': {'a': 3, 'b': 2}, 'vocabulary': {'a': 100, 'b': 99}}
    rows = [msg(0, 'b')] + [msg(n*_DAY) for n in range(30)]
    ctx = book(rows, facts=facts)
    awards = ctx.facts['awards']
    for key, uid, n in [('R15', 'a', 2), ('R16', 'a', 20), ('R17', 'a', 1), ('R19', 'b', 2),
                        ('R29', 'a', 10), ('R30', 'b', 2)]:
        assert awards[key]['winners'] == [uid] and awards[key]['value'] == n, key
    assert awards['R18']['ratios'] == [[15, 20]] and awards['R18']['winners'] == ['a']
    assert 'titles' not in ctx.facts


def test_r20_to_r23_r28_replies_dedup_self_cycles_boundary_and_same_second():
    rows = [msg(0, text='问题？', reply=(1,)), msg(900, 'b', reply=(0, 0)), msg(1000, 'b', reply=(1,)),
            msg(2000, 'b', reply=(2,)), msg(3000, 'c', reply=(0,)), msg(120_000, 'd', reply=(0,)),
            msg(130_000, 'b', reply=(4,), gap=True), msg(200_000, 'bot', reply=(0,)), msg(220_000, 'c', reply=(7,))]
    ctx = book(rows)
    awards, fun = ctx.facts['awards'], ctx.facts['fun']
    assert awards['R20']['winners'] == ['b'] and awards['R20']['value'] == 2
    assert awards['R21']['winners'] == ['b'] and awards['R21']['value'] == 2
    assert awards['R22']['winners'] == ['a'] and awards['R22']['value'] == 3
    assert awards['R23']['ms'] == 127_000 and awards['R23']['winners'] == ['b']
    assert awards['R28']['ms'] == 0 and awards['R28']['winners'] == ['b']
    assert fun['fast']['value'] == 0 and fun['quick']['value'] == 2
    assert fun['depth']['value'] == 3 and fun['depth']['people'] == 2
    assert fun['self']['value'] == fun['self_chain']['value'] == 2
    assert fun['answered']['value'] == fun['answered']['sample'] == 1
    assert not book([msg(0, text='？'), msg(1)]).facts['fun']['answered']['value']


def test_r26_r27_closed_windows_truncation_departure_and_no_inference():
    rows = [msg(0, text='晚安！')] + [msg(n * 60_000) for n in (1, 10, 30, 60)]
    rows += [msg(4_000_000, 'b', '我睡了。'), msg(4_000_100, 'b', '晚安啦'), msg(4_000_200, 'b', '晚安'),
             msg(4_000_300, 'bot', gap=True), msg(4_000_400, 'b')]
    ctx = book(rows)
    awards, fun = ctx.facts['awards'], ctx.facts['fun']
    assert awards['R26']['value'] == 1 and awards['R26']['winners'] == ['a', 'b']
    assert 'R27' not in awards and fun['monologue']['value'] == 5
    assert fun['span']['value'] == 3_600_000
    for n, minutes in enumerate((1, 10, 30, 60), 1):
        event = fun[f'night{minutes}']
        assert event['messages'] == n + 1 and event['unknown'] == 0 and event['sample'] == event['value'] == 2
    assert fun['next']['value'] == 100 and fun['next']['observed'] == fun['next']['sample'] == 3
    assert not ctx.chapters['A10']['blocks'] and not ctx.chapters['A11']['blocks']
    public = book(rows, approvals=approve(ctx, 'excerpt')).chapters['A10']
    text = json.dumps(public, ensure_ascii=False)
    assert '青松' not in text and '云雀' not in text and '睡着' not in text and 'private-' not in text


def test_fun_four_sections_repetition_images_relay_and_separate_replay_permission():
    rows = [msg(0, 'a', '春风'), msg(1, 'b', '风来'), msg(2, 'c', '春风'),
            msg(3, 'a', '', image='raw-image'), msg(4, 'b', '', image='copy'), msg(5, 'c', '', image='third'),
            msg(6, 'b', '春风', image='mixed'), msg(120_002, 'b', '春风'), msg(120_003, 'a', '春风', gap=True),
            msg(120_004, 'a', '晚安'), msg(120_005, 'a')]
    kwargs = dict(clips={'private-1': 'e'*32, 'private-4': 'f'*32}, image_groups={'copy': 'raw-image'})
    ctx = book(rows, **kwargs)
    fun = ctx.facts['fun']
    assert fun['images']['value'] == fun['picture_run']['value'] == fun['picture_talk']['people'] == 3
    assert fun['words']['value'] == 2 and fun['pictures']['value'] == 1
    assert fun['hour']['value'] == fun['special']['value'] == 7
    assert fun['relay']['value'] == 7 and fun['same_second']['value'] == 2 and fun['chain']['value'] == 2
    assert not book(rows, approvals=approve(ctx, 'replay'), **kwargs).chapters['A10']['blocks']
    public = book(rows, approvals=approve(ctx, 'excerpt'), **kwargs).chapters['A10']
    assert [b['key'] for b in public['blocks']] == ['contrast', 'patterns', 'limits', 'coincidences']
    assert [item['clip'] for b in public['blocks'] for item in b['items'] if item['clip']] == ['e'*32, 'f'*32]
    text = json.dumps(public, ensure_ascii=False)
    assert all(value not in text for value in ('春风', 'raw-image', 'copy', 'private-', '混合'))


def test_complete_ten_minute_bins_zero_base_and_reading_estimate():
    rows = [msg(i) for i in range(7)] + [msg(600_000+i) for i in range(21)]
    rows += [msg(1_800_000+i) for i in range(20)] + [msg(2_400_000, 'bot')]
    fun = book(rows).facts['fun']
    assert fun['unread']['value'] == fun['surge']['value'] == fun['from_zero']['value'] == 1
    assert fun['surge']['sample'] == 3
    rows[7]['break_before'] = True
    assert book(rows[:-1]).facts['fun']['surge']['value'] == 1
    assert not book(rows[:-1]).facts['fun']['from_zero']['value']


def test_ties_independent_permissions_and_changed_basis_no_promotion():
    for size in (2, 3, 4):
        rows = [msg(i, uid) for i, uid in enumerate('abcd'[:size])]
        pending = book(rows)
        ctx = book(rows, approvals=approve(pending, 'excerpt'))
        assert not ctx.chapters['A11'].get('lead') and '并列' in ctx.chapters['A11']['note']
        first = ctx.chapters['A11']['blocks'][0]
        assert first['key'] == 'R01' and 'R25' not in ctx.facts['awards']
        if size == 4:
            assert first['items'][0]['tags'] == ['群体成就'] and len(first['items']) == 1
            assert all('话痨' not in values for values in ctx.facts['wins'].values())
        else:
            assert len(first['items']) == size and first['items'][0]['tags'] == ['共同获奖']
            assert ctx.facts['wins']['a'][:3] == ['话痨', '常驻居民', '全勤选手']
        assert ctx.facts['wins_share'] == ctx.facts['wins_offline'] == {}
    rows = [msg(0, 'a'), msg(1, 'a'), msg(2, 'b')]
    pending = book(rows)
    share = book(rows, approvals=approve(pending, 'excerpt', 'share'))
    assert share.facts['wins_share'] == share.facts['wins'] and not share.facts['wins_offline']
    offline = book(rows, approvals=approve(pending, 'excerpt', 'offline'))
    assert offline.facts['wins_offline'] == offline.facts['wins'] and not offline.facts['wins_share']
    assert not book(rows, approvals=approve(pending, 'share', 'offline')).facts['wins']
    decisions = approve(pending, 'excerpt', 'share', 'offline')
    key = next(k for k, v in pending.candidates.items() if v['title'].startswith('R01'))
    del decisions[key]
    withdrawn = book(rows, approvals=decisions)
    assert all('话痨' not in wins for name in ('wins', 'wins_share', 'wins_offline') for wins in withdrawn.facts[name].values())
    assert not any(b['key'] == 'R01' for b in withdrawn.chapters['A11']['blocks'])
    changed = book(rows+[msg(3)], approvals=approve(pending, 'excerpt'))
    assert '话痨' not in changed.facts['wins'].get('a', [])
    assert book(rows, names={'b': '云雀'}).facts['awards']['R01']['reason']


def test_own_evidence_tie_order_clean_text_and_history_alias():
    menu = dict(group='demo', verified=True, evidence='合成生效记录', version='一', from_ms=_START,
                functions=[dict(category='小埃', name='合成指令', aliases=['早呀'])])
    rows = [msg(0, 'a', '早呀 哈哈？'), msg(1, 'b', '问？'), msg(2, 'a', '问？'),
            msg(3, 'c', 'https://example.invalid/' + '哈'*101 + '?'), msg(4, 'd', '8888888')]
    ctx = book(rows, sources={'group': 'demo', 'bot': {'versions': [menu]}})
    awards = ctx.facts['awards']
    assert awards['R08']['value'] == 2 and awards['R09']['reason'] and awards['R13']['reason']
    assert awards['R12']['value'] == 1 and awards['R12']['winners'] == ['b', 'a']
    assert ctx.facts['fun']['answered']['sample'] == 2


def test_complete_sequence_counts_a_second_once_and_keeps_chains_across_markers():
    rows = [msg(0, 'a'), msg(1, 'b'), msg(2, 'bot', gap=True), msg(3, 'c'), msg(4, 'd')]
    fun = book(rows).facts['fun']
    assert fun['same_second']['value'] == fun['same_second']['sample'] == 1
    assert fun['words']['value'] == 3 and fun['chain']['value'] == fun['relay']['value'] == 4
    lone = book([msg(0, text='晚安'), msg(1, 'bot', gap=True), msg(2)]).facts
    assert lone['fun']['night1']['value'] == 1 and not lone['fun']['night1']['unknown']
    assert lone['awards']['R26']['value'] == 1 and 'R27' not in lone['awards']
