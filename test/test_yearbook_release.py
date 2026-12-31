"""制作、预览、启用和读端集成；演练数据全部位于临时目录。"""
import io
import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from scripts.yearbook.demo import create_demo
from scripts.yearbook.release import atomic, load, public_image
from scripts.yearbook.workspace import Workspace


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.plan, self.batch = create_demo(self.root)
        self.w = Workspace(self.plan, self.batch, demo=True)
        self.addCleanup(lambda: self.w.close())
        self.clip = self.w.rows("clip")[0]["id"]
        self.pictures = self.w.index[self.clip]["deps"]

    def reopen(self):
        self.w.close()
        self.w = Workspace(self.plan, self.batch, demo=True)

    def publish(self):
        self.w.decide([self.clip], ["replay"], "approved")
        version = self.w.generate()
        self.w.activate(version)
        return version

    def test_select_clip_without_roster_or_picture_approvals(self):
        self.assertFalse(self.w.preview()["clips"])
        self.assertEqual(self.w.publisher.gate()["authors"], {})
        self.w.decide([self.clip], ["replay"], "approved")
        self.reopen()
        result = self.w.preview()
        self.assertEqual(self.w.approved()["replay"], [self.clip])
        self.assertEqual(self.w.statuses, {self.clip: {"replay": "approved"}})
        self.assertFalse(any(m["is_me"] or "author" in m for m in result["clips"][0]["messages"]))
        self.assertTrue(result["media"])
        self.assertEqual(len(result["clips"]), 1)
        for use in ("excerpt", "share", "game", "offline"):
            self.assertEqual(result["allowed"][use], 1)
            self.assertEqual(self.w.approved()[use], [self.clip])  # 不附送独立馆藏
        version = self.w.generate()
        self.assertIsNone(self.w.publisher.gate()["active"])
        reader = self.w.root / "releases" / version
        for f in reader.rglob("*.json"):
            data = f.read_text(encoding="utf8")
            for private in ("55501", "55502", "55503", '"m1"', "original", "review.sqlite3",
                            "input.json", "核实无关", "临时", "隔离", "先前文件"):
                if private.isnumeric():
                    self.assertNotIn('"' + private + '"', data)
                else:
                    self.assertNotIn(private, data)
        self.w.activate(version)
        self.reopen()
        self.assertEqual(self.w.publisher.gate()["active"], version)

    def test_real_reader_uses_only_visible_in_range_assets(self):
        from webapp.yearbook.release import Gate, Release
        self.w.range(self.clip, "m1", "m6", ["m4"])
        self.publish()
        reader = Release(self.w.root, Gate.model_validate(self.w.publisher.gate()), "55501")
        page = reader.stats(1, 31)
        self.assertEqual(page.total, 1)
        obj = reader.replay(page.items[0].clips[0].id)
        self.assertEqual(page.revision, obj.revision)
        self.assertEqual(len(obj.messages), 6)
        self.assertEqual(obj.highlights, [obj.messages[3].id])
        self.assertFalse(obj.messages[0].is_me)
        self.assertTrue(obj.messages[1].is_me)
        self.assertNotIn("reply", [p.kind for p in obj.messages[0].parts])
        self.assertEqual(obj.messages[2].parts[0].target, obj.messages[1].id)
        self.assertEqual(obj.messages[4].parts[-1].kind, "missing")
        self.assertIn("@青松", [p.text for p in obj.messages[-1].parts])
        self.assertNotIn("author", obj.model_dump_json())
        self.assertNotIn("先翻开第一页", obj.model_dump_json())
        self.assertIn("[微笑]", [p.text for p in obj.messages[-1].parts])
        self.assertTrue(obj.messages[3].parts[-1].animated)
        self.assertTrue(obj.messages[3].parts[-1].thumb)
        self.assertNotEqual(obj.messages[3].parts[-1].thumb, obj.messages[3].parts[-1].media)
        for asset in reader.info.media:
            data, mime = reader.media(asset)
            with Image.open(io.BytesIO(data)) as im:
                self.assertEqual(mime == "image/gif", getattr(im, "n_frames", 1) > 1)
                self.assertNotIn("comment", im.info)
                self.assertFalse(im.getexif())

    def test_invalidate_approved_range_and_its_old_media_before_replacement(self):
        old = self.publish()
        self.w.range(self.clip, "m1", "m6", ["m4"])
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertEqual(self.w.store.state(self.clip, "replay"), "changed")
        with self.assertRaises(ValueError):
            self.w.activate(old)
        self.assertEqual(self.w.preview()["clips"], [])

    def test_reselect_after_picture_drift_stops_active_release_immediately(self):
        self.publish()
        path = next(self.w.image_path(k) for k in self.pictures if self.w.image_path(k))
        assert path is not None
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "图片内容已改变"):
            self.w.decide([self.clip], ["replay"], "approved")
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertEqual(self.w.store.state(self.clip, "replay"), "changed")

    def test_hidden_image_cannot_join_account_in_bubble_or_reply(self):
        self._check_joined_account([])

    def test_empty_text_is_not_a_visible_separator(self):
        self._check_joined_account([dict(type="text", text="")])

    def _check_joined_account(self, between):
        path = self.batch / "messages.jsonl"
        rows = [json.loads(s) for s in path.read_text(encoding="utf8").splitlines()]
        picture = rows[2]["parts"][-1]
        rows[2]["parts"] = [dict(type="text", text="555"), picture, *between, dict(type="text", text="01")]
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")
        self.reopen()
        self.w.range(self.clip, "m1", "m3", [])
        self.w.decide(["image:" + picture["key"]], ["replay"], "rejected")
        self.w.decide([self.clip], ["replay"], "approved")
        for action in (self.w.preview, self.w.generate):
            with self.subTest(action=action.__name__), self.assertRaisesRegex(ValueError, "账号或地址"):
                action()
        self.assertFalse(self.w.versions())

    def test_permanent_withdrawal_covers_reimported_same_range(self):
        def alias(name):
            path = self.root / "alias.json"
            row = dict(category="clip", id=name, anchors=["m1", "m6"], highlights=["m4"])
            atomic(path, dict(batch=self.w.catalog.signature, items=[row]))
            self.w.import_candidates(path)
            return "clip:custom-" + name
        self.w.range(self.clip, "m1", "m6", ["m4"])
        second = alias("other")
        self.w.decide([second], ["replay"], "approved")
        self.publish()
        self.assertTrue(any(second in line for line in self.w.impact([self.clip])))
        self.w.withdraw([self.clip])
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertFalse(self.w.approved()["replay"])
        self.reopen()
        self.assertFalse(self.w.preview()["clips"])
        third = alias("again")
        with self.assertRaises(ValueError):
            self.w.decide([third], ["replay"], "approved")
        self.assertFalse(self.w.preview()["clips"])

    def test_same_id_new_picture_and_corrupt_release_fail_closed(self):
        previous = self.publish()
        picture = next(k for k in self.pictures if self.w.image_path(k))
        path = self.w.image_path(picture)
        assert path is not None
        raw = path.read_bytes()
        path.write_bytes(b"modified")
        with self.assertRaises(ValueError):
            self.w.generate()
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertEqual(self.w.store.state(picture, "replay"), "pending")  # 配图没有独立的入选决定。
        self.assertEqual(self.w.store.state(self.clip, "replay"), "changed")
        path.write_bytes(raw)
        with self.assertRaises(ValueError):
            self.w.activate(previous)
        previous = self.publish()
        version = self.w.generate()
        self.assertEqual(self.w.publisher.gate()["active"], previous)
        target = self.w.root / "releases" / version / "stats.json"
        target.write_bytes(b"edited")
        with self.assertRaises(ValueError):
            self.w.activate(version)
        self.assertEqual(self.w.publisher.gate()["active"], previous)

    def test_stop_then_crash_before_review_commit(self):
        original = self.publish()
        stop = self.w.publisher.stop_if_affected

        def interrupted(ids, revision):
            stop(ids, revision)
            raise OSError("演练：停用后中断")

        self.w.store.before_change = interrupted
        with self.assertRaises(OSError):
            self.w.withdraw([self.pictures[0]])
        self.reopen()
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertTrue(self.w.publisher.gate()["pending"])
        with self.assertRaises(ValueError):
            self.w.generate()
        with self.assertRaises(ValueError):
            self.w.activate(original)
        self.assertIn("永久撤下", self.w.pending_summary())
        self.w.reconcile()
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertTrue(self.w.store.withdrawn(self.pictures[0]))
        with self.assertRaises(ValueError):
            self.w.decide([self.pictures[0]], ["replay"], "approved")
        self.assertFalse(self.w.store.allowed(self.clip, "replay"))
        with self.assertRaises(ValueError):
            self.w.activate(original)

    def test_stop_then_crash_after_review_commit(self):
        self.publish()
        with patch.object(self.w.publisher, "finish", side_effect=OSError("演练中断")):
            with self.assertRaises(OSError):
                self.w.withdraw([self.pictures[0]])
        self.reopen()
        self.w.reconcile()
        self.assertTrue(self.w.store.withdrawn(self.pictures[0]))
        self.assertFalse(self.w.store.allowed(self.clip, "replay"))
        self.assertIsNone(self.w.publisher.gate()["active"])

    def test_unactivated_old_database_cannot_revive_withdrawn_approval(self):
        self.w.decide([self.clip], ["replay"], "approved")
        self.w.generate()
        self.w.close()
        db = self.root / "work/review.sqlite3"
        backup = self.root / "before.sqlite3"
        shutil.copyfile(db, backup)
        self.w = Workspace(self.plan, self.batch, demo=True)
        self.w.withdraw([self.pictures[0]])
        self.w.close()
        shutil.copyfile(backup, db)
        with self.assertRaisesRegex(ValueError, "审核库早于"):
            Workspace(self.plan, self.batch, demo=True)

    def test_restore_interrupted_rejection_is_not_permanent_withdrawal(self):
        self.publish()
        stop = self.w.publisher.stop_if_affected
        def fail(affected, revision):
            stop(affected, revision)
            raise OSError("未提交")
        self.w.store.before_change = fail
        with self.assertRaises(OSError):
            self.w.decide([self.clip], ["replay"], "rejected")
        self.reopen()
        self.assertIn("排除", self.w.pending_summary())
        self.w.reconcile()
        self.assertEqual(self.w.store.state(self.clip, "replay"), "rejected")
        self.assertFalse(self.w.store.withdrawn(self.clip))
        self.assertIsNone(self.w.publisher.gate()["active"])

    def test_activate_cannot_overwrite_concurrent_suspension(self):
        version = self.publish()
        at_write, entered = threading.Event(), threading.Event()
        errors = []
        write = self.w.publisher.write
        def observed(gate, **changes):
            if changes.get("active") == version:
                at_write.set()
                self.assertTrue(entered.wait(3))
            return write(gate, **changes)
        def revoke():
            try:
                if not at_write.wait(3):
                    raise AssertionError("未进入启用写入")
                entered.set()
                self.w.suspend()
            except Exception as exc:
                errors.append(exc)
        with patch.object(self.w.publisher, "write", side_effect=observed):
            thread = threading.Thread(target=revoke)
            thread.start()
            self.w.activate(version)
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertFalse(errors)
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertEqual(self.w.publisher.gate()["authors"], {})

    def test_changed_avatar_on_reopen_stops_current_pack(self):
        self.publish()
        path = self.batch / self.w.identities["55501"]["avatar"]
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "关联选择已失效"):
            self.reopen()
        self.w = Workspace(self.plan, self.batch, demo=True)
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertEqual(self.w.store.state(self.clip, "replay"), "changed")

    def test_author_map_only_includes_visible_senders_not_mentions(self):
        self.w.range(self.clip, "m1", "m1", [])
        self.publish()
        gate = self.w.publisher.gate()
        self.assertEqual(set(gate["authors"]), {"55502"})
        self.assertFalse({"members", "owner", "revoked"}.intersection(gate))
        self.w.suspend()
        self.assertEqual(self.w.publisher.gate()["authors"], {})
        self.w.range(self.clip, "m6", "m6", [])
        self.publish()
        self.assertEqual(set(self.w.publisher.gate()["authors"]), {"55501"})

    def test_replay_picture_exceptions_drop_pure_image_reply_target_and_highlight(self):
        path = self.batch / "messages.jsonl"
        rows = [json.loads(s) for s in path.read_text(encoding="utf8").splitlines()]
        image = "image:" + rows[2]["parts"][-1]["key"]
        rows[2]["parts"] = rows[2]["parts"][-1:]
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")
        self.reopen()
        self.w.range(self.clip, "m1", "m5", ["m2", "m4"])
        version = self.publish()
        self.w.decide([image], ["replay"], "rejected")
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertFalse(self.w.preview()["clips"])
        with self.assertRaises(ValueError):
            self.w.activate(version)
        self.reopen()
        self.w.decide([self.clip], ["replay"], "approved")
        result = self.w.preview()
        clip, = result["clips"]
        rows = clip["messages"]
        self.assertEqual(len(rows), 4)
        self.assertEqual(clip["highlights"], [rows[2]["id"]])
        self.assertTrue(rows[1]["break_before"])
        self.assertFalse(rows[2]["break_before"])
        self.assertEqual([p["kind"] for p in rows[1]["parts"]], ["text", "image"])
        self.assertEqual([p["kind"] for p in rows[-1]["parts"]], ["text", "missing"])
        self.assertEqual(len(result["media"]), 6)  # 两头像、两原图和两缩略图。
        updated = self.w.generate()
        self.assertNotIn(image, self.w.publisher.record(updated)["dependencies"])
        self.w.activate(updated)
        self.w.decide([image], ["replay"], "pending")
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertFalse(self.w.preview()["clips"])
        self.w.decide([self.clip], ["replay"], "approved")
        self.assertEqual(len(self.w.preview()["clips"][0]["messages"]), 5)
        self.w.decide([image], ["replay"], "rejected")
        self.w.range(self.clip, "m2", "m2", [])
        with self.assertRaisesRegex(ValueError, "没有可展示"):
            self.w.decide([self.clip], ["replay"], "approved")

    def test_legacy_workspace_disables_old_pack_preserving_rejections_and_withdrawals(self):
        image, other = self.pictures[:2]
        self.w.decide([image], ["replay"], "rejected")
        self.w.withdraw([other])
        self.w.rule = "old-visibility"
        self.w._sync()
        version = self.publish()
        gate = self.w.publisher.gate()
        gate.update(owner="55501", members=gate.pop("authors"), revoked=[])
        atomic(self.w.publisher.control, gate)
        self.w.store.resolve("access", "history", {"visible": ["55501"]})
        self.reopen()
        current = self.w.publisher.gate()
        self.assertIsNone(current["active"])
        self.assertEqual(current["authors"], {})
        self.assertFalse({"members", "owner", "revoked"}.intersection(current))
        self.assertFalse(self.w.store.resolutions("access"))
        self.assertEqual(self.w.store.state(image, "replay"), "rejected")
        self.assertTrue(self.w.store.withdrawn(other))
        self.assertFalse(self.w.preview()["clips"])
        with self.assertRaises(ValueError):
            self.w.activate(version)
        self.publish()
        self.assertEqual(len(self.w.preview()["media"]), sum(2 for k in self.pictures[2:] if self.w.image_path(k)) + 2)

    def test_legacy_manifest_cannot_be_enabled_even_at_current_revision(self):
        version = self.w.generate()
        path = self.w.publisher.index / (version + ".json")
        index = load(path)
        index.pop("format")
        atomic(path, index)
        self.assertNotIn(version, self.w.versions())
        with self.assertRaisesRegex(ValueError, "旧范围"):
            self.w.activate(version)

    def test_exclusion_before_first_enable_survives_interruption(self):
        picture = self.pictures[0]
        self.w.decide([self.clip], ["replay"], "approved")
        version = self.w.generate()
        stop = self.w.publisher.stop_if_affected
        def fail(keys, revision):
            stop(keys, revision)
            raise OSError("演练中断")
        self.w.store.before_change = fail
        with self.assertRaises(OSError):
            self.w.decide([picture], ["replay"], "rejected")
        self.reopen()
        self.w.reconcile()
        self.assertEqual(self.w.store.state(picture, "replay"), "rejected")
        self.assertFalse(self.w.preview()["clips"])
        with self.assertRaises(ValueError):
            self.w.activate(version)

    def test_editorial_import_validates_batch_evidence_and_answer(self):
        data = load(self.root / "items.json")
        path = self.root / "new.json"
        invalid = [dict(data, batch="stale"),
                   dict(data, items=[dict(data["items"][0], anchors=["outside"])]),
                   dict(data, items=[dict(data["items"][4], answer=3)])]
        for item in invalid:
            atomic(path, item)
            with self.assertRaises(ValueError):
                self.w.import_candidates(path)
        self.w.group([i["id"] for i in self.w.rows("word")])
        self.assertEqual(self.w.preview()["allowed"]["excerpt"], 0)
        self.assertEqual(self.w.detail("game:4")["payload"]["verified"], 2)
        self.w.decide(["game:4"], ["game"], "approved")
        self.assertEqual(self.w.preview()["allowed"]["game"], 1)
        self.assertEqual(self.w.preview()["clips"], [])

    def test_changed_words_disband_entire_confirmed_family(self):
        ids = [i["id"] for i in self.w.rows("word")]
        self.w.group(ids)
        self.assertTrue(self.w.detail(ids[0])["payload"]["family"])
        self.w.decide(ids, ["excerpt"], "approved")
        data = load(self.root / "items.json")
        data["items"][1]["text"] = "新写法"
        atomic(self.root / "items.json", data)
        self.w.import_candidates(self.root / "items.json")
        for key in ids:
            self.assertFalse(self.w.detail(key)["payload"]["family"])
            self.assertEqual(self.w.store.state(key, "excerpt"), "changed")
        self.w.group(ids)
        self.assertTrue(self.w.detail(ids[0])["payload"]["family"])

    def test_changed_answer_and_missing_highlights_are_reviewable_but_not_approved(self):
        self.w.decide(["game:4"], ["game"], "approved")
        self.w._sync([("range", "custom-first", dict(start="m1", end="m4", highlights=["m2"]))])
        self.w.decide(["clip:custom-first"], ["replay"], "approved")
        stats = load(self.batch / "stats.json")
        stats["items"][0]["speakers"] = 3
        atomic(self.batch / "stats.json", stats)
        self.w.store.resolve("range", "custom-first", dict(start="m1", end="m4", highlights=["gone"]))
        self.reopen()
        for key, purpose in (("game:4", "game"), ("clip:custom-first", "replay")):
            self.assertEqual(self.w.store.state(key, purpose), "changed")
            self.assertTrue(self.w.detail(key)["payload"]["invalid"])
            with self.assertRaises(ValueError):
                self.w.decide([key], [purpose], "approved")
        self.w.range("clip:custom-first", "m1", "m4", ["m3"])
        self.w.decide(["clip:custom-first"], ["replay"], "approved")

    def test_preview_media_are_exactly_approved_reader_files(self):
        self.publish()
        preview = self.w.preview()
        expected = set()
        for clip in preview["clips"]:
            for msg in clip["messages"]:
                expected.add(msg["avatar"])
                for p in msg["parts"]:
                    expected.update([p["thumb"], p["media"]])
        expected.discard(None)
        self.assertTrue(expected)
        self.assertEqual(set(preview["media"]), expected)
        for raw in preview["media"].values():
            with Image.open(io.BytesIO(raw)) as image:
                self.assertFalse(image.getexif())
        self.assertTrue(any(self.clip in item for item in self.w.impact([self.pictures[0]])))

    def test_withdrawal_impact_shows_changed_items_across_queues(self):
        picture = self.pictures[0]
        self.publish()
        path = self.root / "items.json"
        data = load(path)
        data["items"][4]["deps"] = [picture]
        atomic(path, data)
        self.w.import_candidates(path)
        self.w.decide([picture, "game:4"], ["game"], "approved")
        before = self.w.impact([picture])
        self.assertTrue(any("game:4" in x and "已选入" in x for x in before))
        self.w.withdraw([picture])
        after = self.w.impact([picture])
        self.assertTrue(any(picture in x and "已永久撤下" in x for x in after))
        self.assertTrue(any(self.clip in x and "待确认" in x for x in after))
        self.assertTrue(any("game:4" in x and "待确认" in x for x in after))
        self.assertIsNone(self.w.publisher.gate()["active"])

    def test_only_recovery_gives_no_reader_permission(self):
        key = self.w.rows("recovery")[0]["id"]
        self.assertIn("本机核实", self.w.detail(key)["payload"]["text"])
        self.assertEqual([r["id"] for r in self.w.scene(key) if r["inside"]], ["near"])
        self.assertEqual([r["id"] for r in self.w.scene(key)][:3], ["m0", "near", "m1"])
        with self.assertRaises(ValueError):
            self.w.decide([key], ["replay"], "approved")
        self.w.recover([key])
        self.assertNotIn(key, self.w.approved()["replay"])
        self.w.save_progress({"anchor": key, "page": 2})
        self.reopen()
        self.assertEqual(self.w.load_progress()["anchor"], key)
        self.assertEqual(self.w.rows("recovery")[0]["state"], "approved")
        self.assertEqual(self.w.preview()["clips"], [])

    def test_reviewed_range_and_manual_priority_do_not_grant_access(self):
        self.w.range(self.clip, "m2", "m3", [])
        pictures = set(self.w.index[self.clip]["deps"])
        self.assertEqual(self.w.selected, pictures)
        other = next(k for k in self.pictures if k not in pictures)
        self.w.prioritize(other, True)
        self.reopen()
        self.assertEqual(self.w.selected, pictures | {other})
        self.assertEqual(self.w.approved()["replay"], [])
        self.w.prioritize(other, False)
        self.assertEqual(self.w.selected, pictures)

    def test_usage_does_not_suspend_but_global_exclusion_does(self):
        version = self.publish()
        picture = self.pictures[0]
        self.w.choose([picture], "approved")
        self.assertEqual(self.w.publisher.gate()["active"], version)
        self.w.catalog.media[picture[6:]]["uses"] += 1
        self.w._sync()
        self.assertEqual(self.w.publisher.gate()["active"], version)
        self.w.choose([picture], "rejected")
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertFalse(self.w.preview()["clips"])
        self.w.choose([self.clip], "approved")
        self.assertTrue(self.w.preview()["clips"])
        self.w.withdraw([picture])
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertEqual(self.w.preview()["clips"], [])

    def test_incomplete_run_and_damaged_file_are_not_eligible(self):
        self.w.close()
        with self.assertRaisesRegex(ValueError, "固定批次"):
            Workspace(self.plan, self.batch)
        self.w = Workspace(self.plan, self.batch, demo=True)
        missing = next(k for k in self.pictures if not self.w.image_path(k))
        self.w.catalog.media[missing[6:]]["unsafe"] = True
        self.w._sync()
        with self.assertRaisesRegex(ValueError, "历史缺图"):
            self.w.decide(self.pictures, ["replay"], "approved")
        self.assertTrue(all(not self.w.store.allowed(k, "replay") for k in self.pictures))

    def test_stop_failure_rolls_back_editor_changes(self):
        version = self.publish()
        before = self.w.store.revision
        with patch.object(self.w.publisher, "write", side_effect=OSError("演练：磁盘满")):
            with self.assertRaises(OSError):
                self.w.range(self.clip, "m1", "m5", ["m4"])
        self.reopen()
        self.assertEqual(self.w.store.revision, before)
        self.assertEqual(self.w.publisher.gate()["active"], version)
        self.assertEqual(self.w.store.resolutions("range"), {})
        self.assertEqual(self.w.index[self.clip]["payload"]["start"], "m0")

    def test_rule_change_revokes_old_pack_and_does_not_grant_new_identity(self):
        old = self.publish()
        self.w.close()
        data = load(self.batch / "identity.json")
        data["55505"] = dict(nickname="另一位", avatar=None)
        atomic(self.batch / "identity.json", data)
        audit = load(self.batch / "audit.json")
        atomic(self.batch / "audit.json", dict(audit, rules_sha256="new"))
        self.w = Workspace(self.plan, self.batch, demo=True)
        self.assertNotIn("55505", self.w.publisher.gate()["authors"])
        self.assertIsNone(self.w.publisher.gate()["active"])
        self.assertFalse(self.w.store.allowed(self.clip, "replay"))
        with self.assertRaises(ValueError):
            self.w.activate(old)

    def test_exclusion_rule_change_stops_even_a_stats_only_pack(self):
        self.w.activate(self.w.generate())
        self.w.rule = "changed"
        self.w._sync()
        self.assertIsNone(self.w.publisher.gate()["active"])

    def test_face_names_follow_verified_element_not_number(self):
        from scripts.yearbook.catalog import face_labels
        from scripts.yearbook.release import digest
        chunk = self.root / "source/chunks/c000001.jsonl"
        data = dict(id="m1", timestamp=123, sender=dict(uid="member"),
                    content={"elements": [dict(type="face", data=dict(id="1", name=n))
                                          for n in ("/微笑", "[笑]", "/敏感", "https://example.org")]})
        atomic(chunk, data)
        raw = chunk.read_bytes()
        audit: dict = dict(chunks=[dict(fileName=chunk.name, bytes=len(raw), count=1, startTsMs=123, endTsMs=123)],
                     files={chunk.name: digest(raw)})
        args = self.root / "source", audit, dict(aliases=["敏感"], exclude_uid="other"), {"m1": [(i, "1") for i in range(4)]}
        self.assertEqual(face_labels(*args), {("m1", 0): "[微笑]", ("m1", 1): "[笑]"})
        audit["files"][chunk.name] = "stale"
        with self.assertRaises(ValueError):
            face_labels(*args)

    def test_full_frame_and_metadata_validation(self):
        with self.assertRaises(OSError):
            public_image(b"not a png")
        png = io.BytesIO()
        im = Image.new("RGB", (5, 6), "gold")
        exif = Image.Exif()
        exif[270] = "private description"
        im.save(png, "PNG", exif=exif)
        data, thumb, animated = public_image(png.getvalue())
        self.assertFalse(animated)
        self.assertNotIn(b"private description", data + thumb)
