"""个人篇：按清洗集中的实际发送者分片，片段只决定能否回到现场。"""
from collections import Counter, defaultdict
from datetime import date, timedelta

from scripts.prepare_yearbook import local
from scripts.yearbook.bot_book import command_matcher
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.facts import _text_kind
from scripts.yearbook.language_book import _NOISE
from scripts.yearbook.release import display


_WEEK = '一二三四五六日'


def _number(label, value, unit, **extra):
    return dict(label=label, value=f'{value:,} {unit}', **extra)


def _share(part, total):
    percent = 100 * part / total
    if 0 < percent < .01:
        return '不足 0.01%'
    if 99.99 < percent < 100:
        return '超过 99.99%'
    return f'{percent:.2f}%'


def _stamp(row):
    return local(row['ms']).strftime('%m 月 %d 日 %H:%M:%S')


def _hours(counts):
    return [counts[i] for i in range(24)]


def _footprints(days, start, end, enough, who):
    first = next(iter(days))
    months, weekdays = Counter(), Counter()
    previous, streak, longest = None, 0, 0
    for day, rows in days.items():
        months[day.month] += len(rows)
        weekdays[day.weekday()] += len(rows)
        streak = streak + 1 if previous and (day - previous).days == 1 else 1
        longest = max(longest, streak)
        previous = day
    year = (date(2026, 1, 1) + timedelta(days=n) for n in range(365))
    calendar = [len(days.get(day, ())) if start <= day <= end else None for day in year]
    blocks: list[dict] = [dict(key='calendar', items=[dict(label='逐日发言条数', values=calendar)])]
    details = [dict(label='年内首次发言', value=_stamp(days[first][0]))]
    if enough:
        peak = '、'.join(f'{m} 月' for m, n in months.items() if n == max(months.values()))
        favorite = '、'.join('星期' + _WEEK[w] for w, n in weekdays.items() if n == max(weekdays.values()))
        details.extend([dict(label='发言最多的月份', value=peak), _number('最长连续活跃', longest, '天'),
                        dict(label='发言最多的星期', value=favorite)])
    blocks.append(dict(key='dates', title='日历旁注', items=details))
    if enough:
        blocks.append(dict(key='months', title='每月发言量', items=[
            _number(f'{m} 月', months[m], '条') for m in range(start.month, end.month + 1)]))
    return dict(key='B03', title='你的年度足迹', lead=f'这一年，{who}有 {len(days)} 天在群里说过话。', blocks=blocks,
                note=f'颜色越深，发言越多。空白格在统计范围外，{end.month} 月只算到 {end.day} 日的截止时刻。')


def _clock(days, enough, who):
    sessions = [Counter(), Counter()]
    late = early = 0
    for day, rows in days.items():
        counts = Counter(local(r['ms']).hour for r in rows)
        sessions[day.weekday() >= 5].update(counts)
        late += any(h < 6 for h in counts)
        early += any(6 <= h < 9 for h in counts)
    total = sessions[0] + sessions[1]
    blocks: list[dict] = [dict(key='clock', items=[dict(label='每小时发言条数', values=_hours(total))])]
    if enough:
        lead = (f'有 {late} 天，{who}在凌晨发过消息。' if late else
                f'一天 24 个小时，{who}在其中 {len(total)} 个时段发过消息。')
        blocks.append(dict(key='periods', title='发言时段', items=[
            _number('凌晨 · 00:00 至 05:59', late, '天'), _number('清晨 · 06:00 至 08:59', early, '天'),
            _number('有发言的小时段', len(total), '个', note='每小时算一个时段，不是连续聊天的时长。'),
            dict(label='发言最多的小时段', value='、'.join(f'{h:02} 时' for h in range(24) if total[h] == max(total.values()))),
            dict(label='最早与最晚的钟点', value=f'{min(total):02} 时至 {max(total):02} 时', note='只比钟点，最早和最晚可能不在同一天。'),
            _number('工作日 · 周一至周五', sum(sessions[0].values()), '条', values=_hours(sessions[0])),
            _number('周末 · 周六、周日', sum(sessions[1].values()), '条', values=_hours(sessions[1])),
        ]))
    else:
        lead = f'{_stamp(next(iter(days.values()))[0])}，{who}在群里发了消息。'
        items = []
        for day, rows in days.items():
            shown = rows if len(rows) <= 10 else (rows[0], rows[-1])
            items.append(dict(label=f'{day.month} 月 {day.day} 日',
                              value='、'.join(local(r['ms']).strftime('%H:%M:%S') for r in shown),
                              note='仅列当天首末时刻' if len(rows) > 10 else ''))
        blocks.append(dict(key='times', title='记录到的时刻', items=items))
    return dict(key='B04', title='你的生物钟', lead=lead, blocks=blocks, note='北京时间 · 只记录发言时刻，不推断作息。')


def _busy(ctx, days, total, who):
    peak = max(map(len, days.values()))
    blocks = []
    for day, rows in days.items():
        if len(rows) != peak:
            continue
        hours = Counter(local(r['ms']).hour for r in rows)
        items: list[dict] = [dict(label='占全年发言', value=_share(peak, total)),
                             dict(label='当天首条', value=local(rows[0]['ms']).strftime('%H:%M:%S'))]
        if peak > 1:
            items.append(dict(label='当天末条', value=local(rows[-1]['ms']).strftime('%H:%M:%S')))
        items.append(dict(label='每小时发言条数', values=_hours(hours)))
        images, clips = {}, {}
        for row in rows:
            if clip := ctx.clips.get(row['id']):
                clips.setdefault(clip, _stamp(row))
            for part in row['parts']:
                if part['type'] in ('image', 'market_face') and (url := ctx.media.get(part['key'])):
                    key = part['key']
                    images.setdefault(url, dict(label=_stamp(row), image=url, thumb=ctx.thumbs.get(key, ''),
                                                tags=['动图'] if key in ctx.animated else []))
        items.extend(dict(label=stamp, clip=clip) for clip, stamp in clips.items())
        items.extend(images.values())
        blocks.append(dict(key='day', title=f'{day.month} 月 {day.day} 日', note='星期' + _WEEK[day.weekday()], items=items))
    return dict(key='B05', title='你最热闹的一天', lead=f'这一天，{who}发了 {peak:,} 条消息。', blocks=blocks,
                note=f'共有 {len(blocks)} 天并列。' if len(blocks) > 1 else '')


def _moments(ctx, rows, days):
    # 发布器只映射最终可见的消息；重叠片段也按本人首次出场的时间入池。
    chosen, themes = {}, Counter()
    peak = max(map(len, days.values()))
    for row in rows:
        mid = row['id']
        if mid not in ctx.clips or mid in ctx.hidden_quotes:
            continue
        for clip in (ctx.clips[mid], *ctx.other_clips.get(mid, ())):
            if not clip or clip in chosen:
                continue
            when = local(row['ms'])
            images = ['image:' + p['key'] for p in row['parts'] if p['type'] in ('image', 'market_face')]
            picture = any(k not in ctx.denied and (k not in ctx.decided or ctx.allowed(k)) for k in images)
            reply = any(ctx.clips.get(p['id']) == clip or clip in ctx.other_clips.get(p['id'], ())
                        for p in row['parts'] if p['type'] == 'reply')
            labels = [('年内首次发言', row is rows[0]), ('一张图片', picture), ('接上一句话', reply),
                      ('表情传意', any(p['type'] == 'face' for p in row['parts'])),
                      ('发言最多的一天', len(days[when.date()]) == peak),
                      ('截至统计日的最后一次发言', row is rows[-1]),
                      (('凌晨', '上午', '午后', '夜晚')[when.hour // 6] + '的片刻', True)]
            label = min((name for name, hit in labels if hit), key=themes.__getitem__)
            chosen[clip] = dict(key=when.strftime('%m'), label=label, value=_stamp(row), clip=clip)
            themes[label] += 1
    if chosen:
        return dict(key='moments', title='回到聊天现场', items=list(chosen.values()))
    day = next(day for day in days if len(days[day]) == peak)
    return dict(key='moments', title='发言最多的一天', items=[
        _number(f'{day.month} 月 {day.day} 日', peak, '条', note='这一天的第一条发言在 ' + _stamp(days[day][0]))])


def _bookends(ctx, rows, match, *, personal):
    items, offers = [], {}
    for index, row in enumerate([rows[0]] if len(rows) == 1 else [rows[0], rows[-1]]):
        label = '本期唯一一条发言' if len(rows) == 1 else ('年内首次发言', '截至统计日的最后一次发言')[index]
        items.append(dict(label=label, value=_stamp(row)))
        if not personal:
            continue
        if clip := ctx.clips.get(row['id']):
            items[-1]['clip'] = clip
        # 只提报界点及一条可替代的纯文字；不拼接多段。
        for candidate in (reversed(rows) if index else rows):
            parts = candidate['parts']
            if len(parts) != 1 or parts[0]['type'] != 'text':
                continue
            text = parts[0]['text']
            if not (1 <= len(text) <= 120 and _text_kind(text) == 'language_messages'):
                continue
            if match(text, candidate['ms']) or _NOISE.search(text) or '@' in text:
                continue
            try:
                display(text, ctx.identities)
            except ValueError:
                continue
            mid = candidate['id']
            if mid not in offers:
                offers[mid] = ctx.offer_bookend(candidate, rows[0]['id'], rows[-1]['id'])
            if offers[mid]:
                if not any(item.get('note') == text for item in items):
                    if candidate is row:
                        items[-1]['note'] = text
                    elif candidate is not rows[0] and candidate is not rows[-1]:
                        items.append(dict(label='另选代表发言（非首末条）', value=_stamp(candidate), note=text))
                break
            if candidate is not row:
                break
    return dict(key='bookends', items=items)


def build(ctx: BookContext):
    members, by_user, seen = [], defaultdict(list), {}
    sent, received = Counter(), Counter()
    for row in ctx.rows:
        if row['bot']:
            continue
        uid = row['sender']
        members.append(row)
        by_user[uid].append(row)
        for parent in {p['id'] for p in row['parts'] if p['type'] == 'reply'}:
            if parent in seen and seen[parent] != uid:
                sent[uid] += 1
                received[seen[parent]] += 1
        seen[row['id']] = uid
    del seen
    match = command_matcher(ctx)
    stickers = ctx.facts.get('sticker_counts', {})
    users = Counter(key for uid in by_user for key in stickers.get(uid, {}))
    shared = sum(n > 1 for n in users.values())
    replies = sum(sent.values())
    for uid, rows in [*by_user.items(), ('', members)]:
        pages = ctx.people.setdefault(uid, {})
        who = '你' if uid else '大家'
        pages['B01'] = dict(key='B01', title='好久不见', lead='还记得今年在群里发的第一条消息吗？' if uid else '群体视角 · 没有你的发言记录，下面看的是大家的群聊。',
                            note='不答题也能直接往下读。')
        pages['B13'] = dict(key='B13', title='你的年度印象' if uid else '群里的这一年',
                            lead='群体视角 · 本期没有群友发言记录。', blocks=[])
        pages['B14'] = dict(key='B14', title='个人年度总结图', lead='', blocks=[])
        if not rows:
            for key, title in [('B02', '这一年的你'), ('B03', '你的年度足迹'), ('B04', '你的生物钟'),
                               ('B05', '你最热闹的一天'), ('B09', '你和大家'), ('B10', '你的年度精彩瞬间'), ('B12', '年初与年末的你')]:
                pages[key] = dict(key=key, title=title, lead='群体视角 · 本期没有群友发言记录。')
            continue
        days = defaultdict(list)
        elements = Counter()
        chars = 0
        for row in rows:
            days[local(row['ms']).date()].append(row)
            for part in row['parts']:
                elements[part['type']] += 1
                if part['type'] == 'text':
                    chars += len(part['text'])
                elif part['type'] == 'image' and part.get('subtype') == 'sticker':
                    elements['stickers'] += 1
        count = len(rows)
        stamp_count = sum(stickers.get(uid, {}).values()) if uid else sum(sum(stickers.get(u, {}).values()) for u in by_user)
        if 'sticker_counts' not in ctx.facts:
            stamp_count = elements['stickers'] + elements['market_face']
        summary = [dict(key=k, label=name, value=str(n)) for k, name, n in (
            ('messages', '发言条数', count), ('days', '活跃天数', len(days)), ('characters', '文字字数', chars),
            ('stickers', '表情包次数', stamp_count))]
        pages['B13']['lead'] = (f'这一年，你有 {len(days)} 天在群里说过话。' if uid else
                               f'群体视角 · 这一年，大家聊了 {len(days)} 天。')
        impression = [dict(key='year', items=[
            _number('发言', count, '条'), _number('文字', chars, '字'), _number('表情包', stamp_count, '次')])]
        pages['B13']['blocks'] = impression
        if uid:
            if wins := ctx.facts.get('wins', {}).get(uid):
                impression.append(dict(key='wins', title='获得的年度奖项', items=[dict(label=w) for w in wins]))
            pages['B14']['blocks'] = [dict(key='summary', items=summary)]
        totals = [_number('活跃', len(days), '天'), _number('文字', chars, '字'), _number('图片', elements['image'], '张'),
                  _number('其中贴图', elements['stickers'], '张'), _number('商城表情', elements['market_face'], '次'),
                  _number('QQ 表情', elements['face'], '次'), _number('表情包', stamp_count, '次')]
        if uid:
            totals.append(dict(label='占群友发言量', value=_share(count, len(members))))
        readings = [_number('估算阅读时长', count * 3, '秒'), _number('估算书页', (chars + 499) // 500, '页')]
        enough = len(days) >= 3 and count >= 10
        if not enough:
            totals.append(dict(label='出现日期', value='、'.join(f'{d.month} 月 {d.day} 日' for d in days)))
        pages['B02'] = dict(key='B02', title='这一年的你', lead=f'{who}发了 {count:,} 条消息。',
                            blocks=[dict(key='totals', items=totals), dict(key='reading', title='如果印成书', items=readings,
                                    note='每条消息按 3 秒、每页按 500 字估算。图片包含贴图。表情包按博物馆的规则另算，不能和图片相加。')])
        start = local(ctx.stats.get('start_ms', ctx.rows[0]['ms'])).date()
        end = local(ctx.stats.get('cutoff_ms', ctx.rows[-1]['ms'])).date()
        pages['B03'] = _footprints(days, start, end, enough, who)
        pages['B04'] = _clock(days, enough, who)
        pages['B05'] = _busy(ctx, days, count, who)
        common = sum(users[k] > 1 for k in stickers.get(uid, {})) if uid else shared
        exchange = [_number('回复群友', sent[uid], '次'), _number('收到群友回复', received[uid], '次')] if uid else [
            _number('群友间的直接回复', replies, '次')]
        for key, label, unit in [('repeats', '文字集体复读', '轮'), ('sticker_repeats', '图片集体复读', '轮'), ('adoptions', '首用后被采用', '种')]:
            counts = ctx.facts.get(key, {})
            value = counts.get(uid, 0) if uid else sum(counts.get(u, 0) for u in by_user)
            if value:
                exchange.append(_number(label, value, '人次' if not uid and unit == '轮' else unit))
        if common:
            exchange.append(_number('共同用过的表情包', common, '种'))
        exchange_blocks = [dict(key='exchange', items=exchange)]
        if uid and len(exchange) == 2 and not sent[uid] and not received[uid] and (replies or shared):
            exchange_blocks.append(dict(key='group', title='群体视角 · 全群的回复和表情包', items=[
                _number('群友间的直接回复', replies, '次'), _number('共同用过的表情包', shared, '种')]))
        pages['B09'] = dict(key='B09', title='你和大家', lead='', blocks=exchange_blocks,
                            note='只算引用其他群友消息的回复，不算自己回复自己。')
        pages['B10'] = dict(key='B10', title='你的年度精彩瞬间', lead='', blocks=[_moments(ctx, rows if uid else (), days)])
        pages['B12'] = dict(key='B12', title='年初与年末的你', lead='',
                            blocks=[_bookends(ctx, rows, match, personal=bool(uid))])
        if not uid:
            for key, title in [('B02', '这一年的大家'), ('B03', '群聊日历'), ('B04', '群聊生物钟'),
                               ('B05', '群里最热闹的一天'), ('B09', '群友之间'), ('B10', '群聊精彩瞬间'),
                               ('B12', '年初与年末的群聊')]:
                pages[key]['title'] = title
                lead = pages[key]['lead']
                pages[key]['lead'] = '群体视角 · ' + lead if lead else '群体视角'
