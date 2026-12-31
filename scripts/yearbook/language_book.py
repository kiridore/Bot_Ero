"""同一批群友语料生成板油大辞典、本人用语与复读依据。"""
import io
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from functools import cache
from itertools import groupby
from typing import NamedTuple

import jieba

from scripts.prepare_yearbook import local
from scripts.yearbook.bot_book import _text, command_matcher
from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.facts import _day, _text_kind
from scripts.yearbook.release import digest, opaque

_STOP = '的了是在和我你他她它这那也就都啊吗吧呢'
_STOPS = frozenset(_STOP)
# 在分词前截断资源串；不能把删改后的文本当成一句原话或复读键。
_NOISE = re.compile(
    r'(?i)(?:[a-z]+://|file:|www\.|[a-z]:[\\/]|u_[\w-]{12,}|\[cq:|javascript:|data:|(?:^|\s)[./\\]+\w+[\\/])\S*'
    r'|[a-z0-9_.+-]+@[a-z0-9.-]+|[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.[a-z]{2,}(?:[/?:#]\S*)?'
    r'|(?:\d[ .-]?){5,}|[a-z0-9_+/=-]{24,}|(?<!\S)\S*[\ufffd\ud800-\udfff\ue000-\uf8ff]\S*'
    r'|[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]')


class _EffectiveText(NamedTuple):
    original: str
    text: str
    length: int
    command: bool


def effective_text(row, match) -> _EffectiveText:
    """A04、B06 和文字奖共用；分词需要隔断，计长不能把人工空格算进去。"""
    texts = [p['text'] for p in row['parts'] if p['type'] == 'text']
    original = ''.join(texts).strip()
    command = bool(match(_text(row), row['ms']))
    if command or _text_kind(original) != 'language_messages':
        return _EffectiveText(original, '', 0, command)
    pieces = [part.strip() for raw in texts for part in _NOISE.split(raw) if part.strip()]
    text = ' '.join(pieces)
    if _NOISE.search(unicodedata.normalize('NFKC', text)):
        return _EffectiveText(original, '', 0, False)
    return _EffectiveText(original, text, sum(map(len, pieces)), False)


@cache
def _dictionary():
    # 默认 jieba.cache 不校验词典内容。直接用本次摘要对应的字节建前缀树，不读写共享缓存。
    tokenizer = jieba.Tokenizer()
    with tokenizer.get_dict_file() as stream:
        raw = stream.read()
    tokenizer.FREQ, tokenizer.total = tokenizer.gen_pfdict(io.BytesIO(raw))
    tokenizer.initialized = True
    return tokenizer, digest(raw)


@dataclass
class _Profile:
    days: set = field(default_factory=set)
    messages: int = 0
    characters: int = 0
    longest: int = 0
    words: Counter = field(default_factory=Counter)
    marks: Counter = field(default_factory=Counter)
    endings: Counter = field(default_factory=Counter)
    singles: Counter = field(default_factory=Counter)
    sentences: dict = field(default_factory=lambda: defaultdict(list))


def _scan(ctx):
    match = command_matcher(ctx)
    tokenizer, sha = _dictionary()
    ctx.facts['language_rules'] = dict(jieba=jieba.__version__, dictionary_sha256=sha, hmm=False,
        mode='exact', stop=_STOP, stop_sha256=digest(_STOP.encode()),
        probability='p=(n+0.5)/(N+1)', score='log(p/(1-p))-log(q/(1-q))', multiple='p/q',
        cloud='n>=3, speakers>=2, top 300', month='n>=5, speakers>=2',
        personal='n>=5, N>=100, M>=100', repeat='adjacent>=3; speakers>=3 in [t,t+120s)')
    people, hits = defaultdict(_Profile), defaultdict(list)
    months, repeats = [Counter() for _ in range(12)], defaultdict(list)
    dates = []
    for i, row in enumerate(ctx.rows):
        month = local(row['ms']).month - 1
        dates.append(month)
        if row['bot']:
            continue
        profile = people[row['sender']]
        profile.days.add(_day(row['ms']))
        parts = row['parts']
        if len(parts) == 1 and parts[0]['type'] in ('image', 'market_face'):
            key = parts[0]['key']
            repeats['image', ctx.image_groups.get(key, key)].append(i)
            continue
        original, text, length, _ = effective_text(row, match)
        if not text:
            continue
        pure = len(parts) == 1 and text == original
        if pure:
            repeats['text', text].append(i)
            profile.sentences[text].append(i)
        profile.messages += 1
        profile.characters += length
        profile.longest = max(profile.longest, length)
        profile.marks.update(c for c in text if unicodedata.category(c).startswith('P'))
        words = [word for word in tokenizer.cut(text, cut_all=False, HMM=False) if word.isalnum()]
        if words:
            profile.endings[words[-1]] += 1
            if pure and len(text) == 1:
                profile.singles[text] += 1
            profile.words.update(words)
            months[month].update(words)
            for word in words:
                hits[word].append(i)
    ctx.facts['vocabulary'] = {uid: len(p.words) for uid, p in people.items()}
    grass = ctx.word_groups.get('草', '草')
    ctx.facts['grass'] = {uid: sum(n for w, n in p.words.items() if ctx.word_groups.get(w, w) == grass)
                          for uid, p in people.items()}
    return people, hits, dates, months, repeats


def _rounds(rows, indices):
    for _, adjacent in groupby(enumerate(indices), key=lambda pair: pair[1] - pair[0]):
        run = [i for _, i in adjacent]
        if len(run) >= 3:
            yield '连续复读', run
    # 未满三人只移走最早的命中；成轮后跳过整个半开窗口，同人不重复计贡献。
    left = right = 0
    speakers = Counter()
    while left < len(indices):
        first = rows[indices[left]]
        while right < len(indices) and rows[indices[right]]['ms'] < first['ms'] + 120_000:
            speakers[rows[indices[right]]['sender']] += 1
            right += 1
        if len(speakers) >= 3:
            yield '集体复读', indices[left:right]
            speakers.clear()
            left = right
        else:
            uid = first['sender']
            speakers[uid] -= 1
            if not speakers[uid]:
                del speakers[uid]
            left += 1


def _clips(ctx, indices):
    result = {}
    for i in indices:
        row = ctx.rows[i]
        if clip := ctx.clips.get(row['id']):
            result.setdefault(clip, local(row['ms']).strftime('%m 月 %d 日 %H:%M'))
    return result


def _repetition(ctx, repeats):
    text_counts, image_counts, images = Counter(), Counter(), Counter()
    totals, scenes = Counter(), []
    for (kind, key), indices in repeats.items():
        if len(indices) < 3:
            continue
        for mode, run in _rounds(ctx.rows, indices):
            users = {ctx.rows[i]['sender'] for i in run}
            picture = kind == 'image'
            label = '图片' if picture else '文字'
            totals[label + mode] += 1
            if mode == '集体复读':
                if picture:
                    images[key] += 1
                    image_counts.update(users)
                else:
                    text_counts.update(users)
            first = ctx.rows[run[0]]
            stamp = local(first['ms']).strftime('%m 月 %d 日 %H:%M:%S')
            tags = [label, mode]
            item = dict(value=f'{len(users)} 人 · {len(run)} 条', note=stamp, tags=tags)
            if picture:
                asset = next((ctx.rows[i]['parts'][0]['key'] for i in run
                              if ctx.rows[i]['parts'][0]['key'] in ctx.media), None)
                if not asset:
                    continue
                item.update(label='同一张图', image=ctx.media[asset], thumb=ctx.thumbs.get(asset, ''))
                if asset in ctx.animated:
                    tags.append('动图')
            else:
                if not ctx.offer('word', f'language:repeat:{mode}:{first["id"]}', mode + ' · ' + stamp,
                                 f'群体现场 · {item["value"]}，原话：{key}', [ctx.rows[i]['id'] for i in run],
                                 evidence=dict(mode=mode, people=len(users), text=key)):
                    continue
                item['label'] = key
            if clips := _clips(ctx, run):
                item['clip'] = next(iter(clips))
            scenes.append((run[0], item))
    ctx.facts.update(repeats=dict(text_counts), sticker_repeats=dict(image_counts),
                     image_repeat_rounds=dict(images), language_rounds=dict(totals))
    return [dict(key='rounds', title='那些接上来的声音',
                 note='连续复读要连发至少三条，中间没人插话。集体复读要在两分钟内凑齐至少三人，中间可以插话。',
                 items=[dict(label=k, value=f'{totals[k]:,} 轮') for k in
                        ('文字连续复读', '文字集体复读', '图片连续复读', '图片集体复读')]),
            dict(key='scenes', title='复读现场', items=[item for _, item in sorted(scenes, key=lambda s: s[0])])]


def _relative(counts, all_counts, total, overall):
    # log 单调；比较精确的优势比，防止浮点舍入拆散并列。展示的是频率比而非优势比。
    result = []
    other = overall - total
    if not other:
        return result
    for word, n in counts.items():
        if n < 5:
            continue
        m = all_counts[word] - n
        p = Fraction(2 * n + 1, 2 * total + 2)
        q = Fraction(2 * m + 1, 2 * other + 2)
        if p > q:
            result.append((word, p * (1 - q) / (q * (1 - p)), p / q))
    return sorted(result, key=lambda x: x[1], reverse=True)


def _shortlists(people, counts):
    total = counts.total()
    features, wanted = {}, set()
    for uid, profile in people.items():
        for counter, limit in ((profile.words, 10), (profile.endings, 5), (profile.singles, 5)):
            wanted.update(word for word, _ in counter.most_common(limit))
        n = profile.words.total()
        features[uid] = []
        if min(n, total - n) >= 100:
            features[uid] = _relative(profile.words, counts, n, total)
            wanted.update(word for word, _, _ in features[uid])
    return features, wanted


def _permissions(ctx, hits, dates, wanted, highest):
    selected, public = set(), set()
    grouped = set(ctx.word_groups) | set(ctx.word_groups.values())
    exports = {'share': {}, 'offline': {}}
    rules = fingerprint(ctx.facts['language_rules'])
    # 工作台只展开各月首尾。中间行字句、身份或关联变化也必须让旧许可失效。
    speakers = {uid: fingerprint(who) for uid, who in ctx.identities.items()}
    signatures = {}
    for word, indices in hits.items():
        users = {ctx.rows[i]['sender'] for i in indices}
        cloud = len(indices) >= 3 and len(users) >= 2 and word not in _STOPS
        common = cloud or word in highest or word in grouped
        if not common and word not in wanted:
            continue
        first, last, trend = {}, {}, [0] * 12
        for i in indices:
            if i not in signatures:
                row = ctx.rows[i]
                signatures[i] = fingerprint([row, speakers.get(row['sender'])])
            month = dates[i]
            first.setdefault(month, i)
            last[month] = i
            trend[month] += 1
        anchors = [ctx.rows[i]['id'] for i in sorted(set(first.values()) | set(last.values()))]
        basis = dict(word=word, months=trend, people=len(users), rules=rules,
                     hits_sha256=fingerprint([signatures[i] for i in indices]))
        scope = '群体词典与本人用语' if cloud or word in highest else '本人用语及经确认的词族原写法'
        text = f'{scope} · 原写法「{word}」 · {len(users)} 人，{len(indices)} 次。只摘词，不摘整句。'
        args = ('word', 'language:word:' + word, word, text, anchors)
        if ctx.offer(*args, evidence=basis):
            selected.add(word)
            if common:
                public.add(word)
        if cloud:
            for purpose, result in exports.items():
                if ctx.offer(*args, purpose=purpose, evidence=basis):
                    result[word] = len(indices)
    for purpose, result in exports.items():
        ctx.facts['words_' + purpose] = dict(Counter(result).most_common(300))
    return selected, public


def _dictionary_blocks(ctx, hits, dates, public):
    families = defaultdict(list)
    for word in hits:
        families[ctx.word_groups.get(word, word)].append(word)
    terms = {word: opaque() for word in hits if word in public}
    covered = {int(k[-2:]) - 1 for k in ctx.stats.get('months', {})} or set(dates)
    blocks = []
    for key, title in [('words', '原始写法'), ('families', '确认词族')]:
        items, windows = [], defaultdict(list)
        for word, variants in families.items() if key == 'families' else ((w, [w]) for w in terms):
            if key == 'families' and (len(variants) < 2 or word not in terms or not set(variants) <= public):
                continue
            indices = hits[word] if key == 'words' else sorted(i for w in variants for i in hits[w])
            entry = terms[word] if key == 'words' else opaque()
            users = [set() for _ in range(12)]
            trend, first = [0] * 12, {}
            for i in indices:
                month = dates[i]
                first.setdefault(month, i)
                trend[month] += 1
                users[month].add(ctx.rows[i]['sender'])
            count = len(set().union(*users))
            series = [n if m in covered else None for m, n in enumerate(trend)]
            item = dict(label=word, value=f'{len(indices):,} 次', note=f'{count:,} 人', entry=entry, values=series)
            # 只下发各窗口已核准的排名索引。月人数不能相加作为跨月去重人数。
            if word not in _STOPS:
                for start in range(12):
                    seen, n, earliest = set(), 0, None
                    for end in range(start, 12):
                        n += trend[end]
                        seen.update(users[end])
                        if earliest is None:
                            earliest = first.get(end)
                        if n >= 3 and len(seen) >= 2:
                            windows[start, end].append((-n, earliest, len(items)))
            items.append(item)
            start, end = [local(ctx.rows[i]['ms']).strftime('%m 月 %d 日') for i in (indices[0], indices[-1])]
            peaks = [str(i + 1) for i, n in enumerate(trend) if n == max(trend)]
            peak = '每个月' if len(peaks) == 12 else '、'.join(peaks) + ' 月'
            detail = [dict(key='trend', title='逐月出现', items=[dict(label='出现次数', values=series)]),
                      dict(key='life', title='年内足迹', items=[dict(label='初见', value=start),
                           dict(label='末见', value=end), dict(label='峰值', value=f'{peak} · {max(trend):,} 次'),
                           dict(label='出现月份', value=f'{len(first)} 个月')])]
            if key == 'families':
                detail.append(dict(key='spellings', title='原始写法', items=[
                    dict(label=w, value=f'{len(hits[w]):,} 次', entry=terms[w]) for w in variants]))
            if clips := _clips(ctx, indices):
                detail.append(dict(key='clips', title='在聊天里遇见', items=[
                    dict(label=stamp, clip=clip) for clip, stamp in clips.items()]))
            ctx.entries[entry] = dict(key='T04', title=word, lead=f'{title} · {count:,} 人用过，共 {len(indices):,} 次。',
                                      note='初见和末见只看今年的群聊记录，不代表这个词从哪来、后来还用不用。', blocks=detail)
        blocks.append(dict(key=key, title=title, items=items))
        blocks.append(dict(key=key + '-windows', items=[
            dict(key=f'{a+1}-{b+1}', label=f'{a+1} 至 {b+1} 月', values=[j for _, _, j in sorted(ranks)[:300]])
            for (a, b), ranks in windows.items()]))
    return terms, blocks


def _multiple(ratio):
    return ('略高于 1' if round(float(ratio), 2) == 1 else f'{float(ratio):.2f}'.rstrip('0').rstrip('.')) + ' 倍'


def _monthly(ctx, months, hits, dates, terms, counts, highs):
    result = []
    overall = counts.total()
    for m, month in enumerate(months):
        if not month:
            continue
        n = month.total()
        items = [dict(label=word, value=f'{month[word]:,} 次', entry=terms[word], key='peak')
                 for word in highs[m] if word in terms]
        cutoff, taken = None, 0
        for word, score, multiple in _relative(month, counts, n, overall):
            if cutoff is not None and score < cutoff:
                break
            if word not in terms or word in _STOPS:
                continue
            people = {ctx.rows[i]['sender'] for i in hits[word] if dates[i] == m}
            if len(people) < 2:
                continue
            items.append(dict(label=word, value=_multiple(multiple), key='relative', entry=terms[word],
                              note=f'本月 {month[word]:,}/{n:,} · 其他月 {counts[word]-month[word]:,}/{overall-n:,}'))
            taken += 1
            if taken == 5:
                cutoff = score
        if items:
            result.append(dict(key=f'month-{m+1}', title=f'{m+1} 月', items=items))
    return result


def _quotation(ctx, uid, text, indices, scope):
    ids = [ctx.rows[i]['id'] for i in indices]
    def offer(name, *, selected_only=False):
        return ctx.offer('word', f'language:{name}:{uid}:{text}', name, f'仅本人 · {len(ids)} 次 · 完整原话：{text}',
                         [ids[0], ids[-1]], original=text, selected_only=selected_only,
                         evidence=dict(scope=name, quote_ids=ids, hits_sha256=fingerprint(ids), sender=uid))

    # 旧版可只在后生成的栏目选入。先用本批完整来源核验旧正选，不把其他栏目的试探加入候选。
    if ctx.approved['excerpt'] and ((uid, text), tuple(ids)) not in ctx.originals:
        for name in ('本人最长消息', '本人完整句', '辨识词例句'):
            if offer(name, selected_only=True):
                break
        else:
            person = ctx.stats.get('people', {}).get(uid)
            if len(ids) == 1 and person and 'first_id' in person and 'last_id' in person:
                ctx.offer_bookend(ctx.rows[indices[0]], person['first_id'], person['last_id'], selected_only=True)
    if offer(scope):
        return dict(label=text, value=f'{len(ids):,} 次', clip=next(iter(_clips(ctx, indices)), ''))
    return None


def _examples(ctx, people, hits, features):
    # 一次走完每个词的命中；不为每位群友重新遍历热门词的全年记录。
    authors = defaultdict(set)
    for uid, ranking in features.items():
        for word, _, _ in ranking:
            authors[word].add(uid)
    examples, clips = {}, {}
    for word, users in authors.items():
        for i in hits[word]:
            row = ctx.rows[i]
            uid = row['sender']
            if uid not in users:
                continue
            if clip := ctx.clips.get(row['id']):
                clips.setdefault((uid, word), clip)
            if len(row['parts']) == 1:
                text = row['parts'][0]['text'].strip()
                if text in people[uid].sentences:
                    examples.setdefault((uid, word), text)
    return examples, clips


def _personal(ctx, people, hits, features, counts, selected, terms, lab):
    total = counts.total()
    common = [dict(label=w, value=f'{counts[w]:,} 次', entry=terms[w])
              for w in sorted(terms, key=counts.get, reverse=True) if w not in _STOPS][:5]
    group = [dict(key='group', title='群里常说的词', items=common)] if common else []
    samples, clips = _examples(ctx, people, hits, features)
    for uid, profile in [*people.items(), ('', _Profile())]:
        pages = ctx.people.setdefault(uid, {})
        if not profile.messages:
            lead = f'群体视角 · 大家一共写了 {total:,} 个词。' if total else '群体视角 · 没有可统计的文字。'
            pages['B06'] = dict(key='B06', title='群里的文字', lead=lead, blocks=[lab] if total else [])
            pages['B07'] = dict(key='B07', title='大家怎么说', lead='群体视角 · 没有可供比较的个人用词记录。', blocks=group)
            continue
        enough = len(profile.days) >= 3 and profile.messages >= 10
        length = [dict(label='平均每条', value=f'{profile.characters / profile.messages:.1f} 字'),
                  dict(label='最长消息', value=f'{profile.longest:,} 字'),
                  dict(label='单字消息', value=f'{profile.singles.total():,} 条')]
        for text, indices in profile.sentences.items():
            if len(text) == profile.longest:
                if quote := _quotation(ctx, uid, text, indices, '本人最长消息'):
                    length[1].update(note=quote['label'], clip=quote['clip'])
                break
        blocks = [dict(key='length', title='文字的长短', items=length)]
        for key, title, counter, limit in [('words', '高频词' if enough else '用过的词', profile.words, 10),
                                             ('marks', '标点', profile.marks, 5),
                                             ('endings', '句尾的词', profile.endings, 5),
                                             ('singles', '单字成句', profile.singles, 5)]:
            items = [dict(label=w, value=f'{n:,} 次', entry=terms.get(w, '')) for w, n in counter.most_common(limit)
                     if key == 'marks' or w in selected]
            if items:
                blocks.append(dict(key=key, title=title, items=items))
        sentences = []
        for text, indices in sorted(profile.sentences.items(), key=lambda pair: -len(pair[1]))[:10]:
            if item := _quotation(ctx, uid, text, indices, '本人完整句'):
                if enough and len(indices) >= 2:
                    item['note'] = '口头禅'
                sentences.append(item)
        if sentences:
            blocks.append(dict(key='sentences', title='完整句', items=sentences))
        pages['B06'] = dict(key='B06', title='你的语言习惯', lead=f'你的 {profile.messages:,} 条文字消息里，用了 {len(profile.words):,} 种词。',
                            note=('次数相同的，先说过的排在前面。' if enough else '只记录实际出现，不推断习惯。'), blocks=blocks)
        n = profile.words.total()
        items, examples, phrases = [], [], {}
        for w, _, ratio in features[uid]:
            if w in selected:
                own = profile.words[w]
                items.append(dict(label=w, entry=terms.get(w, ''), value=_multiple(ratio), clip=clips.get((uid, w), ''),
                                  note=f'你 {own:,}/{n:,} · 其他群友 {counts[w]-own:,}/{total-n:,}'))
            if example := samples.get((uid, w)):
                phrases[example] = phrases.get(example, False) or w in selected
        for example, has_word in phrases.items():
            quote = _quotation(ctx, uid, example, profile.sentences[example], '辨识词例句')
            if quote and has_word:
                examples.append(quote)
        if items:
            details = [dict(key='features', title='你比其他群友更常用的词', items=items)]
            if examples:
                details.append(dict(key='examples', title='你说过的话', items=examples))
            pages['B07'] = dict(key='B07', title='一看就知道是你', lead='',
                                note='斜杠前是这个词出现的次数，后面是总词次。倍数是你的词频除以其他群友的词频。两边的词频都按（词次 + 0.5）/（总词次 + 1）平滑，排名按平滑对数优势比计算。',
                                blocks=details)
        else:
            pages['B07'] = dict(key='B07', title='大家怎么说', lead='群体视角 · 这页不比较个人用词。',
                                note='你和其他群友各自至少用了 100 个词，且你说过这个词至少 5 次，才会比较。', blocks=group)


def build(ctx: BookContext):
    people, hits, dates, months, repeats = _scan(ctx)
    rounds = _repetition(ctx, repeats)
    del repeats
    counts = Counter({word: len(indices) for word, indices in hits.items()})
    highs = []
    for month in months:
        peak = max((n for w, n in month.items() if w not in _STOPS), default=0)
        highs.append([w for w, n in month.items() if n == peak and w not in _STOPS])
    features, wanted = _shortlists(people, counts)
    selected, public = _permissions(ctx, hits, dates, wanted, set().union(*highs))
    terms, blocks = _dictionary_blocks(ctx, hits, dates, public)
    blocks.extend(_monthly(ctx, months, hits, dates, terms, counts, highs))
    marks, ends = Counter(), Counter()
    for profile in people.values():
        marks.update(profile.marks)
        ends.update(profile.endings)
    lab = dict(key='lab', title='语言研究所', items=[
        dict(label='有效文字消息', value=f'{sum(p.messages for p in people.values()):,} 条'),
        dict(label='不同的原词', value=f'{len(counts):,} 种'),
        dict(label='标点', value=f'{marks.total():,} 个'),
        dict(label='单字消息', value=f'{sum(p.singles.total() for p in people.values()):,} 条')])
    blocks.append(lab)
    blocks.append(dict(key='endings', title='句末一笔', items=[dict(label=w, value=f'{n:,} 次', entry=terms[w])
                                                            for w, n in ends.most_common(10) if w in terms]))
    ctx.chapters['A07'] = dict(key='A07', title='板油大辞典', lead=f'这一年，群友们写下了 {counts.total():,} 个词。',
                               note='北京时间 · 不计指令，标点另计。', blocks=blocks + rounds)
    _personal(ctx, people, hits, features, counts, selected, terms, lab)
