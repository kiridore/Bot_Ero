"""AC-05/07：纯合成候选和独占临时制作库，不启动窗口、业务进程或网络。"""
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.yearbook.review import CATEGORIES, PURPOSES, ReviewStore


def candidate(key, category="image", deps=(), **payload) -> dict:
    return dict(id=key, category=category, title="候选 " + key, payload=payload, deps=list(deps))


class ReviewStoreTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "review.sqlite3"
        self.store = ReviewStore(self.path)
        self.addCleanup(lambda: self.store.close())
        self.image = candidate("i", sha256="image-A", uses=5)
        self.clip = candidate("c", "clip", ["i"], messages=["m1", "m3"], start="m1", end="m3",
                              highlights=["m3"], people={"name": "小红"}, reply="m1", context="context-A")
        self.game = candidate("g", "game", ["c", "i"], question="哪一月？")
        self.other = candidate("o", sha256="image-B")
        self.batch = [self.game, self.clip, self.image, self.other]

    def reopen(self):
        self.store.close()
        self.store = ReviewStore(self.path)

    def test_categories_batch_filter_skip_resume_and_explicit_resolution(self):
        store = self.store
        batch = [candidate(k, k, evidence="local") for k in CATEGORIES] + [self.image, self.other]
        self.assertEqual(set(CATEGORIES) | {"i", "o"}, store.sync(batch, "v1"))
        self.assertEqual(8, len(CATEGORIES))
        self.assertEqual(batch, store.items())
        self.assertEqual([self.clip["category"]], [i["id"] for i in store.items("clip")])
        selected = [x["id"] for x in store.items("image") if x["id"] != "o"]
        store.decide(selected, ["replay", "game"], "approved")
        store.decide(["clip"], ["replay"], "rejected", "上下文不足")
        store.resolve("family", "i", {"members": ["i", "o"]})
        store.resolve("identity", "i", {"checked": True})
        revision = store.revision
        progress = dict(batch="local-A", category="image", status="pending", anchor="o")
        store.save_progress(progress)
        self.reopen()
        self.assertEqual(progress, self.store.load_progress())
        self.assertEqual(revision, self.store.revision)
        self.assertEqual({"i": {"members": ["i", "o"]}}, self.store.resolutions("family"))
        self.assertEqual({"i": {"checked": True}}, self.store.resolutions("identity"))
        self.assertEqual("rejected", self.store.state("clip", "replay"))
        self.assertEqual("上下文不足", self.store.reason("clip", "replay"))
        self.assertEqual({"image": {"replay": "approved", "game": "approved"},
                          "i": {"replay": "approved", "game": "approved"},
                          "clip": {"replay": "rejected"}}, self.store.statuses())
        for purpose in PURPOSES:
            self.assertEqual("pending", self.store.state("o", purpose))
            for key in selected:
                self.assertEqual(purpose in ("replay", "game"), self.store.allowed(key, purpose))

    def test_approval_requires_entire_same_purpose_chain(self):
        s = self.store
        s.sync(self.batch, "v1")
        s.decide(["g", "c"], ["replay"], "approved")
        s.decide(["i"], ["share"], "approved")
        self.assertFalse(s.allowed("g", "replay"))
        self.assertFalse(s.allowed("g", "share"))
        s.decide(["i"], ["replay"], "approved")
        self.assertTrue(s.allowed("g", "replay"))
        self.assertEqual({"i", "g", "c"}, s.impacted(["i"]))
        self.assertEqual({"c", "g"}, s.impacted(["c"]))
        events = []
        s.before_change = lambda ids, revision: events.append((ids, revision))
        s.decide(["i"], ["game"], "rejected")
        s.decide(["c"], ["excerpt"], "approved")
        self.assertEqual([], events)
        s.decide(["i"], ["replay"], "pending")
        self.assertEqual([({"i", "c", "g"}, s.revision)], events)
        self.assertFalse(s.allowed("g", "replay"))
        self.assertTrue(s.allowed("i", "share"))
        self.assertFalse(s.allowed("unknown", "replay"))
        self.assertFalse(s.allowed("i", "invalid"))

    def test_repeat_count_is_not_an_image_decision_or_a_new_purpose(self):
        s = self.store
        rank = candidate("rank", "award", ["i"], count=5)
        batch = self.batch + [rank]
        s.sync(batch, "v1")
        s.decide(["i", "c", "rank"], ["replay"], "approved")
        s.decide(["i"], ["offline"], "rejected", "仅回放")
        events = []
        s.before_change = lambda ids, revision: events.append(ids)
        self.image["payload"] = {"uses": 10, "sha256": "image-A"}
        self.image["title"] = "新批排序标题"
        self.assertEqual(set(), s.sync(list(reversed(batch)), "v1"))
        self.assertEqual(self.image, s.get("i"))
        self.assertEqual([], events)
        rank["payload"]["count"] = 10
        self.assertEqual({"rank"}, s.sync(batch, "v1"))
        self.assertEqual([{"rank"}], events)
        self.assertEqual("changed", s.state("rank", "replay"))
        self.assertEqual("pending", s.state("i", "game"))
        self.assertEqual("rejected", s.state("i", "offline"))
        self.assertEqual("仅回放", s.reason("i", "offline"))
        self.assertTrue(s.allowed("c", "replay"))
        self.reopen()
        self.assertEqual("rejected", self.store.state("i", "offline"))

    def test_exclusion_survives_absent_batch_and_is_reversible_only_by_editor(self):
        s = self.store
        s.sync(self.batch, "v1")
        s.decide(["i"], ["replay"], "rejected")
        s.sync([self.other], "v1")
        self.reopen()
        s = self.store
        s.sync(self.batch, "v2")
        self.assertEqual(s.state("i", "replay"), "rejected")
        self.assertEqual(s.state("i", "game"), "pending")
        s.decide(["c"], ["replay"], "approved")
        self.assertTrue(s.allowed("c", "replay"))
        self.assertFalse(s.allowed("i", "replay"))
        s.decide(["i"], ["replay"], "pending")
        self.assertEqual(s.state("c", "replay"), "changed")
        s.sync(self.batch, "v3")
        self.assertEqual(s.state("i", "replay"), "pending")

    def test_changed_evidence_invalidates_only_its_downstream(self):
        s = self.store
        s.sync(self.batch, "v1")
        events = []
        s.before_change = lambda ids, revision: events.append(ids)
        for item, field, new_value in [
                (self.clip, "messages", ["m1", "m2", "m3"]), (self.clip, "reply", "m2"),
                (self.clip, "people", {"name": "小明"}), (self.clip, "start", "m2"),
                (self.clip, "context", "context-B"), (self.image, "sha256", "image-C")]:
            with self.subTest(field=field):
                s.decide(["c", "g", "i", "o"], ["replay"], "approved")
                item["payload"][field] = new_value
                expected = {"c", "g"} if item is self.clip else {"c", "g", "i"}
                self.assertEqual(expected, s.sync(self.batch, "v1"))
                self.assertEqual(expected, events.pop())
                for key in expected:
                    self.assertEqual("changed", s.state(key, "replay"))
                    self.assertEqual("pending", s.state(key, "share"))
                    self.assertFalse(s.allowed(key, "replay"))
                    self.assertTrue(s.reason(key, "replay"))
                self.assertTrue(s.allowed("o", "replay"))
        self.assertEqual({"c", "g", "i", "o"}, s.sync(self.batch, "v2"))
        self.assertIn("规则", s.reason("o", "replay"))
        self.assertFalse(s.allowed("o", "replay"))

    def test_remove_missing_link_and_reimport_do_not_revive_old_approval(self):
        s = self.store
        s.sync(self.batch, "v1")
        s.decide(["i", "c", "g"], ["replay"], "approved")
        calls = []
        s.before_change = lambda ids, revision: calls.append(ids)
        self.assertEqual({"i", "c", "g"}, s.sync([self.game, self.clip, self.other], "v1"))
        self.assertEqual([{"i", "c", "g"}], calls)
        with self.assertRaises(KeyError):
            s.get("i")
        self.assertEqual(self.clip, s.get("c"))
        self.assertFalse(s.allowed("c", "replay"))
        self.reopen()
        self.store.sync(self.batch, "v1")
        self.assertEqual("pending", self.store.state("i", "replay"))
        self.assertEqual("changed", self.store.state("g", "replay"))
        self.assertFalse(self.store.allowed("g", "replay"))

    def test_withdraw_and_reconcile_keep_rejections_and_prevent_resurrection(self):
        s = self.store
        s.sync(self.batch, "v1")
        s.decide(["i", "c", "g"], ["share", "replay"], "approved")
        s.decide(["c"], ["game"], "rejected", "不入题")
        s.before_change = lambda affected, revision: "stop-A"
        s.invalidate(["c"])
        self.assertEqual("changed", s.state("g", "share"))
        self.assertEqual("rejected", s.state("c", "game"))
        self.assertTrue(s.allowed("i", "replay"))
        s.before_change = lambda affected, revision: "stop-B"
        s.withdraw(["i"])
        s.sync([], "v1")
        s.sync(self.batch, "v1")
        self.reopen()
        self.assertEqual("stop-B", self.store.change_id)
        self.assertTrue(self.store.withdrawn("i"))
        self.assertEqual({"i"}, self.store.withdrawn_ids())
        self.assertEqual({"c": {"game": "rejected"}}, self.store.statuses())
        with self.assertRaises(ValueError):
            self.store.decide(["o", "i"], ["replay"], "approved")
        self.assertEqual("pending", self.store.state("o", "replay"))
        self.store.decide(["g", "c"], ["replay"], "approved")
        self.assertFalse(self.store.allowed("g", "replay"))

    def test_failed_stop_rolls_back_every_write_including_change_id(self):
        s = self.store
        s.sync(self.batch, "v1")
        s.decide(["i", "c", "g", "o"], ["replay"], "approved")
        revision = s.revision

        def failed_stop(affected, new_revision):
            self.assertEqual({"i", "c", "g"}, affected)
            self.assertEqual(revision + 1, new_revision)
            raise OSError("故障演练")

        s.before_change = failed_stop
        for operation in (lambda: s.withdraw(["i"]), lambda: s.invalidate(["i"]),
                          lambda: s.decide(["i"], ["replay"], "rejected"),
                          lambda: s.sync([self.other], "v1")):
            with self.assertRaises(OSError):
                operation()
            self.assertEqual(revision, s.revision)
            self.assertFalse(s.withdrawn("i"))
            self.assertTrue(s.allowed("g", "replay"))
            self.assertIsNone(s.change_id)
        self.reopen()
        self.assertEqual(self.batch, self.store.items())
        self.assertTrue(self.store.allowed("g", "replay"))

    def test_process_exits_between_gate_stop_and_commit(self):
        self.store.sync(self.batch, "v1")
        self.store.decide(["i", "c", "g"], ["replay"], "approved")
        old = self.store.revision
        self.store.close()
        child = """
import os, sys
from pathlib import Path
from scripts.yearbook.review import ReviewStore
s = ReviewStore(Path(sys.argv[1]))
def stop(affected, revision):
    assert affected == {'i', 'c', 'g'} and revision == s.revision + 1
    assert not s.allowed('g', 'replay')
    os._exit(42)
s.before_change = stop
s.withdraw(['i'])
"""
        run = subprocess.run([sys.executable, "-c", child, str(self.path)], timeout=20,
                             cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(42, run.returncode)
        self.reopen()
        # gate 仍待处理时，制作库不能伪称已落地；核对后再按同一变更 ID 作废旧批准。
        self.assertEqual(old, self.store.revision)
        self.assertIsNone(self.store.change_id)
        self.store.before_change = lambda ids, revision: "pending-id"
        self.store.invalidate(["i"])
        self.reopen()
        self.assertEqual("pending-id", self.store.change_id)
        self.assertEqual(old + 1, self.store.revision)
        self.assertFalse(self.store.allowed("g", "replay"))

    def test_invalid_batch_is_atomic(self):
        s = self.store
        s.sync(self.batch, "v1")
        revision = s.revision
        for ids, purposes, state in [(["i", "missing"], ["replay"], "approved"),
                                     (["i"], ["replay", "bad"], "approved"),
                                     (["i"], ["replay"], "changed"), ([], ["game"], "pending"),
                                     (["i"], [], "rejected")]:
            with self.assertRaises(ValueError):
                s.decide(ids, purposes, state)
        for invalid in ([self.image, self.image], [candidate("bad", "unknown")],
                        [candidate("x", deps=["y"]), candidate("y", deps=["x"])],
                        [candidate("x", rating=float("nan"))]):
            with self.assertRaises(ValueError):
                s.sync(invalid, "v1")
        self.assertEqual(revision, s.revision)
        self.assertEqual("pending", s.state("i", "replay"))
        self.assertEqual(self.batch, s.items())

    def test_exclusive_across_reopens_and_background_sync(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(self.store.sync, self.batch, "v1").result()
        self.store.decide(["i"], ["replay"], "approved")
        self.reopen()
        with self.assertRaises(sqlite3.OperationalError):
            ReviewStore(self.path)
        self.reopen()
        self.assertTrue(self.store.allowed("i", "replay"))

    def test_corrupt_or_unrelated_database_never_reset(self):
        self.store.sync(self.batch, "v1")
        self.store.decide(["i"], ["replay"], "rejected")
        self.store.close()
        db = sqlite3.connect(self.path)
        with db:
            db.execute("UPDATE decisions SET state='approved'")
        db.close()
        for invalid in (self.path.read_bytes(), b"", b"broken database"):
            self.path.write_bytes(invalid)
            with self.assertRaises((ValueError, sqlite3.DatabaseError)):
                ReviewStore(self.path)
            self.assertEqual(invalid, self.path.read_bytes())

    def test_deep_dependency_chain_uses_no_python_recursion(self):
        batch = [candidate(str(i), deps=[str(i - 1)] if i else []) for i in range(1200)]
        self.store.sync(batch, "v1")
        self.store.decide([item["id"] for item in batch], ["replay"], "approved")
        self.assertTrue(self.store.allowed("1199", "replay"))
        batch[0]["payload"]["source"] = "new"
        self.assertEqual(1200, len(self.store.sync(batch, "v1")))
        self.assertFalse(self.store.allowed("1199", "replay"))
