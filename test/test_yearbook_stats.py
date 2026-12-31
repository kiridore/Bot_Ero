"""AC-09：只构造临时清洗索引；不以发言者反推年度名单。"""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.utils import get_monday_to_monday
from scripts.yearbook.facts import build_facts


CN = timezone(timedelta(hours=8))


def ms(local):
    return round(datetime.fromisoformat(local).replace(tzinfo=CN).timestamp() * 1000)


class StatsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name)
        self.rows = []
        self.media = []

    def say(self, when, text="合成", *, sender="1", gap=False, images=0):
        row: dict = dict(id=str(len(self.rows) + 1), sender=sender, bot=sender == "9",
                   ms=ms(when) if isinstance(when, str) else when, break_before=not self.rows or gap,
                   parts=[dict(type="text", text=text)])
        if images:
            key = "ab" * 16
            row["parts"].extend([dict(type="image", key=key, subtype="photo")] * images)
            self.media.append(dict(type="image", key=key, quality="missing", first_id=row["id"],
                                   first_ms=row["ms"], uses=images))
        self.rows.append(row)

    def facts(self, start=None, end=None):
        def stamp(n):
            return datetime.fromtimestamp(n / 1000, CN).isoformat()
        audit = dict(first=stamp(start or self.rows[0]["ms"]), last=stamp(end or self.rows[-1]["ms"]),
                     kept=len(self.rows), bot=sum(r["bot"] for r in self.rows), files={"part": "test"})
        (self.run_dir / "audit.json").write_text(json.dumps(audit), encoding="utf-8")
        for name, rows in (("messages", self.rows), ("media", self.media)):
            (self.run_dir / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows),
                                                        encoding="utf-8")
        result = build_facts(self.run_dir)
        self.assertEqual(result, json.loads((self.run_dir / "stats.json").read_text(encoding="utf-8")))
        return result

    def test_subjects_elements_and_commands(self):
        self.say("2026-01-02 23:59", images=2)
        self.say("2026-01-03 00:00", "/打卡")
        self.say("2026-01-03 00:00", "回复", sender="9")
        stats = self.facts()
        group = stats["members"]
        self.assertEqual((group["messages"], group["speakers"], group["active_days"]), (2, 1, 2))
        self.assertEqual(group["months"]["2026-01"]["elements"], {"text": 2, "image": 2})
        self.assertEqual((group["commands"], group["language_messages"]), (1, 1))
        self.assertEqual(stats["people"]["1"], group)
        self.assertEqual((stats["everyone"]["messages"], stats["bot"]["messages"]), (3, 1))
        self.assertEqual(stats["everyone"]["speakers"], 2)
        self.assertEqual([d["messages"] for d in stats["items"]], [1, 1])
        self.assertEqual(stats["media"]["image"]["uses"], {"missing": 2})
        self.assertEqual(stats["media"]["image"]["keys"], {"missing": 1})

    def test_game_clock_cross_checked_with_bot_and_unknown_command(self):
        for when, text in (("07:59:59.999", "／打卡"), ("08:00", ".r1d100"),
                           ("08:01", "/未核实写法"), ("08:02", "普通话")):
            self.say("2026-12-28 " + when, text)
        group = self.facts()["members"]
        weeks = [get_monday_to_monday(datetime.fromtimestamp(r["ms"] / 1000, CN))[0][:10]
                 for r in self.rows[:2]]
        self.assertEqual(group["commands_by_week"], {weeks[0]: 1, weeks[1]: 1})
        self.assertEqual(group["commands_by_business_day"], {"2026-12-27": 1, "2026-12-28": 1})
        self.assertEqual(group["pending_commands"], 1)
        self.assertEqual(group["language_messages"], 1)
        self.assertEqual(group["records"]["longest_text"]["first_id"], "4")

    def test_continuity_milliseconds_source_order_and_hidden_break(self):
        start = ms("2026-01-31 23:59")
        self.say(start)
        self.say(start)
        self.say(start + 300_000)
        self.say(start + 600_001)
        self.say(start + 680_000, sender="9", gap=True)
        self.say(start + 700_000)
        self.say(start + 900_000, sender="2", gap=True)
        self.say(start + 950_000)
        stats = self.facts()
        for scope in (stats["members"], stats["people"]["1"]):
            record = scope["records"]["continuous_ms"]
            self.assertEqual((record["value"], record["messages"], record["first_id"], record["last_id"]),
                             (300_000, 3, "1", "3"))
            self.assertEqual(scope["records"]["silence_ms"]["value"], 300_001)
        self.assertEqual([day["has_gap"] for day in stats["items"]], [False, True])
        self.assertEqual(stats["members"]["speakers"], 2)
        self.assertEqual(len(stats["members"]["months"]), 2)

    def test_unseen_break_propagates_to_each_projection(self):
        self.say("2026-02-01 21:59")
        self.say("2026-02-01 22:00", gap=True, sender="9")
        self.say("2026-02-01 22:01")
        self.say("2026-02-02 11:00", gap=True)
        stats = self.facts()
        self.assertNotIn("silence_ms", stats["members"]["records"])
        self.assertNotIn("continuous_ms", stats["people"]["1"]["records"])
        self.assertEqual(stats["quiet"], {"valid_nights": 0, "nights": {}})
        self.assertTrue(all(day["has_gap"] for day in stats["items"]))

    def test_quiet_clips_edges_and_omits_incomplete_or_broken_nights(self):
        self.say("2026-12-24 21:00")
        self.say("2026-12-25 01:00")  # 01:00 → 11:00
        self.say("2026-12-26 08:00")  # 22:00 → 08:00
        self.say("2026-12-26 21:00")
        self.say("2026-12-26 23:00", gap=True)
        self.say("2026-12-27 11:01")
        self.say("2026-12-28 02:00", sender="9")  # 群友窗口整晚安静
        self.say("2026-12-29 10:59:59.999")  # 未覆盖次日 11:00
        quiet = self.facts()["quiet"]
        hour = 3_600_000
        self.assertEqual(quiet["nights"], {"2026-12-24": 10 * hour, "2026-12-25": 10 * hour,
                                         "2026-12-27": 13 * hour})
        self.assertEqual((quiet["valid_nights"], quiet["median_ms"], quiet["mean_ms"]),
                         (3, 10 * hour, 11 * hour))

    def test_cutoff_not_last_retained_and_partial_day_not_quietest(self):
        self.say("2026-12-27 00:00")
        self.say("2026-12-27 20:00")
        self.say("2026-12-28 12:00")
        self.say("2026-12-29 00:01", sender="9")
        cutoff = ms("2026-12-29 17:26:34.987")
        stats = self.facts(end=cutoff)
        self.assertEqual(stats["cutoff_ms"], cutoff)
        self.assertEqual(stats["daily_mean"], 1)
        self.assertEqual(stats["day_records"]["quietest"]["days"], ["2026-12-28"])
        self.assertTrue(stats["members"]["months"]["2026-12"]["partial"])
        self.assertEqual(stats["items"][-1], dict(day="2026-12-29", partial=True, has_gap=True,
                                                messages=0, speakers=0, clips=[]))
        self.assertEqual(len(stats["items"]), 3)

    def test_all_removed_no_false_silence(self):
        stats = self.facts(start=ms("2026-01-01"), end=ms("2026-01-02 11:00"))
        self.assertNotIn("quietest", stats["day_records"])
        self.assertFalse(stats["people"])
        self.assertEqual(stats["quiet"]["valid_nights"], 0)
