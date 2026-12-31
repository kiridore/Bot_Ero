"""AC-03：原始行指纹只解除邻近疑点，不覆盖引用、身份、图片和其他硬排除。"""
import base64
import hashlib
import io
import unittest

from PIL import Image

from scripts.prepare_yearbook import dump, prepare
from scripts.yearbook.audit import verify
from test import test_yearbook as sample
from test.test_yearbook_audit import baseline, fixture, load, signature


def decisions(run):
    return {e["id"]: e["sha256"] for e in sample.read_lines(run / "evidence.jsonl") if e["reason"] == "nearby_review"}


def kept(run):
    return {r["id"]: r for r in sample.read_lines(run / "messages.jsonl")}


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.s = fixture(self)

    def test_child_is_new_review_only_after_parent_and_grandchild_is_not_auto_approved(self):
        s = self.s
        parent = sample.element("reply", referencedMessageId="2", messageId="2", timestamp=s.rows[1]["timestamp"] // 1000,
                                senderUin="10002")
        child = s.add("alice", parent, sample.text("child"), seconds=601)
        s.add("private", sample.text("blocked"), seconds=660)
        s.add("alice", sample.text("other boundary"), seconds=720)
        s.add("alice", child, sample.text("outside"), seconds=721)
        s.add("bot", sample.text("safe"), seconds=722)
        s.export()
        prior = baseline(s)
        untouched = signature(s.output)
        first = verify(s.plan, s.output, prior)
        self.assertEqual(list(kept(first)), ["1", "7"])
        self.assertEqual(set(decisions(first)), {"2", "5"})
        raw = (s.chunks / "c000002.jsonl").read_bytes().splitlines(keepends=True)
        forged = hashlib.sha256(raw[0]).hexdigest()
        second = verify(s.plan, s.output, prior, resolutions={"2": decisions(first)["2"], "3": forged, "5": "bad"})
        self.assertEqual(list(kept(second)), ["1", "2", "7"])
        self.assertEqual((second / "review_ids.txt").read_text().splitlines(), ["3", "5"])
        self.assertEqual(decisions(second)["3"], forged)
        audit = load(second / "audit.json")
        self.assertEqual(audit["comparisons"]["review"], {"new": 1, "released": 1, "still": 1})
        final = verify(s.plan, s.output, prior, resolutions=decisions(first) | decisions(second))
        self.assertEqual(decisions(final), {})
        self.assertEqual(list(kept(final)), ["1", "2", "3", "5", "6", "7"])
        self.assertEqual([m["break_before"] for m in kept(final).values()], [True, False, False, True, False, False])
        self.assertEqual(kept(final)["6"]["parts"][0], {"type": "reply", "id": "3"})
        self.assertEqual(load(final / "stats.json")["members"]["messages"], 4)
        self.assertEqual(signature(s.output), untouched)
        self.assertNotEqual(second, first)

    def test_hard_blocks_and_linked_screenshots_cannot_be_bypassed(self):
        s = self.s
        secret, screenshot = map(sample.image_bytes, ("black", "white"))
        s.add("private", sample.photo(secret), sample.text("never repeat this"))
        alias = sample.photo(screenshot)
        (s.ori / (hashlib.md5(screenshot).hexdigest() + ".png")).write_bytes(secret)
        child = s.add("alice", alias)
        s.add("alice", child)
        s.add("alice", sample.element("at", uid="private", uin="0"))
        s.add("alice", sample.text("甲-乙"))
        s.add("alice", sample.text("never repeat this"))
        s.add("alice", sample.text("withdrawn"), recalled=True)
        s.add("bot", sample.element("forward", messages=[]))
        s.add("alice", sample.text("normal"))
        s.export()
        prior = baseline(s)
        run = verify(s.plan, s.output, prior)
        forged = {e["id"]: e["sha256"] for e in sample.read_lines(run / "evidence.jsonl")}
        result = verify(s.plan, s.output, prior, resolutions=forged)
        self.assertEqual(list(kept(result)), ["1", "2", "11"])
        self.assertTrue(kept(result)["11"]["break_before"])
        self.assertFalse(sample.read_lines(result / "media.jsonl"))
        self.assertNotIn("10003", load(result / "identity.json"))

    def test_same_name_accounts_and_declared_jpeg_actual_png(self):
        s = self.s
        s.add("private", sample.text("hidden"))
        s.export()
        path = s.chunks.parent / "manifest.json"
        manifest = load(path)
        for row in manifest["statistics"]["senders"]:
            if row["uid"] != "private":
                row["name"] = "同名"
        dump(path, manifest)
        raw = sample.image_bytes("pink")
        avatars = s.chunks.parent / "avatars.json"
        dump(avatars, {"10002": "data:image/jpeg;base64," + base64.b64encode(raw).decode()})
        prior = baseline(s)
        run = verify(s.plan, s.output, prior)
        identities = load(run / "identity.json")
        self.assertEqual(set(identities), {"10001", "10002"})
        self.assertEqual(identities["10001"], {"nickname": "同名", "avatar": None})
        self.assertEqual(identities["10002"]["nickname"], "同名")
        self.assertTrue(identities["10002"]["avatar"].endswith(".png"))
        self.assertEqual((run / identities["10002"]["avatar"]).read_bytes(), raw)
        self.assertEqual(load(run / "audit.json")["avatar_format_mismatches"], 1)
        dump(avatars, {})
        with self.assertRaisesRegex(ValueError, "头像摘要"):
            verify(s.plan, s.output, prior)
        buf = io.BytesIO()
        Image.new("RGB", (4, 4)).save(buf, "GIF")
        dump(avatars, {"10002": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()})
        with self.assertRaisesRegex(ValueError, "头像实际格式"):
            prepare(s.plan, s.root / "invalid")

    def test_excluded_avatar_reuse_and_unmapped_accounts_do_not_create_identities(self):
        s = self.s
        raw = sample.image_bytes("blue")
        s.add("private", sample.text("hidden"))
        s.add("alice", sample.photo(raw))
        s.export()
        value = "data:image/png;base64," + base64.b64encode(raw).decode()
        dump(s.chunks.parent / "avatars.json", {k: value for k in ("10002", "10003", "10004")})
        prior = baseline(s)
        run = verify(s.plan, s.output, prior)
        identities = load(run / "identity.json")
        self.assertEqual(set(identities), {"10001", "10002"})
        self.assertIsNone(identities["10002"]["avatar"])
        self.assertFalse(sample.read_lines(run / "media.jsonl"))
        self.assertEqual(list(kept(run)), ["1", "2"])

    def test_review_fingerprint_bound_to_rules_and_source(self):
        s = self.s
        s.add("private", sample.text("hidden"), seconds=660)
        s.export()
        prior = baseline(s)
        run = verify(s.plan, s.output, prior)
        plan = load(s.plan)
        plan["aliases"].append("另一条规则")
        dump(s.plan, plan)
        stale = verify(s.plan, s.output, prior, resolutions=decisions(run))
        self.assertEqual(set(decisions(stale)), {"2"})
        self.assertEqual(list(kept(stale)), ["1"])
        plan = load(s.plan)
        plan["aliases"].append("hello")
        dump(s.plan, plan)
        blocked = verify(s.plan, s.output, prior, resolutions=decisions(stale))
        self.assertFalse(decisions(blocked))
        self.assertEqual(load(blocked / "audit.json")["comparisons"]["review"], {"other_reason": 1})
        self.assertEqual(list(kept(blocked)), ["1"])

    def test_selected_replay_keys_come_first_during_recovery(self):
        s = self.s
        s.add("private", sample.text("hidden"))
        raw = [sample.image_bytes(color) for color in ("cyan", "blue")]
        s.add("alice", sample.text("start"))
        s.add("alice", sample.text("next"))
        s.add("alice", *map(sample.photo, raw))
        s.add("alice", sample.text("longest text"))
        s.export()
        prior = baseline(s)
        keys = [hashlib.md5(value).hexdigest() for value in raw]
        run = verify(s.plan, s.output, prior, selected=[keys[1]])
        for name in ("media.jsonl", "priority.jsonl"):
            self.assertEqual([r["key"] for r in sample.read_lines(run / name)], keys[::-1])

    def test_recovered_sticker_is_checked_and_prioritized(self):
        s = self.s
        raw = sample.image_bytes("blue")
        pic = sample.photo(raw)
        pic["data"]["subType"] = "sticker"
        s.rows[1]["content"]["elements"] = [pic]
        key = hashlib.md5(raw).hexdigest()
        (s.ori / (key + ".png")).write_bytes(raw)
        s.add("private", sample.text("hidden"), seconds=660)
        s.export()
        prior = baseline(s)
        first = verify(s.plan, s.output, prior)
        self.assertFalse(sample.read_lines(first / "media.jsonl"))
        run = verify(s.plan, s.output, prior, resolutions=decisions(first))
        row, = sample.read_lines(run / "priority.jsonl")
        self.assertTrue(row["priority"])
        self.assertEqual(row["key"], key)
        self.assertEqual((run / row["path"]).read_bytes(), raw)
