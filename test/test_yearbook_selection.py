"""Q157：旧版正选交接、一次决定与输出边界，全部为临时合成材料。"""
from contextlib import closing

import pytest

from scripts.yearbook.demo import create_demo
from scripts.yearbook.release import atomic
from scripts.yearbook.workspace import Workspace


def test_legacy_positive_selection_preserves_only_chosen_ranges(tmp_path):
    plan, run = create_demo(tmp_path)
    with closing(Workspace(plan, run, demo=True)) as old:
        # 原工具只写 replay；浏览、编辑范围或跳过都不代表选入。
        items = [dict(category="clip", id=f"stage-{i}", anchors=["m1", "m5"], highlights=["m3"])
                 for i in range(363)]
        path = tmp_path / "ranges.json"
        atomic(path, dict(batch=old.catalog.signature, items=items))
        old.import_candidates(path)
        clips = old.rows("clip")
        assert len(clips) == 364
        keys = [clips[i]["id"] for i in (0, 51, 363)]
        old.range(keys[0], "m0", "m2", ["m0", "m2"])
        old.range(clips[9]["id"], "m4", "m6", ["m5"])
        old.decide(keys, ["replay"], "approved")
        old.save_progress(dict(anchor=keys[-1], purpose="game", category="clip"))
        before = {k: old.index[k]["payload"] for k in keys}
        decisions, revision = old.store.statuses(), old.store.revision

    for _ in range(2):
        with closing(Workspace(plan, run, demo=True)) as new:
            assert {r["id"]: r["payload"] for r in new.rows("clip", status="approved")} == before
            assert len(new.rows("clip", status="pending")) == 361
            assert new.load_progress()["anchor"] == keys[-1]
            assert new.store.statuses() == decisions and new.store.revision == revision
            assert all(set(ids) == set(keys) for ids in new.approved().values())
            preview = new.preview()
            assert len(preview["clips"]) == 3
            assert sorted(len(c["highlights"]) for c in preview["clips"]) == [1, 1, 2]


def test_legacy_conflicts_and_non_replay_clips_are_not_published(tmp_path):
    plan, run = create_demo(tmp_path)
    with closing(Workspace(plan, run, demo=True)) as old:
        key = old.rows("clip")[0]["id"]
        old.decide([key], ["game", "offline"], "approved")
        assert not any(old.approved().values())
        old.decide([key], ["replay"], "approved")
        old.decide([key], ["share"], "rejected")
        old.decide(["word:0"], ["excerpt"], "approved")
        old.decide(["word:0"], ["offline"], "rejected")
    with closing(Workspace(plan, run, demo=True)) as w:
        assert not any(w.approved().values()) and not w.preview()["clips"]
        assert w.detail(key)["state"] == w.detail("word:0")["state"] == "rejected"
        with pytest.raises(ValueError):
            w.choose([key], "approved")
        w.choose([key, "word:0"], "pending")
        assert not any(w.approved().values())
        w.choose([key], "approved")
        assert all(ids == [key] for ids in w.approved().values())
        w.range(key, "m1", "m5", ["m2"])
        assert w.detail(key)["state"] == "changed" and not any(w.approved().values())


def test_one_decision_for_independent_content_and_no_automatic_dependencies(tmp_path):
    plan, run = create_demo(tmp_path)
    with closing(Workspace(plan, run, demo=True)) as w:
        pic = next(item["id"] for item in w.rows("image") if item["payload"]["path"])
        ids = ["word:0", "fun:2", "award:3", "bot:5", pic]
        w.choose(ids + ["game:4"], "approved")
        assert all(len(row) == 1 for row in w.store.statuses().values())
        uses = w.approved()
        assert not uses["replay"] and "game:4" in uses["game"]
        for p in ("excerpt", "share", "offline"):
            assert set(uses[p]) == set(ids)
        w.choose([pic, "award:3"], "rejected")
        assert all(not {pic, "award:3"}.intersection(ids) for ids in w.approved().values())
        w.choose([pic], "pending")
        assert all(pic not in ids for ids in w.approved().values())
        w.withdraw(["word:0"])
        with pytest.raises(ValueError):
            w.choose(["word:1", "word:0"], "approved")
        assert w.detail("word:1")["state"] == "pending"


def test_legacy_conflicting_selection_stops_active_pack_on_reopen(tmp_path):
    plan, run = create_demo(tmp_path)
    with closing(Workspace(plan, run, demo=True)) as old:
        key = old.rows("clip")[0]["id"]
        old.decide([key], ["replay"], "approved")
        old.decide([key], ["offline"], "rejected")
        # 模拟旧版允许同一项仅在回放中发布的记录。
        from unittest.mock import patch
        with patch.object(old, "approved", return_value={"replay": [key]}):
            version = old.generate()
        with patch.object(old.publisher, "selection_matches", return_value=True):
            old.activate(version)
    with closing(Workspace(plan, run, demo=True)) as w:
        assert w.publisher.gate()["active"] is None
        with pytest.raises(ValueError, match="失效"):
            w.activate(version)


@pytest.mark.parametrize("start, valid", [("m0", False), ("m1", True)])
def test_legacy_package_must_have_trimmed_excluded_personal_line(tmp_path, start, valid):
    from unittest.mock import patch

    plan, run = create_demo(tmp_path)
    with closing(Workspace(plan, run, demo=True)) as old:
        key = old.rows("clip")[0]["id"]
        old.range(key, start, "m3", ["m1"])
        old.decide([key], ["replay"], "approved")
        path = tmp_path / "prior.json"
        atomic(path, dict(batch=old.catalog.signature, items=[
            dict(category="word", id="prior", title="本人完整句", text="先翻开第一页。", anchors=["m0"],
                 basis=dict(sender="55501", quote_ids=["m0"]))]))
        old.import_candidates(path)
        old.decide(["word:prior"], ["excerpt"], "rejected")
        # 旧包不识别跨栏目原话排除，生成时未作这层裁剪。
        with patch.object(old, "hidden_quotes", set()):
            version = old.generate()
            old.activate(version)
    with closing(Workspace(plan, run, demo=True)) as w:
        assert bool(w.publisher.gate()["active"]) == valid
        if not valid:
            with pytest.raises(ValueError, match="失效"):
                w.activate(version)
            w.activate(w.generate())
    with closing(Workspace(plan, run, demo=True)) as w:
        assert w.publisher.gate()["active"]
        assert "先翻开第一页" not in str(w.preview())


def test_global_picture_exclusion_and_interrupted_selection(tmp_path):
    plan, run = create_demo(tmp_path)
    with closing(Workspace(plan, run, demo=True)) as w:
        clip = w.rows("clip")[0]
        key, pic = clip["id"], clip["deps"][0]
        w.decide([key], ["replay"], "approved")
        version = w.generate()
        w.activate(version)
        stop = w.publisher.stop_if_affected

        def interrupt(affected, revision):
            stop(affected, revision)
            raise OSError("尚未提交")

        w.store.before_change = interrupt
        with pytest.raises(OSError):
            w.choose([pic], "rejected")
    with closing(Workspace(plan, run, demo=True)) as w:
        assert not w.publisher.gate()["active"]
        assert "排除" in w.pending_summary()[0]
        w.reconcile()
        assert w.detail(pic)["state"] == "rejected"
        assert w.detail(key)["state"] == "changed"
        assert not any(w.approved().values())
        w.choose([key], "approved")
        assert all(key in ids and pic not in ids for ids in w.approved().values())
        assert all(p.get("key") != pic[6:] for row in w.replay_rows(w.index[key]) for p in row["parts"])
        with pytest.raises(ValueError):
            w.activate(version)
        w.choose([pic], "pending")
        assert not any(w.approved().values())
