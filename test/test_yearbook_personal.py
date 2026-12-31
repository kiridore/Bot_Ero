"""ON-05 · 个人分片由合成的清洗记录生成，不依赖登录、真实头像或工作台。"""
import json
import unittest
from datetime import datetime

from core.yearbook_format import MEDIA, REPORT, TEMPLATES
from scripts.prepare_yearbook import CN
from scripts.yearbook import awards_book, bot_book, language_book, museum_book, personal_book
from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.edition_context import BookContext
from webapp.yearbook.edition_models import PersonalContent


ACTIVE, SINGLE, PHOTO, BOT = '550001', '550002', '550003', '550004'


def _row(mid, uid, when, *parts) -> dict:
    ms = int(datetime.fromisoformat('2026-' + when).replace(tzinfo=CN).timestamp() * 1000)
    return dict(id=mid, sender=uid, bot=uid == BOT, ms=ms, break_before=False,
                parts=[dict(type='text', text=p) if isinstance(p, str) else p for p in parts])


def _values(page):
    return {item['label']: item['value'] for b in page['blocks'] for item in b['items'] if 'value' in item}


class PersonalBookTest(unittest.TestCase):
    def test_four_reports_from_cleaned_members_not_replay_authors(self):
        photo = dict(type='image', key='private-file', subtype='photo')
        sticker = dict(type='image', key='private-stamp', subtype='sticker')
        rows = [_row('single', SINGLE, '01-01 00:03:02', '一次路过'),
                _row('photo1', PHOTO, '04-01 01:13', photo, sticker),
                _row('photo2', PHOTO, '04-01 06:17', photo),
                _row('robot', BOT, '04-01 23:59', '小埃的文字')]
        for i in range(30):
            rows.append(_row(f'active-{i}', ACTIVE, f'05-{i+1:02} 06:00', '你好🌅', sticker, dict(type='face', id='12')))
        ctx = BookContext(rows=rows, names={uid:'同名' for uid in (ACTIVE, PHOTO, SINGLE)},
                          media={'private-stamp': MEDIA + '1' * 32}, thumbs={'private-stamp': MEDIA + '2' * 32},
                          animated={'private-stamp'}, clips={'photo1':'a' * 32}, approved={'excerpt': {'image:private-stamp'}})
        for domain in (language_book, museum_book, bot_book, awards_book):
            domain.build(ctx)
        imported = {uid:dict(pages) for uid, pages in ctx.people.items()}
        personal_book.build(ctx)
        self.assertEqual(set(ctx.people), {ACTIVE, SINGLE, PHOTO, ''})
        for uid, pages in ctx.people.items():
            self.assertEqual(sorted(pages), list(REPORT))
            for key in ('B06', 'B07', 'B08', 'B11'):
                self.assertIs(pages[key], imported[uid][key])
            profile = PersonalContent(nickname=ctx.names.get(uid, ''), avatar='', titles=[],
                                      templates=list(TEMPLATES), pages=[pages[key] for key in REPORT])
            self.assertNotRegex(profile.model_dump_json(), 'private-|55000[1-4]|photo1|active-|一次路过|小埃的文字|最佳搭档|亲密度')
        guest = ctx.people['']
        for key in ('B02', 'B03', 'B04', 'B05', 'B09', 'B10', 'B12'):
            self.assertIn('群体视角', guest[key]['lead'])
        self.assertEqual(guest['B05']['title'], '群里最热闹的一天')
        self.assertEqual(guest['B10']['lead'], '群体视角')
        self.assertEqual(guest['B14']['blocks'], [])
        self.assertIn('33 条', guest['B02']['lead'])
        only = ctx.people[SINGLE]
        self.assertEqual(len(only['B12']['blocks'][0]['items']), 1)
        self.assertIn('唯一', only['B12']['blocks'][0]['items'][0]['label'])
        self.assertIn('00:03:02', only['B04']['lead'])
        self.assertEqual(only['B10']['blocks'][0]['title'], '发言最多的一天')
        self.assertFalse(only['B12']['lead'])
        pics = ctx.people[PHOTO]
        self.assertEqual(_values(pics['B02'])['图片'], '3 张')
        self.assertEqual(_values(pics['B02'])['其中贴图'], '1 张')
        self.assertEqual(_values(pics['B02'])['表情包'], '1 次')
        self.assertEqual(_values(pics['B02'])['文字'], '0 字')
        self.assertEqual(pics['B04']['blocks'][1]['key'], 'times')
        day = pics['B05']['blocks'][0]['items']
        self.assertEqual(sum(next(i['values'] for i in day if 'values' in i)), 2)
        self.assertEqual([i['clip'] for i in day if 'clip' in i], ['a' * 32])
        images = [i for i in day if 'image' in i]
        self.assertEqual([(i['image'], i['thumb'], i['tags']) for i in images], [(MEDIA + '1'*32, MEDIA + '2'*32, ['动图'])])
        active = ctx.people[ACTIVE]
        self.assertIn('30 条', active['B02']['lead'])
        self.assertEqual(_values(active['B02'])['估算阅读时长'], '90 秒')
        self.assertEqual(_values(active['B02'])['估算书页'], '1 页')
        self.assertEqual(_values(active['B02'])['QQ 表情'], '30 次')
        self.assertEqual([item['value'] for item in active['B14']['blocks'][0]['items']], ['30', '30', '90', '30'])
        self.assertIn('30 天', active['B13']['lead'])
        self.assertNotIn('推荐给你', str(active['B13']))
        self.assertNotIn('称号', str(guest['B13']))
        self.assertNotIn('titles', ctx.facts)
        self.assertNotIn('clip', active['B10']['blocks'][0]['items'][0])

    def test_calendar_clock_boundaries_ties_and_partial_december(self):
        rows = [_row(f'm{i}-{j}', ACTIVE, f'12-{day} {time}', '记录')
                for i, day in enumerate((26, 27, 29))
                for j, time in enumerate(('05:59:59', '06:00', '08:59:59', '09:00'))]
        ctx = BookContext(rows=rows, stats=dict(start_ms=rows[0]['ms'], cutoff_ms=rows[-1]['ms']))
        personal_book.build(ctx)
        pages = ctx.people[ACTIVE]
        calendar = pages['B03']['blocks'][0]['items'][0]['values']
        self.assertEqual(len(calendar), 365)
        self.assertEqual(calendar[-7:], [None, 4, 4, 0, 4, None, None])
        self.assertEqual(_values(pages['B03'])['最长连续活跃'], '2 天')
        self.assertEqual(_values(pages['B03'])['发言最多的星期'], '星期六、星期日、星期二')
        clock = _values(pages['B04'])
        self.assertEqual(clock['凌晨 · 00:00 至 05:59'], '3 天')
        self.assertEqual(clock['清晨 · 06:00 至 08:59'], '3 天')
        self.assertEqual(clock['工作日 · 周一至周五'], '4 条')
        self.assertEqual(clock['周末 · 周六、周日'], '8 条')
        self.assertEqual(clock['发言最多的小时段'], '05 时、06 时、08 时、09 时')
        self.assertEqual([b['title'] for b in pages['B05']['blocks'] if b['key'] == 'day'],
                         ['12 月 26 日', '12 月 27 日', '12 月 29 日'])
        self.assertEqual(_values(pages['B05'])['占全年发言'], '33.33%')
        self.assertEqual(_values(pages['B12'])['截至统计日的最后一次发言'], '12 月 29 日 09:00:00')
        for subset in (rows[:9], rows[:4]*3):
            tiny = BookContext(rows=sorted(subset, key=lambda r: r['ms']))
            personal_book.build(tiny)
            self.assertNotIn('发言最多的星期', _values(tiny.people[ACTIVE]['B03']))
            self.assertNotIn('发言最多的小时段', _values(tiny.people[ACTIVE]['B04']))

    def test_excerpts_need_own_approval_and_keep_actual_times(self):
        rows = [_row('first', ACTIVE, '02-10 01:12', '往日指令'),
                _row('private', ACTIVE, '02-12 02:13', 'https://example.invalid/'),
                _row('spoken', ACTIVE, '03-01 12:11', '春天来了'),
                _row('end', ACTIVE, '11-23 22:00', '/打卡')]
        version = dict(verified=True, evidence='synthetic', version='1', group='sample', from_ms=rows[0]['ms'],
                       functions=[dict(category='其他', name='举例', aliases=['往日指令'])])
        ctx = BookContext(rows=rows, clips={'spoken':'c'*32}, sources=dict(group='sample', bot=dict(versions=[version])))
        personal_book.build(ctx)
        self.assertEqual([c['text'] for c in ctx.candidates.values()], ['春天来了'])
        key, = ctx.candidates
        ctx.signatures[key] = fingerprint(ctx.candidates[key])
        ctx.approved['share'].add(key)
        personal_book.build(ctx)
        self.assertNotIn('春天来了', json.dumps(ctx.people, ensure_ascii=False))
        ctx.approved['excerpt'].add(key)
        personal_book.build(ctx)
        items = ctx.people[ACTIVE]['B12']['blocks'][0]['items']
        self.assertEqual([i['value'] for i in items], ['02 月 10 日 01:12:00', '03 月 01 日 12:11:00', '11 月 23 日 22:00:00'])
        self.assertEqual(items[1]['note'], '春天来了')
        self.assertIn('另选', items[1]['label'])
        self.assertNotIn('春天来了', json.dumps(ctx.people[''], ensure_ascii=False))
        rows[2]['parts'][0]['text'] = '内容变了'
        ctx.candidates.clear()
        personal_book.build(ctx)
        self.assertNotIn('内容变了', json.dumps(ctx.people, ensure_ascii=False))

    def test_verifiable_replies_and_distinct_participation_only(self):
        def reply(mid):
            return dict(type='reply', id=mid)

        rows = [_row('a', ACTIVE, '03-01 01:00', '开始'), _row('b', BOT, '03-01 01:01', reply('a')),
                _row('c', SINGLE, '03-01 01:02', reply('a'), reply('a')),
                _row('d', ACTIVE, '03-01 01:03', reply('a'), reply('b'), reply('missing')),
                _row('e', ACTIVE, '03-01 02:00', reply('c')), _row('f', ACTIVE, '03-02 03:01', dict(type='face', id='1')),
                _row('g', ACTIVE, '03-03 07:15', dict(type='image', key='x')),
                _row('h', ACTIVE, '03-04 12:15', '甲'), _row('i', ACTIVE, '03-05 18:15', '乙')]
        ctx = BookContext(rows=rows, clips={row['id']:f'{i:032x}' for i, row in enumerate(rows)},
                          names={SINGLE:'不会出现的名字'}, facts=dict(repeats={ACTIVE:3}, sticker_repeats={ACTIVE:2},
                          sticker_counts={ACTIVE:{'x':2}, SINGLE:{'x':1}}, adoptions={ACTIVE:1}))
        ctx.clips['d'] = ctx.clips['a']
        personal_book.build(ctx)
        pages = ctx.people[ACTIVE]
        self.assertEqual(_values(pages['B09']), {'回复群友':'1 次', '收到群友回复':'1 次', '文字集体复读':'3 轮',
                         '图片集体复读':'2 轮', '首用后被采用':'1 种', '共同用过的表情包':'1 种'})
        self.assertNotIn('不会出现的名字', json.dumps(pages, ensure_ascii=False))
        moments = pages['B10']['blocks'][0]['items']
        self.assertEqual([item['clip'] for item in moments], [ctx.clips[mid] for mid in 'aefghi'])
        self.assertEqual([item['label'] for item in moments], [
            '年内首次发言', '发言最多的一天', '表情传意', '一张图片', '午后的片刻', '截至统计日的最后一次发言'])

    def test_moments_keep_all_visible_personal_clips_even_when_months_and_themes_repeat(self):
        rows = [_row(f'm{month}', ACTIVE, f'{month:02}-01 00:01', '同一时刻') for month in range(1, 13)]
        rows.extend([_row('again', ACTIVE, '12-01 00:02', '同段'),
                     _row('hidden', ACTIVE, '12-01 00:03', '已隐去'),
                     _row('unselected', ACTIVE, '12-01 00:04', '未选入'),
                     _row('other', SINGLE, '12-01 00:05', '同名群友')])
        clips = {f'm{month}': f'{month:032x}' for month in range(1, 13)}
        ctx = BookContext(rows=rows, names={ACTIVE:'同名', SINGLE:'同名'}, hidden_quotes={'hidden'},
                          clips={**clips, 'again':clips['m12'], 'hidden':'a'*32, 'other':'b'*32},
                          other_clips={'m12':['c'*32], 'again':['c'*32]})
        personal_book.build(ctx)
        moments = ctx.people[ACTIVE]['B10']['blocks'][0]['items']
        self.assertEqual([item['clip'] for item in moments], [*clips.values(), 'c'*32])
        self.assertEqual([item['key'] for item in moments], [f'{m:02}' for m in range(1, 13)] + ['12'])
        self.assertEqual(moments[-1]['value'], '12 月 01 日 00:01:00')
        self.assertEqual([item['clip'] for item in ctx.people[SINGLE]['B10']['blocks'][0]['items']], ['b'*32])
        guest = ctx.people['']['B10']
        self.assertEqual(guest['lead'], '群体视角')
        self.assertEqual(_values(guest), {'12 月 1 日':'5 条'})
        self.assertNotIn('clip', guest['blocks'][0]['items'][0])

    def test_moment_themes_require_visible_evidence_in_the_same_clip(self):
        rows = [_row('first', ACTIVE, '03-01 05:00', '开始'), _row('a', SINGLE, '03-01 06:00', '点题'),
                _row('b', ACTIVE, '03-01 06:01', dict(type='reply', id='a'), '接上'),
                _row('c', ACTIVE, '03-01 06:02', dict(type='image', key='withdrawn'), '文字仍可见')]
        ctx = BookContext(rows=rows, clips={'a':'a'*32, 'b':'b'*32, 'c':'c'*32},
                          other_clips={'a':['b'*32]}, denied={'image:withdrawn'})
        personal_book.build(ctx)
        moments = ctx.people[ACTIVE]['B10']['blocks'][0]['items']
        self.assertEqual([i['label'] for i in moments], ['接上一句话', '发言最多的一天'])
