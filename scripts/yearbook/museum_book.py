"""从整批群友消息核算馆藏；统计、独立展示和单张下载分别判定。"""
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from itertools import islice
from typing import NamedTuple

from scripts.prepare_yearbook import local
from scripts.yearbook.edition_context import BookContext, candidate_token
from scripts.yearbook.release import display, opaque

_DAY = 86_400_000
_HALLS = (
    ("镇馆之宝", "按发送次数看"), ("全民所有制", "按使用人数看"),
    ("传世经典", "按首末跨度看"), ("日常必需品", "按使用天数看"),
    ("昙花一现", "至少 5 次，7 天内占八成以上，此后整整 30 天未再出现"),
    ("考古发现", "至少沉寂 30 天后再次出现"), ("私人收藏", "只有一位群友用过，至少 5 次"),
    ("复读现场", "两分钟内至少三位群友复读同一张图"),
    ("年度新品", "10 月起年内首见，7 天内已有至少三位群友用过"),
    ("月度精选", "各月冠军与不重复的月度代表图"),
)


class _Use(NamedTuple):
    key: str
    uid: str
    mid: str
    ms: int
    day: date


def _scan(ctx):
    groups, stickers, faces = defaultdict(list), set(), defaultdict(Counter)
    people, monthly = {}, defaultdict(Counter)
    for row in ctx.rows:
        if row['bot']:
            continue
        uid = row['sender']
        people[uid] = None
        for part in row['parts']:
            kind = part['type']
            if kind == 'face':
                label = part.get('label') or f"[QQ表情 {part['id']}]"
                faces[uid][display(label, ctx.identities)] += 1
            if kind not in ('market_face', 'image'):
                continue
            key = part['key']
            family = ctx.image_groups.get(key, key)
            if kind == 'market_face' or part.get('subtype') == 'sticker':
                stickers.add(family)
            day = local(row['ms']).date()
            groups[family].append(_Use(key, uid, row['id'], row['ms'], day))
            monthly[day.month][family] += 1  # 同分按本月而非全年首次证据排序。
    for family in groups.keys() - stickers:
        uses = groups[family]
        if len({u.uid for u in uses}) < 2 or not any(ctx.allowed('image:' + u.key) for u in uses):
            del groups[family]
            for u in uses:
                monthly[u.day.month].pop(family, None)
    return groups, people, faces, monthly


def _burst(uses, cutoff):
    if len(uses) < 5:
        return None
    # 滚动 7×24 小时；先求全局峰值，再查并列峰中是否存在可证的完整消退窗。
    peak = right = 0
    result = None
    for left, start in enumerate(uses):
        stop = start.ms + 7 * _DAY
        while right < len(uses) and uses[right].ms < stop:
            right += 1
        count = right - left
        if count > peak:
            peak, result = count, None
        until = stop + 30 * _DAY
        if (result is None and count == peak and count * 5 >= len(uses) * 4
                and cutoff >= until - 1
                and (right == len(uses) or uses[right].ms >= until)):
            result = f"{local(start.ms):%m月%d日 %H:%M:%S} 起 7 天内 {count}/{len(uses)} 次，随后 30 天未再出现"
    return result


def _special(uses, cutoff, counts, rounds):
    notes = {}
    if burst := _burst(uses, cutoff):
        notes['昙花一现'] = burst
    for a, b in zip(uses, uses[1:]):
        if b.ms - a.ms >= 30 * _DAY:
            notes['考古发现'] = f"{a.day:%m月%d日} 到 {b.day:%m月%d日}，相隔 {(b.ms-a.ms)//_DAY} 整天"
            break
    if len(counts) == 1 and len(uses) >= 5:
        notes['私人收藏'] = f"同一位群友发了 {len(uses)} 次"
    if rounds:
        notes['复读现场'] = f"参与了 {rounds} 轮图片集体复读"
    first = uses[0]
    if first.day.month >= 10:
        reached = set()
        for use in uses:
            if use.ms >= first.ms + 7 * _DAY:
                break
            reached.add(use.uid)
            if len(reached) == 3:
                notes['年度新品'] = f"{first.day:%m月%d日} 首见，{use.day:%m月%d日} 已有 3 人用过"
                break
    return notes


def _picture(ctx, key):
    return dict(image=ctx.media[key], thumb=ctx.thumbs.get(key, ''),
                tags=['动图'] if key in ctx.animated else [], export_url=ctx.downloads.get(key, ''))


def _history(ctx, family, uses, counts, keys):
    first = {}
    for u in uses:
        first.setdefault(u.uid, u)
    people = [dict(label=ctx.names.get(uid, ''), value=f'{counts[uid]} 次',
                   note=f'{local(u.ms):%m月%d日 %H:%M:%S}') for uid, u in first.items()]
    if all(p['label'] for p in people) and ctx.offer(
            'fun', 'museum:history:' + family, '表情包传播史 · 按年内首用顺序点名',
            '；'.join(f"{p['note']} {p['label']}（全年 {p['value']}）" for p in people),
            anchors=[u.mid for u in first.values()], deps=['image:' + k for k in keys],
            evidence={'counts': dict(counts), 'first_ms': [u.ms for u in first.values()]}):
        return people
    arrivals = Counter(u.day for u in first.values())
    return [dict(label=f'{d:%m月%d日}', value=f'{n} 人首次使用') for d, n in arrivals.items()]


def _entry(ctx, family, uses, counts, months, keys, values):
    number = len(ctx.museum) + 1
    label = f'藏品 {number:04}'
    start, end = uses[0].day, uses[-1].day
    rounds = ctx.facts.get('image_repeat_rounds', {}).get(family, 0)
    special = _special(uses, ctx.stats.get('cutoff_ms', ctx.rows[-1]['ms']), counts, rounds)
    item: dict = dict(label=label, entry=opaque(), values=values,
                      note=f'{start:%m月%d日} — {end:%m月%d日}', **_picture(ctx, keys[0]))
    item['tags'].extend([name for name, _ in _HALLS[:4]] + list(special))
    ctx.museum.append(item)
    first_month = local(ctx.stats.get('start_ms', ctx.rows[0]['ms'])).month
    last_month = local(ctx.stats.get('cutoff_ms', ctx.rows[-1]['ms'])).month
    trend = [n if first_month <= m <= last_month else None for m, n in enumerate(months, 1)]
    blocks = [dict(key='exhibit', items=[item]),
              dict(key='trend', title='每月发送次数', note='「—」表示这个月不在统计范围内。' if None in trend else '',
                   items=[dict(label=label, values=trend)]),
              dict(key='history', title='传播史', note='按今年在群里第一次使用的时间排序，不代表谁是原作者。',
                   items=_history(ctx, family, uses, counts, keys))]
    if special:
        blocks.append(dict(key='halls', title='入馆手记', items=[dict(label=k, note=v) for k, v in special.items()]))
    if len(keys) > 1:
        original = Counter(u.key for u in uses)
        blocks.append(dict(key='variants', title='同一藏品的不同版本', items=[
            dict(label=f'版本 {i}', value=f'{original[key]} 次', **_picture(ctx, key))
            for i, key in enumerate(keys, 1)]))
    clips = {}
    for u in uses:
        if u.key in keys and u.mid in ctx.clips:
            clips.setdefault(ctx.clips[u.mid], f'{local(u.ms):%m月%d日 %H:%M}')
    if clips:
        blocks.append(dict(key='replays', title='回到当时', items=[dict(label=t, clip=c) for c, t in clips.items()]))
    ctx.entries[item['entry']] = dict(key='T05', title=label, blocks=blocks)
    return item


def _ranked(scores):
    # 先对全部馆藏排竞赛名次，再筛可展示项；首末跨度可以为零。
    last, rank = None, 0
    for i, (key, score) in enumerate(scores.most_common(), 1):
        if score != last:
            last, rank = score, i
        yield key, score, rank


def _monthly(by_month, visible):
    wall, champions, used = [], [], set()
    for month, counts in sorted(by_month.items()):
        picked = False
        for key, count, rank in _ranked(counts):
            if key not in visible:
                continue
            item = visible[key]
            card = dict(item, key=f'{month:02}', value=f'{month} 月 · {count} 次', note=f'当月第 {rank} 名')
            if rank == 1:
                champions.append(card)
            if not picked and key not in used:
                used.add(key)
                picked = True
                wall.append(card)
            elif rank > 1:
                continue
            if '月度精选' not in item['tags']:
                item['tags'].append('月度精选')
    return [dict(key='wall', title='十二个月代表墙', note='每月从还没上墙的藏品里选发送次数最多的，名次仍按当月全部藏品计算。', items=wall),
            dict(key='champions', title='月度冠军', note='当月发得最多的表情包。可以并列，也可以蝉联。', items=champions)]


def _same_award(ctx, award, winners, best):
    record = ctx.facts.get('awards', {}).get(award)
    if not record or record.get('group') or set(record['winners']) != set(winners):
        return False
    # wins 只含已核准且可署名的获奖记录。占比按原始分数比较，不能用展示值。
    if not all(record['title'] in ctx.facts['wins'].get(uid, []) for uid in winners):
        return False
    if 'ratios' in record:
        return all(Fraction(n, d) == best for n, d in record['ratios'])
    return record.get('value') == best


def _ecology(ctx, counts, firsts, adoptions, anchors):
    totals = {uid: c.total() for uid, c in counts.items()}
    shares = {uid: Fraction(max(c.values()), totals[uid]) for uid, c in counts.items() if totals[uid] >= 20}
    metrics = [
        ('R15', '收藏家', '用过的不同表情包', {uid: len(c) for uid, c in counts.items()}, '种'),
        ('R17', '供应商', '年内首用后被其他人采用', adoptions, '种'),
        ('R16', '批发商', '全年发送', totals, '次'),
        ('R18', '专一收藏家', '发送至少 20 次，单图最高占比', shares, ''),
        ('', '开拓者', '在群里年内最先使用', firsts, '种'),
        ('R19', '图片复读参与', '参与图片集体复读', ctx.facts.get('sticker_repeats', {}), '轮'),
    ]
    items = []
    for award, title, note, scores, unit in metrics:
        best = max(scores.values(), default=0)
        if not best:
            continue
        winners = [uid for uid, n in scores.items() if n == best]
        value = f'{float(best):.1%}' if not unit else f'{best} {unit}'
        names = [ctx.names.get(uid, '') for uid in winners]
        if not all(names) or not all(uid in anchors for uid in winners):
            continue
        key = 'museum:people:' + title
        approved = ctx.offer('fun', key, '馆内人物 · ' + title,
                             f"{note}：{value}，{'、'.join(names)}", [anchors[uid] for uid in winners],
                             evidence={uid: str(scores[uid]) for uid in winners})
        if 'fun:' + candidate_token('fun', key) in ctx.denied:
            continue
        if approved or _same_award(ctx, award, winners, best):
            items.append(dict(label=title, value=value, note=note, tags=names))
    return dict(key='ecology', title='表情包背后的人', items=items)


def build_people(ctx: BookContext):
    facts = ctx.facts
    block = _ecology(ctx, facts['sticker_counts'], facts['sticker_firsts'], facts['adoptions'], facts['sticker_anchors'])
    if block['items']:
        ctx.chapters['A08']['blocks'].append(block)


def _card(item, value):
    return dict(label=item['label'], value=value, image=item['image'], thumb=item['thumb'],
                entry=item['entry'], tags=['动图'] if '动图' in item['tags'] else [])


def _popular(items):
    return dict(key='group', title='全群热门表情包', items=[
        _card(x, f"全群 {x['values'][0]} 次") for x in items])


def _personal(uses, faces, adopted, visible, popular):
    counts = Counter({k: len(v) for k, v in uses.items()})
    total = counts.total()
    stats = [dict(label='表情包种类', value=f'{len(counts)} 种'), dict(label='发送次数', value=f'{total} 次'),
             dict(label='后来被采用', value=f'{len(adopted)} 种'), dict(label='QQ 表情', value=f'{faces.total()} 次')]
    blocks: list[dict] = [dict(key='stats', title='我的收藏记录', items=stats)]
    if faces:
        blocks.append(dict(key='faces', title='常用 QQ 表情', items=[
            dict(label=k, value=f'{n} 次') for k, n in faces.most_common()]))
    if counts:
        by_month = defaultdict(Counter)
        spans = {}
        for k, events in uses.items():
            spans[k] = (events[-1].day - events[0].day).days
            for event in events:
                by_month[event.day.month][k] += 1
        stats.append(dict(label='最长跨度', value=f'{max(spans.values())} 天'))
        for key, title, scores in [('favorite', '最常用的表情包', counts), ('adopted', '从你开始，后来大家也在用', adopted),
                                   ('longest', '陪你最久', spans), ('collection', '我的收藏墙', counts)]:
            peak = max(scores.values(), default=0)
            if (key == 'longest' and not peak) or (key == 'favorite' and peak == 1):
                continue
            items = [_card(visible[k], f'{n} 天' if key == 'longest' else f'{counts[k]} 次')
                     for k, n in sorted(scores.items(), key=lambda kv: -kv[1])
                     if k in visible and (key in ('collection', 'adopted') or n == peak)]
            if items:
                blocks.append(dict(key=key, title=title, items=items))
        months = []
        for m, c in sorted(by_month.items()):
            peak = max(c.values())
            months.extend(_card(visible[k], f'{m} 月 · {n} 次') for k, n in c.items() if k in visible and n == peak)
        if months:
            blocks.append(dict(key='months', title='每月最常用', items=months))
    if popular and not any(b['key'] == 'favorite' for b in blocks):
        blocks.append(_popular(popular))
    lead = f'今年你发了 {total} 次表情包。' if total else '今年没有你的表情包发送记录。'
    return dict(key='B08', title='你的表情包收藏', lead=lead, blocks=blocks)


def build(ctx: BookContext):
    groups, people, faces, monthly = _scan(ctx)
    personal, adopted = defaultdict(lambda: defaultdict(list)), defaultdict(Counter)
    firsts, adoptions, anchors = Counter(), Counter(), {}
    facts, visible = {}, {}
    annual = {order: Counter() for order in ('uses', 'people', 'days', 'span')}
    most_used = max(map(len, groups.values()), default=0)
    for family, uses in groups.items():
        first = uses[0].uid
        counts = Counter(u.uid for u in uses)
        keys = list(dict.fromkeys(u.key for u in uses))
        months = [0] * 12
        firsts[first] += 1
        if len(counts) > 1:
            adoptions[first] += 1
            adopted[first][family] = len(counts) - 1
        for u in uses:
            months[u.day.month-1] += 1
            personal[u.uid][family].append(u)
            anchors.setdefault(u.uid, u.mid)
        values = [len(uses), len(counts), len({u.day for u in uses}), (uses[-1].day - uses[0].day).days]
        for scores, value in zip(annual.values(), values):
            scores[family] = value
        approved = [k for k in keys if k in ctx.media]
        if approved:
            visible[family] = _entry(ctx, family, uses, counts, months, approved, values)
            if len(uses) == most_used:
                visible[family]['value'] = '镇馆之宝'
        facts[family] = dict(keys=keys, first=first, counts=dict(counts), months=months,
                             anchors=[u.mid for u in uses], entry=visible.get(family, {}).get('entry', ''))
    counts = {uid: Counter({k: len(v) for k, v in images.items()}) for uid, images in personal.items()}
    ctx.facts.update(museum=facts, sticker_counts=counts, adoptions=dict(adoptions),
                     sticker_firsts=firsts, sticker_anchors=anchors)
    blocks = _monthly(monthly, visible)
    blocks.insert(0, dict(key='halls', title='十座展馆', items=[
        dict(label=name, note=note, value=str(sum(name in it['tags'] for it in ctx.museum)))
        for name, note in _HALLS]))
    cabinet = {}
    for order, scores in annual.items():
        cards = (dict(visible[k], key=str(rank)) for k, _, rank in _ranked(scores) if k in visible)
        cabinet[order] = list(islice(cards, 6))
        blocks.append(dict(key=order, items=cabinet[order]))
    ctx.chapters['A08'] = dict(key='A08', title='表情包博物馆', blocks=blocks,
                               note='只统计群友发的图，每张算一次。同一藏品的不同版本合在一起算，人数和天数不重复计。')
    for uid in people:
        ctx.people.setdefault(uid, {})['B08'] = _personal(personal[uid], faces[uid], adopted[uid], visible, cabinet['uses'])
    popular = cabinet['uses']
    ctx.people.setdefault('', {})['B08'] = dict(
        key='B08', title='群里的表情包', lead='群体视角' if popular else '群体视角 · 暂无展出的表情包。',
        blocks=[_popular(popular)] if popular else [])
