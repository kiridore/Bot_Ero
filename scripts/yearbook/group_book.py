"""群体数据篇。只按清洗集全序核算，获准片段仅用于提供入口。"""
from collections import Counter, defaultdict
from fractions import Fraction

from scripts.prepare_yearbook import local
from scripts.yearbook.bot_book import command_matcher
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.facts import _Coverage, _DAY, _HOUR, _Scope, _day, _text_kind
from scripts.yearbook.language_book import effective_text


_ELEMENTS = dict(text='文字', image='图片', face='QQ 表情', market_face='商城表情', at='提及', reply='回复')
_RECORDS = {
    'busiest': ('最热闹的一天', '条', '按自然日算，这天的消息最多。'),
    'quietest': ('最安静的一天', '条', '按自然日看哪天消息最少，没消息的日子也算。'),
    'hour': ('最热闹的 60 分钟', '条', '从每条消息开始数，刚好满 60 分钟时发的就不算了。'),
    'ten': ('最热闹的 10 分钟', '条', '从每条消息开始数，刚好满 10 分钟时发的就不算了。'),
    'minute': ('最热闹的 60 秒', '条', '从每条消息开始数，刚好满 60 秒时发的就不算了。'),
    'continuous_ms': ('连续聊得最久的一次', '毫秒', '至少两条消息，相邻两条间隔不超过 5 分钟。从第一条算到最后一条。'),
    'silence_ms': ('群里安静最久的一次', '毫秒', '只比较相邻两条消息之间的间隔。'),
    'most_speakers': ('发言人数最多的一天', '人', '当天发过消息才算，发多少条都只算一人。'),
    'images': ('发图最多的一天', '张', '一条消息里有几张图就算几张，单独发的商城表情不算。'),
    'replies': ('收到直接回复最多的消息', '条', '同一条回复里多次引用同一条消息，只算一次。'),
    'longest_text': ('字数最多的一条消息', '字', '只算板油发的有效文字，不计小埃的消息、指令和疑似指令。'),
    'reply_ms': ('隔得最久的一条回复', '毫秒', '从原消息算到直接引用它的回复，中间可以有其他消息。'),
}
_WINDOWS = {'hour': 3600000, 'ten': 600000, 'minute': 60000}


def _density(minutes):
    """正数是一分钟的消息量；负数跳过空格，日尾省略。"""
    result, pos = [], 0
    for minute, count in minutes.items():
        if minute > pos:
            result.append(pos - minute)
        result.append(count)
        pos = minute + 1
    return result


class _Record:
    def __init__(self, key):
        self.key = key
        self.best = self.next = None
        self.samples = 0
        self.ties = []

    def add(self, value, first, last=None, note='', day='', clip=''):
        self.samples += 1
        higher = self.key != 'quietest'
        if self.best is None or (value > self.best if higher else value < self.best):
            self.next, self.best = self.best, value
            self.ties.clear()
        elif value != self.best:
            if self.next is None or (value > self.next if higher else value < self.next):
                self.next = value
            return
        self.ties.append((first, last, note, day, clip))

    def block(self, ctx, scope):
        title, unit, rule = _RECORDS[self.key]
        if self.key in _WINDOWS:
            rule += '最晚算到统计截止时。'
        items, anchors = [], []
        for first, last, note, day, clip in self.ties:
            ids = [r['id'] for r in (first, last) if r]
            anchors.append(ids or [day])
            label = day or local(first['ms']).strftime('%m-%d %H:%M:%S')
            if last and self.key not in _WINDOWS:
                label += ' → ' + local(last['ms']).strftime('%m-%d %H:%M:%S')
            clip = clip or next((ctx.clips[i] for i in ids if i in ctx.clips), '')
            items.append(dict(label=label, note=note, clip=clip))
        ctx.facts['group_records'][scope][self.key] = dict(value=self.best, unit=unit,
            samples=self.samples, valid=self.best is not None, ties=len(anchors), anchors=anchors,
            comparison=self.next, window_ms=_WINDOWS.get(self.key))
        if items:
            items[0].update(value=unit, values=[self.best, self.next, self.samples])
        return dict(key=scope + '-' + self.key, title=title, note=rule, items=items)


def _time_records(rows, records, clips):
    """按发言时间滑动窗口；每个右指针只前进。"""
    size = len(rows)
    for key, width in _WINDOWS.items():
        right, latest = 0, -1
        for left, row in enumerate(rows):
            until = row['ms'] + width
            while right < size and rows[right]['ms'] < until:
                if rows[right]['id'] in clips:
                    latest = right
                right += 1
            records[key].add(right - left, row, rows[right-1],
                             clip=clips[rows[latest]['id']] if latest >= left else '')
    start = openings = 0
    for i in range(1, size + 1):
        if i < size:
            diff = rows[i]['ms'] - rows[i-1]['ms']
            records['silence_ms'].add(diff, rows[i-1], rows[i])
            if diff <= 300000:
                continue
            if diff >= 1800000:
                others = set()
                for j in range(i + 1, size):
                    if rows[j]['ms'] - rows[i]['ms'] > 300000:
                        break
                    if rows[j]['sender'] != rows[i]['sender']:
                        others.add(rows[j]['sender'])
                    if len(others) == 3:
                        openings += 1
                        break
        if i - start >= 2:
            records['continuous_ms'].add(rows[i-1]['ms'] - rows[start]['ms'], rows[start], rows[i-1],
                                         f'共 {i-start:,} 条', clip=next((clips[rows[j]['id']]
                                             for j in range(start, i) if rows[j]['id'] in clips), ''))
        start = i
    return openings


def _overview(stats, chars, composition):
    messages = stats['messages']
    pages = (chars + 499) // 500
    return [
        dict(key='volume', title='群里一共发了多少条消息？', note='指令也算在内。', items=[
            dict(label='条消息', values=[messages, stats['speakers'], stats['active_days']])]),
        dict(key='reading', title='从头读到尾要多久？', note='按每条读 3 秒估算，中途不休息。', items=[
            dict(label='秒', values=[messages * 3])]),
        dict(key='books', title='要是印成书呢？', note='按每页 500 字、每册 300 页估算。零头也算一页或一册。', items=[
            dict(label='册', values=[(pages + 299) // 300, pages, chars])]),
        dict(key='mix', title='群里都发了些什么？', note='每条消息只归一类。分开数里面的文字、图片等元素时，有几段就算几次。',
             items=[dict(label=k, value=str(composition[k]), key='messages') for k in ('仅文字', '仅图片', '多种元素', '其他单种')]
                   + [dict(label=v, value=str(stats['elements'].get(k, 0)), key='elements') for k, v in _ELEMENTS.items()]),
    ]


def _months(days, stats):
    counts = Counter(d['label'][:7] for d in days)
    result, metrics = [], []
    previous = None
    for month, day_count in counts.items():
        info = stats['months'].get(month, {})
        total, people = info.get('messages', 0), info.get('speakers', 0)
        row = [total, Fraction(total, day_count), people, Fraction(total, people) if people else None,
               Fraction(100 * (total - previous), previous) if previous else None]
        result.append(dict(label=month, tags=[], values=[
            float(v) if isinstance(v, Fraction) else v for v in row] + [day_count]))
        metrics.append(row)
        previous = total
    for i, col in enumerate(zip(*metrics)):
        best = max((v for v in col if v is not None), default=None)
        for item, value in zip(result, col):
            if value is not None and value == best:
                item['tags'].append('peak' + str(i))
    return result


def _people(names, totals, active):
    order = sorted((uid for uid in totals if uid in names), key=lambda uid: -sum(totals[uid]))
    return [dict(key=names[uid][0], label=names[uid][1], value=str(len(active[uid])), values=totals[uid])
            for uid in order]


def _scope(ctx, scope, start, cutoff, match, names):
    everyone = scope == 'everyone'
    coverage = _Coverage(start, cutoff)
    fallback = _Scope() if ctx.stats.get(scope) is None else None
    records = {key: _Record(key) for key in _RECORDS}
    by_id, replies, composition = {}, Counter(), Counter()
    totals = defaultdict(lambda: [0] * 12)
    active, minutes = defaultdict(set), defaultdict(Counter)
    day_clips = defaultdict(dict)
    image_clips, image_first, first_minute = {}, {}, {}
    clock = [[0] * 24 for _ in range(7)]
    first_hours = [0] * 24
    previous = None
    chars = 0

    for row in ctx.rows:
        ms = row['ms']
        if not start <= ms <= cutoff or previous is not None and ms < previous:
            raise ValueError('年度群体统计时间越界或倒序')
        previous = ms
        if row['bot'] and not everyone:
            continue
        sender, key = row['sender'], row['id']
        n = _day(ms)
        day = coverage.days[n]['day']
        minute = (ms + 8 * _HOUR) % _DAY // 60000
        first_minute.setdefault(n, minute)
        # 合计密度只传小埃的增量，避免重复传全年群友分钟表。
        if row['bot'] == everyone:
            minutes[n][minute] += 1
        clock[(n + 3) % 7][minute // 60] += 1
        totals[sender][int(day[5:7]) - 1] += 1
        active[sender].add(n)
        coverage.observe_member(ms)
        if key in ctx.clips:
            day_clips[n].setdefault(ctx.clips[key], minute)
        parts = [p['type'] for p in row['parts']]
        types = set(parts)
        kind = '多种元素' if len(types) > 1 else {'text': '仅文字', 'image': '仅图片'}.get(parts[0], '其他单种')
        composition[kind] += 1
        text = ''.join(p['text'] for p in row['parts'] if p['type'] == 'text')
        chars += len(text)
        if not row['bot'] and (length := effective_text(row, match).length):
            records['longest_text'].add(length, row)
        if fallback:
            status = _text_kind(text) if not row['bot'] else ''
            fallback.add(row, day, 0, parts, status, len(text))
        if 'image' in types:
            image_first.setdefault(n, row)
            if key in ctx.clips:
                image_clips.setdefault(n, ctx.clips[key])
        if 'reply' in types:
            for parent in dict.fromkeys(p['id'] for p in row['parts'] if p['type'] == 'reply'):
                if parent in by_id:
                    replies[parent] += 1
                    original = by_id[parent]
                    same = original['ms'] // 1000 == ms // 1000
                    records['reply_ms'].add(0 if same else ms - original['ms'], original, row, '同秒' if same else '')
        by_id[key] = row
    openings = _time_records(ctx.rows if everyone else list(by_id.values()), records, ctx.clips)
    for parent in sorted(replies, key=lambda key: by_id[key]['ms']):
        records['replies'].add(replies[parent], by_id[parent])
    stats = fallback.result(coverage) if fallback else ctx.stats[scope]
    messages = stats['messages']
    if messages != len(by_id):
        raise ValueError('年度群体统计与 P0 消息量不符')
    days, density, intervals, clips = [], [], [], []
    for n, item in coverage.days.items():
        day = item['day']
        info = stats['days'].get(day, {})
        count, people = info.get('messages', 0), info.get('speakers', 0)
        images = info.get('elements', {}).get('image', 0)
        days.append(dict(label=day, values=[count, people, images]))
        if minutes[n]:
            density.append(dict(label=day, values=_density(minutes[n])))
        if item['partial']:
            midnight = n * _DAY - 8 * _HOUR
            intervals.append(dict(label=day, values=[max(0, start - midnight), min(_DAY-1, cutoff - midnight)]))
        for clip, minute in day_clips[n].items():
            clips.append(dict(label=day, values=[minute], clip=clip))
        for field, value in [('busiest', count), ('quietest', count), ('most_speakers', people), ('images', images)]:
            if not messages or (field != 'quietest' and not value):
                continue
            anchor = by_id.get(info.get('first_id')) if field != 'images' else image_first[n]
            clip = image_clips.get(n, '') if field == 'images' else next(iter(day_clips[n]), '')
            records[field].add(value, anchor, day=day, clip=clip)
        if count:
            first_hours[first_minute[n] // 60] += 1
    quiet = coverage.quiet() if messages else dict(valid_nights=0)
    overview = _overview(stats, chars, composition)
    pulse = [dict(key='summary', items=[dict(label='合计', values=[messages, len(days), stats['speakers']])]),
             dict(key='months', items=_months(days, stats)), dict(key='days', items=days),
             dict(key='people', items=_people(names, totals, active)),
             dict(key='bot-density' if everyone else 'density', items=density),
             dict(key='intervals', items=intervals), dict(key='clips', items=clips)]
    rhythm = [dict(key='hours', items=[dict(label='消息', values=list(map(sum, zip(*clock))))]),
              dict(key='week', items=[dict(label='星期' + w, values=v) for w, v in zip('一二三四五六日', clock)]),
              dict(key='quiet', items=[dict(label='夜间安静区间', values=[quiet['valid_nights'], quiet.get('median_ms'), quiet.get('mean_ms')])]),
              dict(key='open', items=[dict(label='每日首发', values=first_hours), dict(label='开场', values=[openings])])]
    for chapter, blocks in zip(('A01', 'A02', 'A03'), (overview, pulse, rhythm)):
        for block in blocks:
            block['key'] = scope + '-' + block['key']
            ctx.chapters[chapter]['blocks'].append(block)
    ctx.chapters['A04']['blocks'].extend(record.block(ctx, scope) for record in records.values())


def build(ctx: BookContext):
    match = command_matcher(ctx)
    # 只用安全昵称，编号按首次出现固定，切换小埃不会错认同名发言者。
    speakers = dict.fromkeys(r['sender'] for r in ctx.rows if ctx.names.get(r['sender']))
    repeats = Counter(ctx.names[uid] for uid in speakers)
    names = {}
    for i, uid in enumerate(speakers, 1):
        name = ctx.names[uid]
        names[uid] = f'p{i}', name + (f' · {i:02d}' if repeats[name] > 1 else '')
    if not ctx.rows and 'start_ms' not in ctx.stats:
        raise ValueError('缺少群聊统计时间范围')
    start = ctx.stats['start_ms'] if 'start_ms' in ctx.stats else ctx.rows[0]['ms']
    cutoff = ctx.stats.get('cutoff_ms', ctx.rows[-1]['ms'] if ctx.rows else start)
    note = f'北京时间 {local(start):%Y-%m-%d %H:%M:%S} 至 {local(cutoff):%Y-%m-%d %H:%M:%S}'
    for key, title in [('A01', '我们一起度过的这一年'), ('A02', '群聊生命体征'),
                       ('A03', '群聊生物钟'), ('A04', '那些特别的日子')]:
        ctx.chapters[key] = dict(key=key, title=title, note=note, blocks=[])
    ctx.facts['group_records'] = {'members': {}, 'everyone': {}}
    for scope in ('members', 'everyone'):
        _scope(ctx, scope, start, cutoff, match, names)
