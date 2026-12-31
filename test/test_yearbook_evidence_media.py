"""只在临时目录用合成导出核实隔离行原图。"""
import os
import unittest

from scripts.yearbook.audit import verify
from scripts.yearbook.evidence_media import EvidenceMedia
from scripts.yearbook.release import atomic
from scripts.yearbook.workspace import Workspace
from test import test_yearbook as sample
from test.test_yearbook_audit import baseline, fixture, load, signature
from test.test_yearbook_media import animation, digest


class EvidenceMediaTest(unittest.TestCase):
    def setUp(self):
        self.s = fixture(self)
        self.folder = self.s.chunks.parent / "resources/images"
        self.folder.mkdir(parents=True)
        self.raw = sample.image_bytes("blue")
        self.name = digest(self.raw) + "_data.png"
        self.pic = sample.photo(self.raw)
        self.pic["data"].update(localPath="images\\" + self.name, subType="sticker")

    def isolate(self, *pictures):
        s = self.s
        s.rows[1]["content"]["elements"] = list(pictures)
        s.add("private", sample.text("hidden"), seconds=660)
        s.export()
        self.prior = baseline(s)
        self.batch = batch = verify(s.plan, s.output, self.prior)
        self.assertFalse(sample.read_lines(batch / "media.jsonl"))
        self.assertEqual((batch / "review_ids.txt").read_text().splitlines(), ["2"])
        self.row = sample.read_lines(s.chunks / "c000001.jsonl")[1]
        self.media = EvidenceMedia(s.plan, load(batch / "audit.json"))

    def test_export_precedes_cache_and_each_read_rechecks_original(self):
        exported, cache = self.folder / self.name, self.s.ori / self.name
        for path in (exported, cache):
            path.write_bytes(self.raw)
        self.isolate(self.pic)
        before = signature(self.s.root)
        self.assertEqual(self.media.find(self.row, self.pic), exported)
        self.assertEqual(signature(self.s.root), before)
        exported.write_bytes(sample.image_bytes("red"))
        self.assertEqual(self.media.find(self.row, self.pic), cache)
        cache.write_bytes(self.raw[:-1] + b"!")
        self.assertIsNone(self.media.find(self.row, self.pic))

    def test_workbench_can_inspect_quarantined_original_but_must_recompute_and_review(self):
        s = self.s
        path = self.folder / self.name
        path.write_bytes(self.raw)
        self.isolate(self.pic)
        atomic(self.batch / "audit.json", dict(load(self.batch / "audit.json"), demo=True))
        w = Workspace(s.plan, self.batch, demo=True)
        self.addCleanup(w.close)
        key = "recovery:2"
        row = next(m for m in w.scene(key) if m["id"] == "2")
        picture, = row["images"]
        self.assertEqual(w.detail(picture)["category"], "evidence")
        self.assertEqual(w.image_path(picture), path)
        self.assertNotIn(picture, w.index)
        with self.assertRaises(ValueError):
            w.decide([key], ["replay"], "approved")
        w.recover([key])
        self.assertFalse(w.rows("image"))
        self.assertFalse(w.preview()["media"])
        decisions = {k: v["sha256"] for k, v in w.recovered.items()}
        new = verify(s.plan, s.output, self.prior, resolutions=decisions)
        atomic(new / "audit.json", dict(load(new / "audit.json"), demo=True))
        w._select(new)
        image, = w.rows("image")
        self.assertEqual(w.image_bytes(image["id"]), self.raw)
        self.assertTrue(all(not ids for ids in w.approved().values()))
        self.assertFalse(w.preview()["media"])

    def test_only_declared_export_or_cache_identifier_and_matching_alias(self):
        alias = "a1" * 16 + ".gif"
        self.pic["data"]["filename"] = alias
        (self.folder / alias).write_bytes(self.raw)
        (self.s.ori / ("ff" * 16 + ".png")).write_bytes(self.raw)
        (self.s.ori / self.name).write_bytes(sample.image_bytes("gold"))
        cached = self.s.ori / alias
        cached.write_bytes(self.raw)
        self.isolate(self.pic)
        self.assertEqual(self.media.find(self.row, self.pic), cached)
        cached.unlink()
        (self.prior / self.name).write_bytes(self.raw)
        self.assertIsNone(self.media.find(self.row, self.pic))
        self.assertIsNone(self.media.find(self.row, sample.photo(self.raw)))

    def test_corrupt_later_frame_wrong_metadata_and_market_previews_fail_closed(self):
        gif = animation()
        broken = gif[:-9] + b";"
        for raw in (gif, broken, self.raw):
            (self.s.ori / (digest(raw) + ".gif")).write_bytes(raw)
        good, bad = map(sample.photo, (gif, broken))
        invalid = [sample.element("image", **{**self.pic["data"], field: 1})
                   for field in ("size", "width", "height")]
        market = sample.element("market_face", emojiId=digest(self.raw))
        self.isolate(good, bad, *invalid, market)
        self.assertEqual(self.media.find(self.row, good), self.s.ori / (digest(gif) + ".gif"))
        for element in (bad, *invalid, market):
            with self.subTest(element=element):
                self.assertIsNone(self.media.find(self.row, element))

    def test_link_replacement_changed_plan_and_traversal_are_rejected(self):
        path = self.folder / self.name
        path.write_bytes(self.raw)
        self.isolate(self.pic)
        self.assertEqual(self.media.find(self.row, self.pic), path)
        outside = self.s.root / self.name
        path.rename(outside)
        os.link(outside, path)
        self.assertIsNone(self.media.find(self.row, self.pic))
        path.unlink()
        path.write_bytes(self.raw)
        for location in ("images/../../../" + self.name, "files/" + self.name + ":stream", str(outside)):
            forged = sample.element("image", **{**self.pic["data"], "localPath": location})
            self.assertIsNone(self.media.find({"content": {"elements": [forged]}}, forged))
        self.s.plan.write_bytes(self.s.plan.read_bytes() + b" ")
        self.assertIsNone(self.media.find(self.row, self.pic))

    def test_new_exclusion_link_overrides_a_previous_isolation_decision(self):
        s = self.s
        secret = sample.image_bytes("black")
        s.rows[1]["content"]["elements"] = [self.pic]
        s.add("private", sample.photo(secret), seconds=660)
        (self.folder / self.name).write_bytes(self.raw)
        s.export()
        prior = baseline(s)
        run = verify(s.plan, s.output, prior)
        ev = sample.read_lines(run / "evidence.jsonl")[0]
        self.assertEqual(ev["reason"], "nearby_review")
        media = EvidenceMedia(s.plan, load(run / "audit.json"))
        self.assertEqual(media.find(s.rows[1], self.pic), self.folder / self.name)
        thumb = s.ori.parent / "Thumb"
        thumb.mkdir()
        (thumb / (digest(secret) + "_1.png")).write_bytes(self.raw)
        current = verify(s.plan, s.output, prior, resolutions={"2": ev["sha256"]})
        self.assertEqual(sample.read_lines(current / "evidence.jsonl")[0]["reason"], "shared_media")
        self.assertFalse((current / "review_ids.txt").read_bytes())
        self.assertFalse((current / "media.jsonl").read_bytes())
