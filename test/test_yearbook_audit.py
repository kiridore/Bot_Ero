"""AC-01/02：同源分片、只读差异和不可核实的旧证据。仅合成数据。"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.prepare_yearbook import dump, prepare
from scripts.yearbook.audit import REPORT, verify
from test import test_yearbook as sample


def fixture(test):
    src = sample.YearbookTest()
    src.setUp()
    test.addCleanup(src.doCleanups)
    return src


def baseline(src):
    prepare(src.plan, src.output)
    prior = src.root / "prior"
    prior.mkdir()
    for name in ("messages.jsonl", "audit.json"):
        shutil.copy(src.output / name, prior / name)
    return prior


def load(path):
    return json.loads(path.read_bytes())


def signature(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.s = fixture(self)

    def test_direct_command_repeated_sequence_edges_and_cutoff(self):
        s = self.s
        s.add("alice", sample.text("left duplicate"), seq=2)
        s.add("alice", sample.text("right"), seq=8)
        s.add("alice", sample.text("right duplicate"), seq=8)
        s.add("private", sample.text("redacted"), seq=9)
        s.rows[-1]["timestamp"] += 421
        s.export()
        script = Path(__file__).resolve().parents[1] / "scripts/prepare_yearbook.py"
        subprocess.run([sys.executable, str(script), str(s.plan), str(s.output)], cwd=s.root, check=True)
        prior = s.root / "prior"
        shutil.copytree(s.output, prior)
        run = verify(s.plan, s.output, prior)
        audit = load(run / "audit.json")
        self.assertTrue(audit["verified"])
        self.assertEqual(audit["input_sha256"], hashlib.sha256(s.plan.read_bytes()).hexdigest())
        names = ("messages.jsonl", "identity.json", "media.jsonl", "priority.jsonl", "review_ids.txt",
                 "evidence.jsonl", "stats.json", "gaps.json")
        self.assertEqual(audit["outputs"], {name: hashlib.sha256((run / name).read_bytes()).hexdigest() for name in names})
        self.assertFalse(audit["fixed_2026"])
        self.assertEqual(audit["cutoff_ms"], s.rows[-1]["timestamp"])
        self.assertEqual(load(run / "stats.json")["cutoff_ms"], audit["cutoff_ms"])
        gap, = load(run / "gaps.json")
        self.assertEqual(gap["unseen"], 5)
        self.assertEqual([x["id"] for x in gap["left"] + gap["right"]], ["2", "3", "4", "5"])
        self.assertEqual(gap["right_ms"], s.rows[3]["timestamp"])
        source = (s.chunks / "c000002.jsonl").read_bytes().splitlines(keepends=True)
        self.assertEqual(gap["right"][0]["sha256"], hashlib.sha256(source[1]).hexdigest())
        self.assertEqual(audit["chunks"][1]["last"]["sha256"], hashlib.sha256(source[-1]).hexdigest())
        self.assertEqual([m["break_before"] for m in sample.read_lines(run / "messages.jsonl")],
                         [True, False, False, True, False])
        self.assertNotIn("duplicate", (run / REPORT).read_text(encoding="utf-8"))

    def test_multi_reply_ancestor_and_equal_counts_are_not_equal_sets(self):
        s = self.s
        parent = s.add("alice", sample.text("parent"))
        bad = {"type": "reply", "data": {**parent["data"], "messageId": "5", "senderUin": "999", "timestamp": 1}}
        child = s.add("alice", parent, sample.text("private message body"), bad)
        s.add("alice", child)
        s.add("alice", sample.text("other"))
        s.add("alice", sample.text("more"))
        s.add("private", sample.text("blocked"))
        s.export()
        prior = baseline(s)
        rows = sample.read_lines(prior / "messages.jsonl")
        rows[1]["break_before"] = True
        rows[2]["parts"] = [{"type": "text", "text": "old only"}]
        rows[3:] = [dict(rows[2], id=str(i), ms=s.rows[i-1]["timestamp"], parts=p) for i, p in (
            (4, [{"type": "reply", "id": "3"}, {"type": "text", "text": "old"}, {"type": "reply", "id": "3"}]),
            (5, [{"type": "reply", "id": "4"}]))]
        (prior / "messages.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        unchanged = {d: signature(d) for d in (s.output, s.chunks.parent, prior)}
        run = verify(s.plan, s.output, prior)
        audit = load(run / "audit.json")
        a = audit["comparisons"]["prior_to_batch"]
        self.assertEqual(a, dict(added=2, removed=2, changed=1, break_only=1, replies_removed=3, reply_messages=2))
        self.assertEqual(audit["replies"], dict(elements=3, messages=2, invalid=2))
        records = {e["id"]: e for e in sample.read_lines(run / "evidence.jsonl")}
        first, second = records["4"]["replies"]
        self.assertTrue(first["earlier"])
        self.assertIsNone(first["current"]["first_invalid"])
        self.assertEqual(second["index"], 2)
        self.assertFalse(any(second[k] for k in ("id_match", "sender_match", "second_match")))
        self.assertEqual(records["5"]["replies"][0]["original"]["first_invalid"], "4")
        for path, before in unchanged.items():
            self.assertEqual(before, signature(path))
        self.assertNotIn("private message body", (run / "evidence.jsonl").read_text(encoding="utf-8"))
        plan = load(s.plan)
        plan["aliases"].append("parent")
        dump(s.plan, plan)
        changed = verify(s.plan, s.output, prior)
        self.assertEqual(load(changed / "audit.json")["prior_only_reasons"], audit["prior_only_reasons"])
        self.assertNotIn("3", {r["id"] for r in sample.read_lines(changed / "messages.jsonl")})

    def test_legacy_reproduction_before_rule_correction_and_no_reuse_after_tampering(self):
        s = self.s
        s.add("private", sample.text("hidden"))
        s.export()
        prior = baseline(s)
        path = s.output / "audit.json"
        audit = load(path)
        for field in ("rules_sha256", "media_links_sha256", "input_sha256"):
            audit.pop(field)
        dump(path, audit)
        original = verify(s.plan, s.output, prior)
        self.assertTrue(load(original / "audit.json")["reproduced"])
        plan = load(s.plan)
        plan["aliases"].append("hello")
        dump(s.plan, plan)
        corrected = verify(s.plan, s.output, prior)
        self.assertFalse(load(corrected / "audit.json")["reproduced"])
        self.assertEqual([r["id"] for r in sample.read_lines(corrected / "messages.jsonl")], ["1"])
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "复现结果"):
            verify(s.plan, s.output, prior)

    def test_missing_old_audit_or_unproven_id_blocks_completion(self):
        s = self.s
        s.add("private", sample.text("hidden"))
        s.export()
        prior = baseline(s)
        (prior / "audit.json").unlink()
        with self.assertRaisesRegex(ValueError, "旧证据不足"):
            verify(s.plan, s.output, prior)
        dump(prior / "audit.json", {"kept": 2})
        path = prior / "messages.jsonl"
        path.write_bytes(path.read_bytes().replace(b'"id":"2"', b'"id":"999"'))
        with self.assertRaisesRegex(ValueError, "未决"):
            verify(s.plan, s.output, prior)
        self.assertFalse(list((s.root / "work/runs").iterdir()))
        reports = [p.read_text(encoding="utf-8") for p in (s.root / "work/failed").rglob(REPORT)]
        self.assertEqual(len(reports), 2)
        self.assertTrue(any("999" in text for text in reports))

    def test_digest_drift_and_identity_conflict(self):
        s = self.s
        s.add("private", sample.text("hidden"))
        s.export()
        prior = baseline(s)
        chunk = s.chunks / "c000001.jsonl"
        chunk.write_bytes(chunk.read_bytes().replace(b"hello", b"jello"))
        with self.assertRaisesRegex(ValueError, "变化|摘要"):
            verify(s.plan, s.output, prior)
        s.rows[1]["sender"]["uin"] = "10001"
        s.export()
        with self.assertRaisesRegex(ValueError, "映射不唯一"):
            prepare(s.plan, s.root / "new")

    def test_aliases_interruption_and_original_review_set(self):
        s = self.s
        s.add("private", sample.text("blocked"), seconds=660)
        s.export()
        prior = baseline(s)
        with self.assertRaisesRegex(ValueError, "目录冲突"):
            verify(s.plan, s.output, s.output / ".." / "result")
        with self.assertRaisesRegex(ValueError, "目录冲突"):
            prepare(s.plan, s.chunks / "out")
        before = signature(s.output)
        with patch("scripts.yearbook.facts.build_facts", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            verify(s.plan, s.output, prior)
        self.assertFalse(list((s.root / "work/runs").iterdir()))
        self.assertEqual(signature(s.output), before)
        (s.output / "review_ids.txt").write_text("1\n", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "隔离集合"):
            verify(s.plan, s.output, prior)
        os.link(prior / "audit.json", s.root / "duplicate")
        with self.assertRaisesRegex(ValueError, "独立"):
            verify(s.plan, s.output, prior)

    def test_manifest_mutation_mid_scan_is_rejected(self):
        s = self.s
        s.add("private", sample.text("hidden"))
        s.export()
        prior = baseline(s)
        path = s.chunks.parent / "manifest.json"
        with patch("scripts.yearbook.facts.build_facts", side_effect=lambda *a, **k: path.write_bytes(b"{}")):
            with self.assertRaisesRegex(ValueError, "变化"):
                verify(s.plan, s.output, prior)
        self.assertFalse(list((s.root / "work/runs").iterdir()))
