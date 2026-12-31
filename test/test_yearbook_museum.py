"""ON-02 / ON-08：合成全序，不读取聊天、媒体或工作台。"""
import json
import unittest
from collections import Counter
from datetime import datetime
from fractions import Fraction
from unittest.mock import patch

from scripts.prepare_yearbook import CN
from scripts.yearbook import awards_book
from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.museum_book import _ecology, build, build_people
from webapp.yearbook.edition_models import ChapterContent, Item


DAY = 86_400_000
JAN = int(datetime(2026, 1, 1, tzinfo=CN).timestamp() * 1000)
OCT = int(datetime(2026, 10, 1, tzinfo=CN).timestamp() * 1000)


def photo(key, sticker=True):
    return dict(type='image', key=key, subtype='sticker' if sticker else 'photo')


def blocks(chapter):
    return {block['key']: block['items'] for block in chapter['blocks']}


class MuseumBookTest(unittest.TestCase):
    def setUp(self):
        self.rows = []

    def send(self, ms, uid, *parts, gap=False, bot=False):
        mid = 'synthetic-message-' + str(len(self.rows))
        self.rows.append(dict(id=mid, ms=ms, sender=uid, parts=list(parts), bot=bot, break_before=gap))
        return mid

    def book(self, *keys, **options):
        media = {key: f'/api/yearbook/2026/media/{i:032x}' for i, key in enumerate(keys, 1)}
        ctx = BookContext(rows=sorted(self.rows, key=lambda r: r['ms']), media=media, **options)
        build(ctx)
        build_people(ctx)
        return ctx

    def test_mixed_sends_family_union_and_independent_permissions(self):
        self.send(JAN, 'aloe', photo('base', False), photo('variant'), photo('similar'))
        first = self.send(JAN + 1, 'aloe', photo('base'))
        self.send(JAN + DAY, 'rose', photo('variant'), dict(type='market_face', key='market'))
        self.send(JAN + DAY, 'bot', photo('base'), bot=True)
        self.send(JAN + DAY, 'aloe', photo('private'))
        url = '/api/yearbook/2026/exports/' + 'a' * 32
        options = dict(image_groups={'variant': 'base'}, downloads={'variant': url},
                       animated={'variant'}, thumbs={'variant': '/api/yearbook/2026/media/' + 'e' * 32},
                       clips={first: 'b' * 32})
        ctx = self.book('base', 'variant', 'similar', 'market', **options)
        self.assertEqual(len(ctx.museum), 3)
        merged = ctx.museum[0]
        self.assertEqual(merged['values'], [4, 2, 2, 1])
        self.assertFalse(merged['export_url'])
        entry = ctx.entries[merged['entry']]
        self.assertEqual(entry['key'], 'T05')
        detail = blocks(entry)
        self.assertEqual(detail['replays'][0]['clip'], 'b' * 32)
        self.assertEqual([v['value'] for v in detail['variants']], ['2 次', '2 次'])
        self.assertEqual(detail['variants'][1]['export_url'], url)
        self.assertIn('动图', detail['variants'][1]['tags'])
        self.assertEqual(ctx.facts['sticker_counts']['aloe'], {'base': 3, 'similar': 1, 'private': 1})
        self.assertEqual(ctx.facts['adoptions'], {'aloe': 1})
        self.assertNotIn('bot', ctx.people)
        self.assertEqual(ctx.facts['museum']['base']['keys'], ['base', 'variant'])
        self.assertEqual(ctx.facts['museum']['private']['entry'], '')
        self.assertEqual(ctx.facts['museum']['base']['months'], [4] + [0]*11)
        other = self.book('base', **options)
        self.assertNotIn('variants', blocks(next(iter(other.entries.values()))))
        payload = json.dumps([other.chapters, *other.people.values(), other.museum, other.entries])
        for secret in ('synthetic-message-', 'base', 'variant', 'private', 'aloe', 'rose', url):
            self.assertNotIn(secret, payload)

    def test_only_confirmed_reused_photos_enter(self):
        self.send(JAN, 'a', photo('shared', False), photo('solo', False), photo('unknown', False))
        self.send(JAN, 'b', photo('shared', False), photo('unknown', False))
        self.send(JAN, 'bot', photo('solo'), bot=True)
        ctx = self.book('shared', 'solo', approved={'excerpt': {'image:shared', 'image:solo'}, 'replay': {'image:unknown'}})
        self.assertEqual(list(ctx.facts['museum']), ['shared'])
        self.assertEqual(ctx.museum[0]['values'], [2, 2, 1, 0])

    def test_real_champions_ties_and_deduplicated_wall(self):
        self.send(JAN, 'a', *([photo('again')]*3), photo('second'))
        self.send(JAN + 31*DAY, 'a', photo('again'), photo('again'), photo('second'))
        self.send(JAN + 60*DAY, 'b', photo('second'), photo('again'))
        self.send(JAN + 91*DAY, 'a', photo('unshown'), photo('unshown'), photo('third'))
        ctx = self.book('again', 'second', 'third')
        page = blocks(ctx.chapters['A08'])
        a, b, c = (x['entry'] for x in ctx.museum)
        self.assertEqual([(x['key'], x['entry']) for x in page['champions']],
                         [('01', a), ('02', a), ('03', b), ('03', a)])
        self.assertEqual([(x['key'], x['entry']) for x in page['wall']], [('01', a), ('02', b), ('04', c)])
        self.assertEqual(page['wall'][1]['note'], '当月第 2 名')
        self.assertEqual(page['wall'][2]['note'], '当月第 2 名')
        self.assertTrue(all('月度精选' in x['tags'] for x in ctx.museum))

    def test_cabinet_ranks_include_hidden_leader_and_hidden_tie(self):
        self.send(JAN, 'a', photo('hidden'), photo('a'), photo('b'), photo('c'), photo('d'))
        self.send(JAN, 'a', *[photo('unshown')] * 3)
        self.send(JAN + DAY, 'b', photo('hidden'))
        self.send(JAN + DAY, 'a', photo('a'))
        self.send(JAN + 2*DAY, 'c', photo('hidden'))
        self.send(JAN + 2*DAY, 'a', photo('a'))
        self.send(JAN + 3*DAY, 'b', photo('b'), photo('b'), photo('c'))
        self.send(JAN + 5*DAY, 'd', photo('hidden'), photo('hidden'))
        ctx = self.book('a', 'b', 'c', 'd')
        page = blocks(ctx.chapters['A08'])
        a, b, c, d = (item['entry'] for item in ctx.museum)
        expected = {
            'uses': [(a, '2'), (b, '2'), (c, '5'), (d, '6')],
            'people': [(b, '2'), (c, '2'), (a, '4'), (d, '4')],
            'days': [(a, '2'), (b, '3'), (c, '3'), (d, '5')],
            'span': [(b, '2'), (c, '2'), (a, '4'), (d, '5')],
        }
        for order, ranks in expected.items():
            self.assertEqual([(item['entry'], item.get('key')) for item in page[order]], ranks)
        self.assertFalse(any(item.get('key') or item.get('value') for item in ctx.museum))
        self.assertNotRegex(json.dumps([ctx.chapters, ctx.entries, ctx.museum]), 'hidden|unshown')

    def test_ecology_formats_only_after_exact_comparison_on_python_311(self):
        n = 2**60
        counts = {'a': Counter(x=n, y=n), 'b': Counter(x=n+1, y=n-1)}
        ctx = BookContext(names={'a': '甲', 'b': '乙'})
        # Python 3.11 的 Fraction 没有百分比格式化；两个占比转浮点后都为 0.5。
        with patch.object(Fraction, '__format__', object.__format__):
            _ecology(ctx, counts, {}, {}, {'a': 'm1', 'b': 'm2'})
        winner = next(r for r in ctx.candidates.values() if r['title'].endswith('专一收藏家'))
        self.assertIn('50.0%，乙', winner['text'])
        self.assertEqual(winner['basis'], {'b': str(Fraction(n+1, 2*n))})

    def test_one_use_is_not_a_preference_and_hidden_top_does_not_move_award(self):
        self.send(JAN, 'a', photo('first'), photo('first'))
        self.send(JAN, 'b', photo('second'))
        ctx = self.book('second')
        self.assertFalse(ctx.museum[0].get('value'))
        self.assertFalse(blocks(ctx.chapters['A08'])['champions'])
        for uid in ('a', 'b'):
            mine = blocks(ctx.people[uid]['B08'])
            self.assertNotIn('favorite', mine)
            self.assertIn('group', mine)
        ctx = self.book('first', 'second')
        self.assertEqual(ctx.museum[0]['value'], '镇馆之宝')
        self.assertEqual(blocks(ctx.people['b']['B08'])['stats'][1]['value'], '1 次')

    def test_ecology_reuses_only_identical_confirmed_individual_awards(self):
        self.send(JAN, 'a', photo('first'), photo('first'))
        self.send(JAN + DAY, 'b', photo('first'))
        names = {'a': '同名', 'b': '同名'}
        denied = set()
        draft = self.book('first', names=names)
        awards_book.build(draft)
        keys = {v['title'].split(' · ')[0]: k for k, v in draft.candidates.items()}
        approved = {keys['R15'], keys['R16'], keys['R17']}
        signatures = {k: fingerprint(draft.candidates[k]) for k in approved}

        def people():
            ctx = BookContext(rows=self.rows, approved={'excerpt': approved}, signatures=signatures,
                              names=names, denied=denied)
            build(ctx)
            awards_book.build(ctx)
            build_people(ctx)
            return {it['label']: it['tags'] for it in blocks(ctx.chapters['A08']).get('ecology', [])}

        self.assertEqual(people(), {'收藏家': ['同名', '同名'], '供应商': ['同名'], '批发商': ['同名']})
        denied.update(k for k, v in draft.candidates.items() if v['title'] == '馆内人物 · 供应商')
        self.assertNotIn('供应商', people())
        signatures[keys['R16']] = 'outdated'
        self.assertEqual(people(), {'收藏家': ['同名', '同名']})
        for uid in ('c', 'd'):
            names[uid] = '同名'
            self.send(JAN + 2*DAY, uid, photo('first'))
        group = self.book('first', names=names)
        awards_book.build(group)
        signatures[keys['R15']] = fingerprint(group.candidates[keys['R15']])
        self.assertFalse(people())

    def test_hall_evidence_at_time_boundaries_and_bot_break(self):
        self.send(JAN, 'a', *([photo('flash')]*4), photo('old'))
        self.send(JAN + 30*DAY, 'b', photo('old'))
        self.send(JAN + 37*DAY, 'a', photo('flash'))
        self.send(OCT, 'a', photo('new'), photo('late'))
        self.send(OCT + 1, 'b', photo('new'), photo('late'))
        self.send(OCT + 7*DAY - 1, 'c', photo('new'))
        self.send(OCT + 7*DAY, 'c', photo('late'))
        ctx = self.book('flash', 'old', 'new', 'late', facts={'image_repeat_rounds': {'new': 2}})
        self.assertEqual(len(blocks(ctx.chapters['A08'])['halls']), 10)
        flash, old, new, late = (v['tags'] for v in ctx.museum)
        self.assertTrue({'昙花一现', '私人收藏'} <= set(flash))
        self.assertIn('考古发现', old)
        self.assertTrue({'年度新品', '复读现场'} <= set(new))
        self.assertNotIn('年度新品', late)
        self.send(JAN + 2*DAY, 'bot', gap=True, bot=True)
        ctx = self.book('flash', 'old')
        self.assertIn('昙花一现', ctx.museum[0]['tags'])
        self.assertIn('考古发现', ctx.museum[1]['tags'])

    def test_incomplete_or_interrupted_quiet_window_is_not_a_disappearance(self):
        self.send(JAN, 'a', *([photo('flash')]*5))
        self.send(JAN + 37*DAY - 2, 'b')
        self.assertNotIn('昙花一现', self.book('flash').museum[0]['tags'])
        self.send(JAN + 37*DAY - 1, 'b', photo('flash'))
        self.assertNotIn('昙花一现', self.book('flash').museum[0]['tags'])

    def test_approved_named_history_ecology_and_personal_boundaries(self):
        self.send(JAN, 'a', *([photo('first')]*19), dict(type='face', id='14', label='[微笑]'))
        self.send(JAN + DAY, 'b', photo('first'))
        self.send(JAN + 2*DAY, 'a', photo('second'))
        self.send(JAN + 31*DAY, 'a', photo('first'))
        self.send(JAN + 32*DAY, 'c', dict(type='face', id='15'))
        options = dict(names={'a': '甲同学', 'b': '乙同学'}, facts={'sticker_repeats': {'b': 3}})
        ctx = self.book('first', 'second', **options)
        self.assertNotIn('甲同学', json.dumps([ctx.chapters, ctx.entries], ensure_ascii=False))
        auth = dict(approved={'excerpt': set(ctx.candidates)}, signatures={k:fingerprint(v) for k,v in ctx.candidates.items()})
        ctx = self.book('first', 'second', **options, **auth)
        history = blocks(ctx.entries[ctx.museum[0]['entry']])['history']
        self.assertEqual([i['label'] for i in history], ['甲同学', '乙同学'])
        roles = blocks(ctx.chapters['A08'])['ecology']
        self.assertEqual(len(roles), 6)
        self.assertFalse(next(b for b in ctx.chapters['A08']['blocks'] if b['key'] == 'ecology').get('note'))
        self.assertEqual([r['value'] for r in roles], ['2 种', '1 种', '21 次', '95.2%', '2 种', '3 轮'])
        self.assertEqual(roles[-1]['tags'], ['乙同学'])
        mine = blocks(ctx.people['a']['B08'])
        self.assertEqual([m['value'] for m in mine['stats']], ['2 种', '21 次', '1 种', '1 次', '31 天'])
        self.assertEqual(mine['faces'][0]['label'], '[微笑]')
        self.assertEqual(len(mine['collection']), 2)
        self.assertEqual([m['value'] for m in mine['months']], ['1 月 · 19 次', '2 月 · 1 次'])
        self.assertEqual(mine['adopted'][0]['entry'], mine['favorite'][0]['entry'])
        self.assertEqual(ctx.people['']['B08']['lead'], '群体视角')
        self.assertNotIn('stats', blocks(ctx.people['']['B08']))
        self.assertIn('stats', blocks(ctx.people['c']['B08']))
        for uid in ('', 'c'):
            fallback = blocks(ctx.people[uid]['B08'])
            self.assertIn('group', fallback)
            self.assertNotIn('favorite', fallback)
        self.send(JAN + 36*DAY, 'b', photo('first'))
        changed = self.book('first', 'second', **options, **auth)
        self.assertNotIn('甲同学', json.dumps(changed.entries[changed.museum[0]['entry']], ensure_ascii=False))
        self.assertIn('甲同学', json.dumps(changed.entries[changed.museum[1]['entry']], ensure_ascii=False))

    def test_no_truncation_or_sample_filler_and_strict_contracts(self):
        empty = self.book()
        self.assertFalse(empty.museum)
        self.assertFalse(blocks(empty.chapters['A08'])['wall'])
        keys = [f'key-{i}' for i in range(241)]
        for i, key in enumerate(keys):
            self.send(JAN+i, 'a', photo(key))
        ctx = self.book(*keys)
        self.assertEqual(len(ctx.museum), 241)
        self.assertEqual(len(ctx.entries), 241)
        for order in ('uses', 'people', 'days', 'span'):
            top = blocks(ctx.chapters['A08'])[order]
            self.assertEqual([it['key'] for it in top], ['1'] * 6)
            self.assertEqual([it['entry'] for it in top], [it['entry'] for it in ctx.museum[:6]])
        self.assertTrue(all(item['value'] == '镇馆之宝' for item in ctx.museum))
        self.assertEqual(len(blocks(ctx.chapters['A08'])['champions']), 241)
        self.assertEqual([row['label'] for row in ctx.museum[10*24:]], ['藏品 0241'])
        for row in ctx.museum:
            Item.model_validate(row)
        for chapter in [ctx.chapters['A08'], *ctx.entries.values(), ctx.people['a']['B08'], ctx.people['']['B08']]:
            ChapterContent.model_validate(chapter)
