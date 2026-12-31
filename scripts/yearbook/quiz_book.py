"""从已核实的全序记录出题。选项和揭晓一起核对，游戏图不复用阅读页的地址。"""
import random
import re
import unicodedata
from collections import Counter, defaultdict
from io import BytesIO
from itertools import zip_longest

from PIL import Image, ImageOps, ImageStat

from scripts.prepare_yearbook import local
from scripts.yearbook.bot_book import command_matcher
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.facts import _text_kind
from scripts.yearbook.release import digest, display, opaque

_MONTHS = [f'{i} 月' for i in range(1, 13)]
_WEEK = ['周' + day for day in '一二三四五六日']
_PERIODS = ['00:00–05:59', '06:00–11:59', '12:00–17:59', '18:00–23:59']
_KINDS = ('D01', 'D02', 'D03', 'D04')


def _winner(counts):
    top = max(counts.values(), default=0)
    leaders = [key for key, n in counts.items() if n == top]
    return leaders[0] if top and len(leaders) == 1 else None


def _question(kind, variant, prompt, options, correct, reveal, *, image='', full='', trend=None):
    choices = [dict(text=v, image='') if isinstance(v, str) else v for v in options]
    return dict(kind=kind, variant=variant, prompt=prompt, image=image, choices=choices,
                correct=correct, reveal=reveal, full=full, trend=trend or [], clip='')


def _statistics(ctx, banks):
    months = defaultdict(Counter)
    people = defaultdict(lambda: defaultdict(Counter))
    speakers, days = defaultdict(set), defaultdict(set)
    for row in ctx.rows:
        if row['bot']:
            continue
        when = local(row['ms'])
        m, uid = when.month - 1, row['sender']
        speakers[m].add(uid)
        days[uid].add(when.date())
        months['发言条数'][m] += 1
        months[f'{when.hour:02} 点这一小时的发言条数'][m] += 1
        months[f'{_PERIODS[when.hour // 6]} 的发言条数'][m] += 1
        months[f'{_WEEK[when.weekday()]}的发言条数'][m] += 1
        for p in row['parts']:
            if p['type'] == 'text':
                months['文字总字数'][m] += len(p['text'])
            elif p['type'] in ('image', 'market_face'):
                months['图片与商城表情段数'][m] += 1
            elif p['type'] == 'face':
                months['QQ 表情段数'][m] += 1
            elif p['type'] == 'reply':
                months['引用回复段数'][m] += 1
        person = people[uid]
        person['月份'][m] += 1
        for scope in ('全年', _MONTHS[m]):
            person[scope, '时段'][when.hour // 6] += 1
            person[scope, '星期'][when.weekday()] += 1
    months['发言人数'].update({m: len(uids) for m, uids in speakers.items()})
    for metric in sorted(months, key=lambda key: '点这一小时' in key):
        counts = months[metric]
        winner = _winner(counts)
        if winner is not None and len(counts) >= 2:
            trend = [counts[m] for m in range(12)]
            banks['*'].append(_question('D03', 'month', f'群友的{metric}，哪个月最多？', _MONTHS, winner,
                f'{_MONTHS[winner]}最高，记录为 {trend[winner]:,}。按北京时间统计，12 月未满整月。', trend=trend))
    for uid, stats in people.items():
        bank = banks.setdefault(uid, [])
        total = sum(stats['月份'].values())
        for value, title, bounds in [(total, '发言条数', [10, 100, 1000]), (len(days[uid]), '活跃天数', [30, 90, 180])]:
            a, b, c = bounds
            bank.append(_question('D05', 'total', f'你这一年的{title}落在哪一档？',
                [f'1–{a-1}', f'{a}–{b-1}', f'{b}–{c-1}', f'{c} 及以上'], sum(value >= n for n in bounds),
                f'按本期记录，你的{title}是 {value:,}。'))
        for key, counts in stats.items():
            winner = _winner(counts)
            if winner is None:
                continue
            scope, metric = ('全年', '月份') if key == '月份' else key
            if scope != '全年' and (len(stats['月份']) == 1 or sum(counts.values()) == 1):
                continue
            labels = {'月份': _MONTHS, '星期': _WEEK, '时段': _PERIODS}[metric]
            phrase = '星期几' if metric == '星期' else '哪个' + metric
            bank.append(_question('D05', 'personal', f'{scope}，你在{phrase}发言最多？', labels,
                winner, f'{labels[winner]}共 {counts[winner]:,} 条，占这段记录的 {counts[winner]}/{sum(counts.values())}。'))


def _norm(text):
    return re.sub(r'[\W_]', '', unicodedata.normalize('NFKC', text).casefold())


def picture(raw, region=''):
    # 重建静态像素，裁切在缩放前完成；不带原尺寸、文件名、调色板注释或其他帧。
    with Image.open(BytesIO(raw)) as src:
        image = ImageOps.exif_transpose(src).convert('RGBA')
    if region:
        w, h = image.size
        side = min(w, h) // 2
        if side < 48:
            return b''
        # 四个选项等尺寸，不让长宽比直接配对。
        image = image.crop((0, 0, side, side) if region == 'left' else (w-side, h-side, w, h))
        image = image.resize((48, 48), Image.Resampling.LANCZOS)
    image.thumbnail((160, 160), Image.Resampling.LANCZOS)
    flat = Image.new('RGB', image.size, '#fffdf4')
    flat.paste(image, mask=image.getchannel('A'))
    if region and max(high-low for low, high in ImageStat.Stat(flat).extrema) < 30:
        return b''
    out = BytesIO()
    flat.quantize(colors=256).save(out, 'PNG')
    return out.getvalue()


class _Review:
    def __init__(self, ctx, public):
        self.ctx, self.public = ctx, public
        self.assets = ctx.facts['question_assets'] = {}
        self.raw, self.tokens, self.rendered = {}, {}, {}
        self.counts = Counter()
        self.seen = set()

    def picture(self, key, region=''):
        if (key, region) not in self.rendered:
            source = self.ctx.game_avatars if region == 'avatar' else self.ctx.game_images
            data = picture(source[key], '' if region == 'avatar' else region)
            code = digest(data) if data else ''
            self.rendered[key, region] = code
            if code:
                self.raw[code] = data
        return self.rendered[key, region]

    def submit(self, key, q, anchors, deps, *, proof=None):
        choices = q['choices']
        labels = [item['text'] or f'图 {i+1}' for i, item in enumerate(choices)]
        if len(set(map(_norm, labels))) < 4:
            return
        images = {item['image'] for item in choices if item['image']}
        if images and (len(images) != 4 or q['image'] in images or q['full'] in images):
            return
        identity = q['prompt'], q['image']
        if identity in self.seen:
            return
        self.seen.add(identity)
        ctx = self.ctx
        mid = anchors[0]
        replay = ctx.clips.get(mid, '')
        text = ' / '.join(labels) + f"\n答案：{labels[q['correct']]}。{q['reveal']}"
        if replay:
            text += '\n可回到相关片段。'
        self.counts[q['variant']] += 1
        if not ctx.offer('game', 'quiz:' + key, q['prompt'], text, anchors, deps, purpose='game',
                         evidence=dict(question=q.copy(), proof=proof, replay=bool(replay))):
            return

        def keep(code):
            if code and code not in self.tokens:
                self.tokens[code] = opaque()
                self.assets[self.tokens[code]] = self.raw[code]
            return self.tokens.get(code, '')

        # 后续题只需保护题干和紧接的消息，不因其他片段提供干扰项而禁用它们。
        sources = anchors[:2] if q['kind'] == 'D02' else anchors
        related = {ctx.clips.get(mid, '') for mid in sources}
        for mid in sources:
            related.update(ctx.other_clips.get(mid, ()))
        self.public.append(dict(q, clip=replay, also_in=sorted(related - {'', replay}),
                                image=keep(q['image']), full=keep(q['full']),
                                choices=[dict(c, image=keep(c['image'])) for c in choices]))


def _options(target, pool, seed):
    # 同一批可复核，不能按原话先后或作者顺序凑相邻四个，否则选项集合本身就揭题。
    if target not in pool or len(pool) < 4:
        return []
    group = random.Random(seed).sample(pool, 4)
    if target in group:
        group.remove(target)
    return [target, *group[:3]]


def _dialogue(ctx, review, actors):
    if not ctx.game_clips:
        return
    match = command_matcher(ctx)
    names = [_norm(name) for name in ctx.names.values() if _norm(name)]
    quotes, frequencies = {}, Counter()
    for i, row in enumerate(ctx.rows):
        text = ''.join(p['text'] for p in row['parts'] if p['type'] == 'text').strip()
        if not text:
            continue
        norm = _norm(text)
        frequencies[norm] += 1
        if (row['bot'] or len(row['parts']) != 1 or row['id'] not in ctx.game_clips or not 5 <= len(norm) <= 96 or len(text) > 140
                or _text_kind(text) != 'language_messages' or match(text, row['ms'])
                or any(name in norm for name in names)
                or re.search(r'[@＠:/\\\x00-\x1f]|\d{4}|\d+\s*[年月日时点分秒]|\.\w{2,4}\b', text)):
            continue
        try:
            quotes[i] = display(text, ctx.identities)
        except ValueError:
            continue
    quotes = {i: t for i, t in quotes.items() if frequencies[_norm(t)] == 1}
    indices = list(quotes)
    images = list(ctx.game_images)
    for i, text in quotes.items():
        row = ctx.rows[i]
        mid, uid = row['id'], row['sender']
        clip = ctx.game_clips[mid]
        group = _options(uid, actors, mid)
        if group:
            choices = [dict(text=ctx.names[k], image=review.picture(k, 'avatar')) for k in group]
            q = _question('D01', 'speaker', f'谁说过这句话？\n「{text}」', choices, 0,
                          f"{local(row['ms']):%m 月 %d 日 %H:%M}，{ctx.names[uid]} 发出了这句话。")
            review.submit('speaker:' + mid, q, [mid], [clip], proof=group)
        if i + 1 >= len(ctx.rows):
            continue
        nxt = ctx.rows[i + 1]
        if nxt['break_before'] or nxt['bot'] or ctx.game_clips.get(nxt['id']) != clip:
            continue
        anchors, deps = [mid, nxt['id']], [clip]
        parts = nxt['parts']
        proof = None
        if len(parts) == 1 and parts[0]['type'] in ('image', 'market_face') and parts[0]['key'] in images:
            key = parts[0]['key']
            group = _options(key, images, mid)
            if len({ctx.image_groups.get(k, k) for k in group}) != 4:
                continue
            choices = [dict(text='', image=review.picture(k)) for k in group]
            variant, question = 'image', '紧接着出现的是哪张图？'
            deps += ['image:' + k for k in group]
            proof = group
        elif i + 1 in quotes:
            group = _options(i+1, indices, mid)
            if len(group) != 4 or i in group:
                continue
            choices = [quotes[k] for k in group]
            variant, question = 'text', '紧接着出现的是哪句话？'
            anchors.extend(ctx.rows[k]['id'] for k in group[1:])
            deps.extend(ctx.game_clips[a] for a in anchors[2:])
        else:
            continue
        stamp = f"{local(nxt['ms']):%m 月 %d 日 %H:%M:%S}，同一段对话里的下一条记录。"
        q = _question('D02', variant, f'{question}\n「{text}」', choices, 0, stamp)
        review.submit('next:' + mid, q, anchors, deps, proof=proof)


def _stickers(ctx, review, actors):
    museum = ctx.facts.get('museum', {})
    shown = {k: next((a for a in d['keys'] if a in ctx.game_images), '') for k, d in museum.items()}
    shown = {k: a for k, a in shown.items() if a}
    first_ids = {museum[k]['anchors'][0] for k in shown}
    first_ms = {r['id']: r['ms'] for r in ctx.rows if r['id'] in first_ids} if shown else {}
    corners = [k for k, a in shown.items() if review.picture(a, 'left') and review.picture(a, 'right')]
    for family, image in shown.items():
        data = museum[family]
        anchors, deps = data['anchors'], ['image:' + image]
        counts = data['counts']
        picture = review.picture(image)
        for variant, who, prompt in [('first', data['first'], '今年最早发这张表情包的是谁？'),
                                     ('most', _winner(counts), '这一年谁发这张表情包最多？')]:
            group = _options(who, actors, variant + family)
            if group and anchors[0] in first_ms:
                choices = [dict(text=ctx.names[k], image=review.picture(k, 'avatar')) for k in group]
                note = (f"{local(first_ms[anchors[0]]):%m 月 %d 日 %H:%M:%S}，{ctx.names[who]} 留下年内第一条记录。"
                        if variant == 'first' else f'{ctx.names[who]} 全年共发了 {counts[who]} 次，使用次数最多。')
                q = _question('D04', variant, prompt, choices, 0, note, image=picture)
                review.submit(variant + ':' + family, q, anchors, deps, proof=[group, counts, data['first']])
        n = sum(counts.values())
        q = _question('D04', 'range', '这张表情包全年发了多少次？', ['1–4 次', '5–19 次', '20–99 次', '100 次及以上'],
                      sum(n >= x for x in (5, 20, 100)), f'全年共 {n} 次，{len(counts)} 位群友发过。', image=picture)
        review.submit('range:' + family, q, anchors, deps, proof=counts)
        group = _options(family, corners, family)
        if group:
            keys = [shown[k] for k in group]
            choices = [dict(text='', image=review.picture(k, 'right')) for k in keys]
            if review.picture(image, 'left') in {c['image'] for c in choices}:
                continue
            q = _question('D04', 'crop', '从左上角猜猜，哪个右下角也属于这张表情包？', choices, 0,
                          '把两角拼回原图，看看猜对了吗？', image=review.picture(image, 'left'), full=picture)
            review.submit('crop:' + family, q, anchors, ['image:' + k for k in keys], proof=keys)
    for i, period in enumerate([*_MONTHS, '全年']):
        annual = period == '全年'
        scores = {k: sum(v['months']) if annual else v['months'][i] for k, v in museum.items()}
        winner = _winner(scores)
        group = _options(winner, [k for k in shown if scores[k]], period)
        if group:
            choices = [dict(text='', image=review.picture(shown[k])) for k in group]
            prompt = '这四张表情包中，哪一张全年发送次数最多？' if annual else f'{period}发送次数冠军是哪张表情包？'
            basis = '本期全年' if annual else '当月'
            q = _question('D04', 'champion', prompt, choices, 0,
                          f'{period}共发了 {scores[winner]} 次，按{basis}记录统计。')
            review.submit(f'champion:{i}', q, museum[winner]['anchors'], ['image:' + shown[k] for k in group],
                          proof=[group, [scores[k] for k in group]])


def build(ctx: BookContext):
    banks = {'*': [], '': []}
    _statistics(ctx, banks)
    normalized = Counter(_norm(n) for n in ctx.names.values())
    actors = [uid for uid in banks if uid in ctx.game_avatars and uid in ctx.names and _norm(ctx.names[uid])
              and normalized[_norm(ctx.names[uid])] == 1]
    review = _Review(ctx, banks['*'])
    _dialogue(ctx, review, actors)
    _stickers(ctx, review, actors)
    # 精选以核对顺序为基线，轮取子题型；同一段后续只保留一个获准问法。
    variants = ('speaker', 'text', 'image', 'month', 'crop', 'first', 'most', 'range', 'champion')
    by_variant = {k: [] for k in variants}
    for q in banks['*']:
        by_variant[q['variant']].append(q)
    # 不把同一张图的几个问法连续放在开场。
    for shift, variant in enumerate(('first', 'most', 'range'), 1):
        seq = by_variant[variant]
        by_variant[variant] = seq[shift:] + seq[:shift]
    public = [q for group in zip_longest(*by_variant.values()) for q in group if q]
    banks['*'] = public
    counts = Counter(q['kind'] for q in public)
    ctx.facts['questions'] = banks
    ctx.facts['question_counts'] = dict(public={k: counts[k] for k in _KINDS},
        mixed=len(public) if len(counts) == 4 else 0,
        variants={k: len(v) for k, v in by_variant.items()}, candidates=dict(review.counts),
        normal=counts['D03'], hard=counts['D03'], personal={u: len(v) for u, v in banks.items() if u != '*'})
