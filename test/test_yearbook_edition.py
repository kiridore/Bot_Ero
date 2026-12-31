"""ON-01：合成同源清洗集，逐项检查群体年鉴、时间边界和对外投影。"""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from scripts.prepare_yearbook import CN, local
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.facts import build_facts
from scripts.yearbook.group_book import build
from webapp.yearbook.edition_models import ChapterContent


def _ms(when):
    return int(datetime.fromisoformat('2026-' + when).replace(tzinfo=CN).timestamp() * 1000)


def _blocks(ctx, chapter, scope='members'):
    prefix = scope + '-'
    return {b['key'][len(prefix):]: b['items'] for b in ctx.chapters[chapter]['blocks'] if b['key'].startswith(prefix)}


class GroupBookTest(unittest.TestCase):
    def setUp(self):
        self.rows = []

    def say(self, when, uid='reader-alpha', text='一', *, images=0, refs=(), gap=False):
        parts = [dict(type='reply', id=key) for key in refs]
        if text:
            parts.append(dict(type='text', text=text))
        parts.extend([dict(type='image', key='hidden-image', subtype='photo')] * images)
        row = dict(id=f'message-private-{len(self.rows)}', sender=uid, bot=uid == 'machine',
                   ms=_ms(when) if isinstance(when, str) else when, break_before=gap or not self.rows, parts=parts)
        self.rows.append(row)
        return row['id']

    def book(self, *, stats=None, **kwargs):
        ctx = BookContext(rows=self.rows, stats=stats or {}, **kwargs)
        build(ctx)
        self.assertEqual(list(ctx.chapters), ['A01', 'A02', 'A03', 'A04'])
        for chapter in ctx.chapters.values():
            ChapterContent.model_validate(chapter)
        return ctx

    def test_four_scenes_elements_commands_approved_links_and_private_ids(self):
        first = self.say('01-01 00:00', text='合成私有文字🦊', images=2)
        self.say('01-01 00:01', 'reader-beta', '/打卡')
        self.say('01-01 00:02', 'machine', '已收到')
        clip = 'a' * 32
        ctx = self.book(clips={first: clip}, names={'reader-alpha': '同名', 'reader-beta': '同名', 'machine': '小埃'})
        for scope, expected in [('members', 2), ('everyone', 3)]:
            scenes = _blocks(ctx, 'A01', scope)
            self.assertEqual(len(scenes), 4)
            self.assertEqual(scenes['volume'][0]['values'], [expected, expected, 1])
            self.assertEqual(scenes['reading'][0]['values'], [3 * expected])
            self.assertEqual(scenes['books'][0]['values'], [1, 1, 10 if expected == 2 else 13])
            self.assertEqual(next(x for x in scenes['mix'] if x['label'] == '图片')['value'], '2')
            self.assertEqual(sum(int(x['value']) for x in scenes['mix'] if x['key'] == 'messages'), expected)
            people = _blocks(ctx, 'A02', scope)['people']
            self.assertEqual(len({p['label'] for p in people}), expected)
            self.assertEqual(sum(sum(p['values']) for p in people), expected)
            self.assertEqual(_blocks(ctx, 'A04', scope)['longest_text'][0]['values'][0], 7)
        self.assertIn('指令也算在内。', str(ctx.chapters['A01']))
        self.assertIn('按每条读 3 秒估算', str(ctx.chapters['A01']))
        self.assertIn('按每页 500 字、每册 300 页估算', str(ctx.chapters['A01']))
        body = json.dumps(ctx.chapters, ensure_ascii=False)
        self.assertIn(clip, body)
        for private in ('message-private-', '合成私有文字', 'reader-alpha', 'hidden-image', '/打卡'):
            self.assertNotIn(private, body)

    def test_group_book_recomputes_days_nights_and_windows_despite_p0_breaks(self):
        start = _ms('02-01 21:58')
        self.say(start)
        self.say(start + 120000, 'machine', gap=True)
        self.say(start + 180000)
        self.say('02-02 11:00', gap=True)
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            audit = dict(first=local(start).isoformat(), last=local(self.rows[-1]['ms']).isoformat(), kept=4, bot=1)
            (run / 'audit.json').write_text(json.dumps(audit), encoding='utf8')
            (run / 'messages.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in self.rows), encoding='utf8')
            (run / 'media.jsonl').write_bytes(b'')
            stats = build_facts(run)
            self.assertEqual(stats['quiet']['valid_nights'], 0)
            ctx = self.book(stats=stats)
        self.assertEqual(ctx.chapters, self.book().chapters)
        for scope, peak in [('members', 2), ('everyone', 3)]:
            clock = _blocks(ctx, 'A03', scope)
            self.assertEqual(clock['quiet'][0]['values'], [1, 46740000, 46740000])
            self.assertEqual(sum(clock['open'][0]['values']), 2)
            self.assertEqual(sum(clock['hours'][0]['values']), ctx.stats[scope]['messages'])
            self.assertEqual([sum(day['values'][i] for day in clock['week']) for i in range(24)], clock['hours'][0]['values'])
            records = _blocks(ctx, 'A04', scope)
            self.assertEqual(records['quietest'][0]['label'], '2026-02-02')
            self.assertEqual(records['continuous_ms'][0]['values'][0], 180000)
            self.assertEqual(records['silence_ms'][0]['values'][0], 46740000)
            for window in ('ten', 'hour'):
                self.assertEqual(records[window][0]['values'][0], peak)
        for word in ('断点', '部分覆盖', '完整日'):
            self.assertNotIn(word, str(ctx.chapters))

    def test_twelve_records_and_window_edges(self):
        t = _ms('03-20 00:00')
        first = self.say(t, text='最长的文字发言', images=3)
        inside = self.say(t + 59999, 'reader-beta', refs=[first, first], gap=True)
        self.say(t + 60000, refs=[first])
        self.say(t + 360000, text='/未验证的长指令不能计入', gap=True)
        self.say(t + 600000)
        self.say(t + 900001)
        self.say(t + 3600000, refs=[first])
        self.say('03-21 23:59:59.999', gap=True)
        ctx = self.book(clips={inside: 'b' * 32})
        records = _blocks(ctx, 'A04')
        expected = {'busiest': 7, 'minute': 2, 'ten': 4, 'hour': 6, 'continuous_ms': 600000,
                    'silence_ms': 169199999, 'most_speakers': 2, 'images': 3, 'replies': 3,
                    'longest_text': 7, 'reply_ms': 3600000, 'quietest': 1}
        self.assertEqual(set(records), set(expected))
        for key, value in expected.items():
            self.assertEqual(records[key][0]['values'][0], value, key)
        self.assertEqual(records['hour'][0]['clip'], 'b' * 32)
        self.assertEqual(len(records['minute']), 2)
        self.assertEqual(records['minute'][0]['values'][1], 1)
        self.assertEqual(records['hour'][-1]['note'], '')
        self.assertEqual(ctx.facts['group_records']['members']['replies']['anchors'], [[first]])
        rules = {block['key']: block['note'] for block in ctx.chapters['A04']['blocks']}
        self.assertIn('刚好满 60 秒时发的就不算了。最晚算到统计截止时。', rules['members-minute'])
        self.assertIn('相邻两条间隔不超过 5 分钟', rules['members-continuous_ms'])
        self.assertIn('不计小埃的消息、指令和疑似指令', rules['everyone-longest_text'])

    def test_same_second_retained_reference_across_break_and_bot_parent(self):
        t = _ms('05-03 00:00')
        parent = self.say(t)
        self.say(t + 999, refs=[parent], gap=True)
        bot = self.say(t + 1500, 'machine')
        self.say(t + 9000, refs=[bot, 'gone'])
        ctx = self.book()
        self.assertEqual(_blocks(ctx, 'A04')['reply_ms'][0]['note'], '同秒')
        self.assertEqual(_blocks(ctx, 'A04', 'everyone')['reply_ms'][0]['values'][0], 7500)
        self.assertEqual(len(_blocks(ctx, 'A04', 'everyone')['replies']), 2)

    def test_cutoff_includes_last_day_but_not_later_days_and_density_packing(self):
        self.say('12-26 00:00')
        self.say('12-26 00:09:59.999')
        self.say('12-26 00:10')
        self.say('12-26 00:10:30')
        self.say('12-29 17:26:34', 'machine')
        ctx = self.book()
        pulse = _blocks(ctx, 'A02')
        self.assertEqual(pulse['summary'][0]['values'], [4, 4, 1])
        self.assertEqual(pulse['months'][0]['values'], [4, 1, 1, 4, None, 4])
        self.assertEqual(pulse['days'][-1]['label'], '2026-12-29')
        self.assertFalse(pulse['days'][-1].get('tags'))
        self.assertEqual(pulse['density'], [dict(label='2026-12-26', values=[1, -8, 1, 2])])
        self.assertEqual(_blocks(ctx, 'A02', 'everyone')['bot-density'], [dict(label='2026-12-29', values=[-1046, 1])])
        self.assertEqual(pulse['intervals'][-1]['values'], [0, 62794000])
        self.assertEqual([d['label'] for d in _blocks(ctx, 'A04')['quietest']], ['2026-12-27', '2026-12-28', '2026-12-29'])
        self.assertEqual([d['label'] for d in _blocks(ctx, 'A04', 'everyone')['quietest']], ['2026-12-27', '2026-12-28'])
        self.assertEqual(_blocks(ctx, 'A03', 'everyone')['open'][0]['values'][17], 1)
        self.assertEqual(_blocks(ctx, 'A03')['quiet'][0]['values'], [3, 46800000, 46800000])
        self.assertEqual(ctx.chapters['A02']['note'], '北京时间 2026-12-26 00:00:00 至 2026-12-29 17:26:34')
        self.assertEqual(str(ctx.chapters['A02']).count('17:26:34'), 1)

    def test_december_uses_actual_dates_and_previous_month_without_extending_night(self):
        self.say('11-30 22:00')
        self.say('12-01 11:00', gap=True)
        self.say('12-29 23:30', gap=True)
        ctx = self.book()
        pulse = _blocks(ctx, 'A02')
        self.assertEqual(pulse['summary'][0]['values'], [3, 30, 1])
        self.assertEqual(pulse['months'][-1]['values'], [2, 2 / 29, 1, 2, 100, 29])
        self.assertEqual(_blocks(ctx, 'A03')['quiet'][0]['values'], [29, 46800000, 46800000])
        self.assertTrue(all(len(i['values']) == 2 for i in pulse['intervals']))

    def test_monthly_ties_mean_people_and_delta(self):
        for when in ('01-01 00:00', '02-01 00:00', '02-02 00:00', '03-01 00:00'):
            self.say(when)
        self.say('03-31 23:59:59.999', 'reader-beta')
        self.say('04-01 12:00')
        ctx = self.book()
        months = _blocks(ctx, 'A02')['months']
        self.assertEqual([m['values'][4] for m in months], [None, 100, 0, -50])
        self.assertEqual([m['values'][3] for m in months], [1, 2, 1, 1])
        self.assertEqual([m['label'] for m in months if 'peak0' in m['tags']], ['2026-02', '2026-03'])
        self.assertEqual([m['label'] for m in months if 'peak2' in m['tags']], ['2026-03'])
        self.assertEqual(months[1]['values'][1], 2 / 28)
        self.assertEqual(months[-1]['values'][1], 1)

    def test_month_missing_or_zero_base_has_no_growth_rate(self):
        self.say('01-18 00:00')
        self.say('02-15 00:00')
        self.say('04-30 23:59:59.999')
        months = _blocks(self.book(), 'A02')['months']
        self.assertEqual([m['values'][4] for m in months], [None, 0, -100, None])
        self.assertIsNone(months[2]['values'][3])
        self.assertIn('peak4', months[1]['tags'])

    def test_day_and_night_switch_bot_and_clip_sources_together(self):
        self.say('10-05 00:00')
        bot = self.say('10-06 00:00', 'machine')
        self.say('10-06 10:00')
        self.say('10-06 23:59:59.999')
        ctx = self.book(clips={bot: 'c' * 32})
        self.assertFalse(_blocks(ctx, 'A02')['clips'])
        self.assertEqual(_blocks(ctx, 'A02', 'everyone')['clips'][0]['clip'], 'c' * 32)
        self.assertEqual(_blocks(ctx, 'A03')['open'][0]['values'][10], 1)
        self.assertEqual(_blocks(ctx, 'A03', 'everyone')['open'][0]['values'][0], 2)
        self.assertEqual(_blocks(ctx, 'A03')['quiet'][0]['values'], [1, 43200000, 43200000])
        self.assertEqual(_blocks(ctx, 'A03', 'everyone')['quiet'][0]['values'], [1, 36000000, 36000000])

    def test_effective_text_agrees_across_a04_b06_and_awards(self):
        from scripts.yearbook import awards_book, language_book

        version = dict(verified=True, evidence='合成', version='1', group='fake', from_ms=_ms('06-01 00:00'),
                       functions=[dict(category='工具', name='合成', aliases=['合成旧指令'])])
        link = 'https://resource.invalid/a/' + 'q' * 150
        lines = [link, '春天', 'ｈｔｔｐｓ：／／ａｂｃ．ｃｏｍ', '合成旧指令 参数不作语料', '夏 天']
        for line in lines:
            self.say('06-02 09:00', text=line)
        self.say('06-02 09:00', text='合成旧指令', images=1)
        self.rows[-1]['parts'].append(dict(type='text', text='参数'))
        mixed = f'今天 {link} 开花了。'
        anchor = self.say('06-02 09:01', text=mixed)
        ctx = self.book(sources=dict(group='fake', bot=dict(versions=[version])))
        language_book.build(ctx)
        awards_book.build(ctx)
        self.assertEqual(_blocks(ctx, 'A01')['books'][0]['values'][-1], sum(map(len, lines + ['合成旧指令参数', mixed])))
        for scope in ('members', 'everyone'):
            record = ctx.facts['group_records'][scope]['longest_text']
            self.assertEqual([record['value'], record['samples'], record['anchors']], [6, 3, [[anchor]]])
        lengths = ctx.people['reader-alpha']['B06']['blocks'][0]['items']
        self.assertEqual([item['value'] for item in lengths[:2]], ['3.7 字', '6 字'])
        self.assertEqual(ctx.facts['awards']['R08']['value'], 11)
        self.assertFalse(ctx.facts['awards']['R09']['sample'])
        self.assertNotIn('今天 开花了。', str(ctx.candidates))

    def test_opening_requires_three_other_speakers_even_across_break(self):
        t = _ms('05-02 00:00')
        self.say(t)
        for base, delay in [(t + 1800000, 300000), (t + 5000000, 300000), (t + 8000000, 300001)]:
            self.say(base, gap=True)
            self.say(base + 1, 's1')
            self.say(base + 2, 's2')
            self.say(base + delay, 's3', gap=True)
        ctx = self.book()
        self.assertEqual(_blocks(ctx, 'A03')['open'][1]['values'], [2])

    def test_no_speakers_and_book_rounding(self):
        ctx = self.book(stats=dict(start_ms=_ms('01-01 00:00'), cutoff_ms=_ms('01-02 11:00')))
        self.assertFalse(any(_blocks(ctx, 'A04').values()))
        self.assertEqual(_blocks(ctx, 'A03')['quiet'][0]['values'], [0, None, None])
        self.assertEqual(_blocks(ctx, 'A02')['months'][0]['values'], [0, 0, 0, None, None, 2])
        self.assertEqual(_blocks(ctx, 'A01')['books'][0]['values'], [0, 0, 0])
        self.say('06-30 22:00', text='字' * 150001)
        self.assertEqual(_blocks(self.book(), 'A01')['books'][0]['values'], [2, 301, 150001])
