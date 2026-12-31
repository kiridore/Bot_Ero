"""群友篇：按本期消息顺序统计；直接引用只认有据可查的原消息。"""
import re
from bisect import bisect_right
from collections import Counter, defaultdict, deque
from fractions import Fraction

from scripts.prepare_yearbook import local
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.facts import _DAY, _HOUR, _day
from scripts.yearbook.language_book import effective_text


_MINUTE = 60_000
_WINDOWS = (1, 10, 30, 60)
_SPECIAL = ('00:00', '11:11', '12:34', '20:26', '23:59')
_LAUGH = re.compile(r'哈哈|呵呵|嘻嘻|笑死|233')
_DEPART = re.compile(r'(晚安|睡了|我睡了|下了|先走了)[。！？!?，,、…～~.；;：:]*')
_HAN = re.compile(r'[\u3400-\u9fff\U00020000-\U000323af]')
_AWARDS = {
    1: ('话痨', '这一年留下的群聊消息最多。', '条'),
    2: ('常驻居民', '有发言的自然日最多。', '天'),
    3: ('全勤选手', '连续有发言的日子最长。', '天'),
    4: ('早班车', '在记录完整的日子里，最常发出当天第一条消息。', '次'),
    5: ('守夜人', '从 22:00 到次日 06:00 之前，最常留下完整夜间的最后一条消息。', '次'),
    6: ('破冰者', '群聊安静至少半小时后开场，五分钟内另有至少三人发言，次数最多。', '次'),
    7: ('深夜居民', '在凌晨 00:00 至 05:59 发过消息的夜晚最多。', '晚'),
    8: ('文字工作者', '有效文字的总字数最多。', '字'),
    9: ('长篇作家', '写下至少 100 字的发言最多。', '条'),
    10: ('惜字如金', '至少留下 100 条有效文字消息，平均每条最短。', '字 / 条'),
    11: ('草原之王', '使用「草」和确认归入同一词族的写法最多。', '次'),
    12: ('问号供应商', '全角、半角问号合计最多。', '个'),
    13: ('快乐源泉', '含有哈哈、呵呵、嘻嘻、笑死或 233 的消息最多。', '条'),
    14: ('复读机', '参与的集体文字复读轮数最多。', '轮'),
    15: ('表情包收藏家', '使用过的表情包种类最多。', '种'),
    16: ('表情包批发商', '发出的表情包最多。', '次'),
    17: ('表情包供应商', '年内最先使用、后来也被其他群友采用的表情包种类最多。', '种'),
    18: ('专一收藏家', '发送表情包至少 20 次，其中同一张图的占比最高。', '%'),
    19: ('图片复读机', '参与的集体图片复读轮数最多。', '轮'),
    20: ('捧场王', '直接回复过的不同群友最多。', '人'),
    21: ('接话大师', '直接回复其他群友的次数最多。', '次'),
    22: ('人气之星', '直接回复过自己的不同群友最多。', '人'),
    23: ('考古学家', '直接回复其他群友时，两条消息相隔最久。', '间隔'),
    24: ('气氛启动器', '发言后五分钟内另有至少三人发言，次数最多。每人只计不重叠的窗口。', '次'),
    26: ('晚安撤回大师', '说完「晚安」后半小时内又发消息，次数最多。', '次'),
    28: ('闪电回复', '直接回复其他群友时，两条消息相隔最短。', '间隔'),
    29: ('小埃召唤师', '发给小埃的可识别指令最多，按发送次数计。', '次'),
    30: ('小埃探索者', '向小埃请求过的不同功能最多。', '种'),
}


def _duration(ms):
    if not ms:
        return '同秒'
    seconds = ms // 1000
    if not seconds:
        return '不足 1 秒'
    return ''.join(f'{n} {unit}' for n, unit in ((seconds // 86400, '天'), (seconds // 3600 % 24, '小时'),
                                                 (seconds // 60 % 60, '分'), (seconds % 60, '秒')) if n)


class _Book:
    def __init__(self, ctx):
        self.ctx = ctx
        self.scores: dict[int, dict[str, int | Fraction]] = defaultdict(dict)
        self.examples = defaultdict(dict)
        self.counts = Counter()
        self.anchors = {}
        self.days = defaultdict(dict)
        self.late = defaultdict(set)
        self.texts = Counter()
        self.questions = set()
        self.first = {}
        self.grass = {term for term, group in ctx.word_groups.items() if group == ctx.word_groups.get('草', '草')}
        self.grass.add('草')
        self.replay = []
        self.used_until = {}
        self.second = self.coincidence = None
        self.busy = set()
        self.minutes = set()

    def add(self, award: int, row: dict, n: int | Fraction = 1, *others: str):
        if n:
            uid = row['sender']
            self.scores[award][uid] = self.scores[award].get(uid, 0) + n
            self.examples[award].setdefault(uid, [row['id'], *others])

    def record(self, award, row, value, other):
        uid = row['sender']
        old = self.scores[award].get(uid)
        if old is None or (value < old if award == 28 else value > old):
            self.scores[award][uid] = value
            self.examples[award][uid] = [other['id'], row['id']]

    def hit(self, key, *rows):
        self.counts[key] += 1
        if key not in self.anchors:
            self.anchors[key] = [r['id'] for r in rows]

    def best(self, key, value, *rows, minimum=False):
        old = self.counts.get(key)
        if old is None or (value < old if minimum else value > old):
            self.counts[key] = value
            self.anchors[key] = [r['id'] for r in rows]
            return True
        return False

    def departures(self, positions, expressions, end):
        for uid, start, goodnight in expressions:
            sent = positions[uid]
            row = sent[start]
            following = sent[start + 1] if start + 1 < len(sent) else None
            self.hit('departures', row)
            if following:
                self.hit('returned', row, following)
                self.best('next', following['ms'] - row['ms'], row, following, minimum=True)
            if not goodnight:
                continue
            self.hit('goodnights', row)
            for minutes in _WINDOWS:
                until = row['ms'] + minutes * _MINUTE
                key = f'night{minutes}'
                count = 0
                if following and following['ms'] <= until:
                    count = bisect_right(sent, until, lo=start + 1, key=lambda r: r['ms']) - start - 1
                    self.hit(key, row, following)
                    self.counts[key + '_messages'] += count
                    if minutes == 30:
                        self.add(26, row, 1, following['id'])
                if count or end >= until:
                    self.counts[key + '_known'] += 1
                if end < until:
                    self.counts[key + '_partial'] += 1

    def segment(self, rows, start, end, match):
        c = self.counts
        future, right = Counter(), 0
        positions, expressions = defaultdict(list), []
        openers, closers, ten, minute = {}, {}, {}, Counter()
        recent, recent_keys = deque(), defaultdict(dict)
        same, relay, pictures, chain = 0, 0, 0, 0
        senders, second, previous_han = set(), {}, ''
        for i, row in enumerate(rows):
            ms, uid, mid = row['ms'], row['sender'], row['id']
            day = _day(ms)
            midnight = day * _DAY - 8 * _HOUR
            time = ms - midnight
            self.first.setdefault(uid, row)
            self.days[uid].setdefault(day, row)
            self.add(1, row)
            if time < 6 * _HOUR:
                self.late[uid].add(day)
                self.examples[7].setdefault(uid, [mid])
            if start <= midnight and midnight + _DAY - 1 <= end:
                openers.setdefault(day, row)
            night = midnight + (22 if time >= 22 * _HOUR else -2) * _HOUR
            if start <= night and ms < night + 8 * _HOUR <= end + 1:
                closers[night] = row
            if mid in self.ctx.clips:
                self.replay.append(row)

            # 双指针维护含起点的五分钟窗口；去掉起点本人后才判定其他参与人数。
            while right < len(rows) and rows[right]['ms'] <= ms + 5 * _MINUTE:
                future[rows[right]['sender']] += 1
                right += 1
            discussion = len(future) >= 4
            if discussion and ms > self.used_until.get(uid, -1):
                self.add(24, row, 1, rows[right - 1]['id'])
                self.used_until[uid] = ms + 5 * _MINUTE
            future[uid] -= 1
            if not future[uid]:
                del future[uid]
            prev = rows[i - 1] if i else None
            if prev and ms - prev['ms'] >= 30 * _MINUTE:
                self.hit('quiet', prev, row)
                if discussion:
                    self.hit('wake', prev, row, rows[right - 1])
                    self.add(6, row, 1, prev['id'], rows[right - 1]['id'])
            if prev and prev['sender'] == uid:
                relay = i
                self.best('monologue', i - same + 1, rows[same], row)
                self.best('span', ms - rows[same]['ms'], rows[same], row)
            elif prev:
                same = i
                self.best('relay', i - relay + 1, rows[relay], row)

            parts = row['parts']
            original, text, length, command = effective_text(row, match)
            pure = len(parts) == 1
            if command:
                self.examples[29].setdefault(uid, [mid])
                self.examples[30].setdefault(uid, [mid])
            if text:
                if uid not in self.examples[11] and any(term in text for term in self.grass):
                    self.examples[11][uid] = [mid]
                self.examples[10].setdefault(uid, [mid])
                self.texts[uid] += 1
                self.add(8, row, length)
                self.add(9, row, int(length >= 100))
                self.add(13, row, int(bool(_LAUGH.search(text))))
                q = text.count('?') + text.count('？')
                if q:
                    self.add(12, row, q)
                    self.questions.add(mid)
                    self.anchors.setdefault('question', [mid])
                if found := _DEPART.fullmatch(original):
                    expressions.append((uid, len(positions[uid]), found[1] == '晚安'))
            positions[uid].append(row)
            only_text = text if pure and text == original else ''
            if previous_han and only_text.startswith(previous_han):
                self.best('chain', i - chain + 1, rows[chain], row)
            else:
                chain = i
            previous_han = only_text[-1] if only_text and _HAN.fullmatch(only_text[-1]) else ''
            for part in parts:
                if part['type'] in ('image', 'market_face'):
                    family = self.ctx.image_groups.get(part['key'], part['key'])
                    if family in self.ctx.facts.get('sticker_counts', {}).get(uid, {}):
                        for number in (15, 16, 18):
                            self.examples[number].setdefault(uid, [mid])
            only_images = parts and all(p['type'] in ('image', 'market_face') for p in parts)
            if only_images:
                self.hit('images', row)
                senders.add(uid)
                self.best('picture_run', i - pictures + 1, rows[pictures], row)
                if len(senders) >= 2 and self.best('picture_talk', i - pictures + 1, rows[pictures], row):
                    c['picture_people'] = len(senders)
            else:
                senders.clear()
                pictures = i + 1

            # 同键的当前消息只算一次，前 120 秒可有多位发送者或其他内容插入。
            while recent and ms - recent[0][0]['ms'] >= 120_000:
                expired, key = recent.popleft()
                pool = recent_keys[key]
                if pool[expired['sender']] is expired:
                    del pool[expired['sender']]
                if not pool:
                    del recent_keys[key]
            if only_text or (only_images and pure):
                if only_text:
                    key = ('words', only_text)
                else:
                    image = parts[0]['key']
                    key = ('pictures', self.ctx.image_groups.get(image, image))
                pool = recent_keys[key]
                c[key[0] + '_sample'] += 1
                if len(pool) > int(uid in pool):
                    self.hit(key[0], next(r for u, r in pool.items() if u != uid), row)
                pool[uid] = row
                if len(pool) >= 3:
                    examples = self.examples[14 if only_text else 19]
                    if len(pool) == 3:
                        for speaker, evidence in pool.items():
                            examples.setdefault(speaker, [evidence['id']])
                    examples.setdefault(uid, [mid])
                recent.append((row, key))
            if self.second != ms // 1000:
                second.clear()
                self.second = ms // 1000
                c['seconds'] += 1
            if uid not in second and len(second) == 1 and self.coincidence != self.second:
                self.hit('same_second', next(iter(second.values())), row)
                self.coincidence = self.second
            second[uid] = row
            if time % _HOUR < 1000:
                self.hit('hour', row)
            clock = f'{time // _HOUR:02}:{time // _MINUTE % 60:02}'
            if clock in _SPECIAL:
                self.hit('special', row)
                c[clock] += 1
            bucket = ms // _MINUTE
            self.minutes.add(bucket)
            minute[bucket] += 1
            if minute[bucket] == 21 and bucket not in self.busy:
                self.busy.add(bucket)
                self.hit('unread', rows[i - 20], row)
            tick = bucket // 10
            if tick not in ten:
                ten[tick] = [0, row]
            ten[tick][0] += 1

        self.departures(positions, expressions, end)
        for row in openers.values():
            self.add(4, row)
        for row in closers.values():
            self.add(5, row)
        width = 10 * _MINUTE
        first_tick, after = (start + width - 1) // width, (end + 1) // width
        c['adjacent'] += max(0, after - first_tick - 1)
        for tick, (size, row) in ten.items():
            if first_tick < tick < after and size >= 20:
                before, anchor = ten.get(tick - 1, (0, row))
                if not before:
                    self.hit('from_zero', row)
                elif size >= 3 * before:
                    self.hit('surge', anchor, row)

    def replies(self):
        seen, depths, ancestors, self_depths, self_links = {}, {}, {}, {}, {}
        targets, sources, quick = defaultdict(set), defaultdict(set), defaultdict(set)
        answered = set()
        for row in self.ctx.rows:
            if row['bot']:
                continue
            mid, uid, ms = row['id'], row['sender'], row['ms']
            # 仅向先前的保留消息连边，同一子消息重复附带的引用只计一次。
            for parent in dict.fromkeys(p['id'] for p in row['parts'] if p['type'] == 'reply'):
                if parent not in seen:
                    continue
                original = seen[parent]
                other = original['sender']
                delta = ms - original['ms']
                if delta < 0:
                    continue
                self.counts['edges'] += 1
                depth = depths.get(parent, 0) + 1
                if depth > depths.get(mid, 0):
                    depths[mid] = depth
                    ancestors[mid] = parent
                    self.best('depth', depth, original, row)
                if uid == other:
                    self.hit('self', original, row)
                    length = self_depths.get(parent, 0) + 1
                    if length > self_depths.get(mid, 0):
                        self_depths[mid] = length
                        self_links[mid] = parent
                    self.best('self_chain', length, original, row)
                    continue
                targets[uid].add(other)
                sources[other].add(uid)
                self.examples[20].setdefault(uid, [parent, mid])
                self.examples[22].setdefault(other, [parent, mid])
                self.add(21, row, 1, parent)
                if parent in self.questions:
                    answered.add(parent)
                    self.anchors.setdefault('answered', [parent, mid])
                if delta < 120_000:
                    quick[parent].add(uid)
                    self.best('quick', len(quick[parent]), original, row)
                gap = 0 if ms // 1000 == original['ms'] // 1000 else delta
                self.record(23, row, gap, original)
                self.record(28, row, gap, original)
                self.best('fast', gap, original, row, minimum=True)
            seen[mid] = row
        for award, people in ((20, targets), (22, sources)):
            for uid, group in people.items():
                self.scores[award][uid] = len(group)
        self.counts['answered'] = len(answered)
        for key, links in (('depth', ancestors), ('self_chain', self_links)):
            if key not in self.anchors:
                continue
            end = self.anchors[key][1]
            path = [end]
            for _ in range(self.counts[key]):
                parent = links[path[-1]]
                path.append(parent)
            self.anchors[key] = path[::-1]
            self.counts[key + '_people'] = len({seen[k]['sender'] for k in path})

    def people(self):
        facts = self.ctx.facts
        for group in facts.get('museum', {}).values():
            if len(group['counts']) > 1:
                self.examples[17].setdefault(group['first'], [group['anchors'][0]])
        for uid, row in self.first.items():
            days = self.days[uid]
            self.add(2, row, len(days))
            start = previous = None
            for day, first in days.items():
                if previous is None or day != previous + 1:
                    start = day
                self.record(3, first, day - start + 1, days[start])
                previous = day
            self.add(7, row, len(self.late[uid]))
            if self.texts[uid] >= 100:
                self.add(10, row, Fraction(self.scores[8][uid], self.texts[uid]))
            for number, key in ((11, 'grass'), (14, 'repeats'), (17, 'adoptions'), (19, 'sticker_repeats')):
                self.add(number, row, facts.get(key, {}).get(uid, 0))
            stickers = facts.get('sticker_counts', {}).get(uid, {})
            total = sum(stickers.values())
            self.add(15, row, sum(n > 0 for n in stickers.values()))
            self.add(16, row, total)
            if total >= 20:
                self.add(18, row, Fraction(max(stickers.values()), total))
            commands = facts.get('bot_counts', {}).get(uid, {})
            self.add(29, row, sum(commands.values()))
            self.add(30, row, sum(n > 0 for n in commands.values()))

    def fun(self):
        ctx, c = self.ctx, self.counts
        facts = ctx.facts['fun'] = {}
        blocks = []
        total = sum(self.scores[1].values())

        def section(key, title):
            blocks.append(dict(key=key, title=title, items=[]))

        def item(key, label, unit, note, sample=total, *, value=None, anchors=None, clip='', **details):
            ids = anchors or self.anchors.get(key, [])
            basis = dict(section=blocks[-1]['key'], title=label, value=c[key], unit=unit or '毫秒',
                         sample=sample, anchors=ids, **details)
            facts[key] = basis
            if not sample or not ids:
                basis['reason'] = '没有可核实的样本' if not sample else '未观测到符合条件的记录'
                return
            result = value or f'{c[key]:,} {unit}'
            if ctx.offer('fun', 'A10:' + key, label, f'{result}。{note}', ids, evidence=basis):
                blocks[-1]['items'].append(dict(key=key, label=label, value=result, note=note, clip=clip))

        section('contrast', '语言与行为反差')
        for minutes in _WINDOWS:
            key = f'night{minutes}'
            known, partial = c[key + '_known'], c[key + '_partial']
            messages = c[key + '_messages']
            note = f'能核实后续的「晚安」有 {known:,} 次，原发言人在这段时间里又发了 {messages:,} 条消息。'
            if partial:
                note += f'有 {partial:,} 次没能观察到最后，只计实际看到的消息。'
            item(key, f'晚安后 {minutes} 分钟内又开口', '次', note, known,
                 anchors=self.anchors.get(key, self.anchors.get('goodnights')), messages=messages,
                 observed=c['goodnights'], partial=partial, unknown=c['goodnights'] - known)
        item('next', '离场后，最快多久又发了消息？', '',
             f'晚安、睡了、我睡了、下了、先走了之后，有 {c["returned"]:,} 次能看到同一人的下一条消息。',
             c['departures'], value=_duration(c['next']), observed=c['returned'])

        section('patterns', '特殊行为')
        item('monologue', '一口气发了多少条？', '条', '同一人连续发言，中间没有其他群友插话。')
        item('span', '一个人的最长发言段', '', '同一人连续发言的首末消息间隔，不代表一直在线。', value=_duration(c['span']))
        item('images', '只用图片说话', '条', f'共 {total:,} 条群友消息，纯图消息里可以有多张图。')
        item('picture_talk', '大家用图片聊了起来', '条',
             f'最长的一段有 {c["picture_people"]} 位群友参与，中途没有其他内容。', c['images'], people=c['picture_people'])
        item('depth', '一条回复接着一条回复', '层',
             f'沿着直接引用往回看，最长的一条链有 {c["depth_people"]} 位群友。', c['edges'], people=c['depth_people'])
        questions = len(self.questions)
        item('answered', '问号后面，跟着直接引用', '条',
             f'{questions:,} 条含问号的消息中，有 {c["answered"]:,} 条被其他群友直接回复。没引用也可能接了话。',
             questions, value=f'{c["answered"] / questions:.1%}' if questions else '',
             anchors=self.anchors.get('answered', self.anchors.get('question')))
        item('quick', '两分钟里有多少人接话？', '人', '一条消息发出后，不到 120 秒就直接回复它的其他群友，按人数计。')
        item('fast', '最快的一次接话', '', '只看群友之间的直接回复，同秒不推断反应速度。',
             c['edges'] - c['self'], value=_duration(c['fast']))
        item('self', '回头接自己的话', '次', '直接引用自己先前发出的消息。', c['edges'])
        item('self_chain', '自己给自己接力', '层', '只沿着同一人的直接引用往回数。', c['self'])
        item('wake', '安静半小时，群里又热闹了', '次', '半小时或更久的安静后，开场五分钟内另有至少三人发言。', c['quiet'])
        item('relay', '换个人，接着说', '条', '相邻两条消息的说话人始终不同。')

        section('limits', '极限')
        item('unread', '一分钟也读不完的一分钟', '分钟', '按每条读 3 秒估算，钟表上的同一分钟里超过了 20 条。', len(self.minutes))
        item('picture_run', '最长的一串纯图', '条', '只看连发的纯图消息，不限参与人数。', c['images'])
        item('surge', '十分钟，热度翻了几番', '次', '相邻两个完整十分钟里，后段至少 20 条，且达到非零前段的三倍或更多。', c['adjacent'])
        item('from_zero', '从安静到热闹', '次', '前一个完整十分钟没人发言，紧接的完整十分钟至少有 20 条。', c['adjacent'])

        section('coincidences', '巧合')
        item('words', '不约而同发了同一句', '条', '不到 120 秒前，有其他群友发过同样的纯文字。', c['words_sample'])
        item('pictures', '这张图，我也有', '条', '不到 120 秒前，有其他群友单独发过同一张图。', c['pictures_sample'])
        item('same_second', '同一秒开口', '次', '同一秒里，至少两位群友发了消息。每秒只记一次。', c['seconds'])
        item('chain', '上一句的尾，下一句的头', '条', '相邻纯文字消息的末尾和开头恰好是同一个汉字。')
        item('hour', '刚好整点', '条', '消息发出时，分钟和秒数恰好都是零。')
        item('special', '那些特别的分钟', '条', ' · '.join(f'{t} 有 {c[t]:,} 条' for t in _SPECIAL),
             minutes={t: c[t] for t in _SPECIAL})
        for key, label, index in (('first', '年内可回看的第一条', 0), ('last', '截至统计时可回看的最后一条', -1)):
            row = self.replay[index] if self.replay else None
            c[key] = row['ms'] if row else 0
            item(key, label, '时间戳（毫秒）', '只在本期可回看的群友消息中取首尾。', len(self.replay),
                 value=local(row['ms']).strftime('%m 月 %d 日 %H:%M:%S') if row else '',
                 anchors=[row['id']] if row else [], clip=ctx.clips[row['id']] if row else '')
        ctx.chapters['A10'] = dict(key='A10', title='群聊奇妙数据',
                                   note='只看群友发言，按北京时间统计。',
                                   blocks=[b for b in blocks if b['items']])

    def awards(self):
        ctx = self.ctx
        awards = ctx.facts['awards'] = {}
        wins = ctx.facts['wins'] = {}
        share = ctx.facts['wins_share'] = {}
        offline = ctx.facts['wins_offline'] = {}
        blocks = []
        anchors = {ids[0] for examples in self.examples.values() for ids in examples.values()}
        order = {r['id']: i for i, r in enumerate(ctx.rows) if r['id'] in anchors}
        for number, (name, note, unit) in _AWARDS.items():
            key = f'R{number:02}'
            scores = self.scores[number]
            basis = awards[key] = dict(title=name, sample=len(scores), unit=unit, winners=[])
            if not scores:
                basis['reason'] = {4: '没有完整可证且有发言的日期', 5: '没有完整可证且有发言的夜间',
                                   10: '没有人达到 100 条有效文字消息', 18: '没有人发送至少 20 次表情包'}.get(
                                       number, '没有可核实的正向贡献')
                continue
            best = (min if number in (10, 28) else max)(scores.values())
            winners = sorted((u for u, value in scores.items() if value == best),
                             key=lambda u: (order[self.examples[number][u][0]], u))
            group = len(winners) >= 4
            ids = [mid for uid in winners for mid in self.examples[number][uid]]
            basis.update(winners=winners, anchors=ids, group=group)
            if isinstance(best, Fraction):
                sample = self.texts if number == 10 else self.scores[16]
                basis['ratios'] = [[int(best * sample[u]), sample[u]] for u in winners]
                result = f'{float(best):.2f} {unit}' if number == 10 else f'{float(best):.2%}'
            elif unit == '间隔':
                basis['ms'] = best
                result = _duration(best)
            else:
                basis['value'] = best
                result = f'{best:,} {unit}'
            if group:
                labels = [f'{len(winners)} 位群友共同达成']
            elif all(ctx.names.get(u) for u in winners):
                labels = [ctx.names[u] for u in winners]
            else:
                basis['reason'] = '无法核实全部得主的展示昵称，不顺延'
                continue
            kind = '群体成就' if group else '共同获奖' if len(winners) > 1 else '获奖'
            title = f'{key} · {name}'
            text = f'{kind}：{"、".join(labels)}。{result}。{note}'
            args = ('award', 'A11:' + key, title, text, ids)
            if not ctx.offer(*args, evidence=basis):
                continue
            blocks.append(dict(key=key, title=name, note=note,
                               items=[dict(label=label, value=result, tags=[kind]) for label in labels]))
            if not group:
                can_share = ctx.offer(*args, evidence=basis, purpose='share')
                can_collect = ctx.offer(*args, evidence=basis, purpose='offline')
                for uid in winners:
                    wins.setdefault(uid, []).append(name)
                    if can_share:
                        share.setdefault(uid, []).append(name)
                    if can_collect:
                        offline.setdefault(uid, []).append(name)
        ctx.chapters['A11'] = dict(key='A11', title='年度颁奖典礼',
                                   note='每人可以拿多个奖。两三人并列就一起获奖，四人及以上并列算群体成就。',
                                   blocks=blocks)


def build(ctx: BookContext):
    from scripts.yearbook.bot_book import command_matcher
    match = command_matcher(ctx)
    book = _Book(ctx)
    if ctx.rows:
        book.segment([r for r in ctx.rows if not r['bot']], ctx.rows[0]['ms'], ctx.rows[-1]['ms'], match)
    book.replies()
    book.people()
    book.fun()
    book.awards()
