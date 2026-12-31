"""Q157：旧版正选交接、一次决定与输出边界，全部为临时合成材料。"""
from contextlib import closing

import pytest

from scripts.yearbook.demo import create_demo
from scripts.yearbook.production import _materials, _source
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
            ctx = _source(new, {})
            _materials(ctx, new, lambda *_: "avatar", lambda *_: pytest.fail("不是独立馆藏"))
            assert set(ctx.game_clips) == {f"m{i}" for i in range(6)}
            assert "先翻开第一页" in str(ctx.offline_clips) and "一起散步" not in str(ctx.offline_clips)
            assert not ctx.game_images and not ctx.offline_images and not ctx.media
            assert ctx.stats["everyone"]["messages"] == 8


def test_exact_personal_quotes_reuse_only_visible_selected_lines(tmp_path):
    from scripts.yearbook.production import build

    plan, run = create_demo(tmp_path)
    with closing(Workspace(plan, run, demo=True)) as w:
        key = w.rows("clip")[0]["id"]
        w.range(key, "m0", "m1", ["m0"])
        w.decide([key], ["replay"], "approved")

        def read():
            ctx = _source(w, {})
            _materials(ctx, w, lambda *_: "avatar", lambda *_: "file")
            build(ctx)
            return ctx

        ctx = read()
        for page in ("B06", "B12"):
            assert "先翻开第一页" in str(ctx.people["55501"][page])
            assert "先翻开第一页" not in str(ctx.people["55502"][page])
            assert "先翻开第一页" not in str(ctx.people[""][page])
        assert all("先翻开第一页" not in item["text"] for item in ctx.candidates.values())
        assert "一起散步" not in str(ctx.people)
        w.choose([key], "pending")
        plain = read()
        assert "先翻开第一页" not in str(plain.people)
        ids = [k for k, row in plain.candidates.items() if "先翻开第一页" in row["text"]]
        assert len(ids) == 1  # 同一条原话在 B06 和 B12 共用，不按栏目重复提报。
        path = tmp_path / "quotes.json"
        atomic(path, dict(batch=w.catalog.signature, items=[plain.candidates[k] for k in ids]))
        w.import_candidates(path)
        w.choose(ids, "approved")
        chosen = read()
        for page in ("B06", "B12"):
            assert "先翻开第一页" in str(chosen.people["55501"][page])
        w.choose([key], "approved")
        w.activate(w.generate())
        w.choose(ids, "rejected")
        assert w.detail(key)["state"] == "changed"
        assert not w.publisher.gate()["active"]
        w.choose([key], "approved")
        excluded = read()
        assert "先翻开第一页" not in str(excluded.people)
        assert "先翻开第一页" not in str(excluded.offline_clips)
        assert "m0" not in excluded.game_clips and excluded.stats["everyone"]["messages"] == 8
        visible, = w.preview()["clips"]
        assert not visible["highlights"] and len(visible["messages"]) == 1
        assert all(part["kind"] != "reply" for part in visible["messages"][0]["parts"])
        w.activate(w.generate())
        w.choose(ids, "pending")
        assert not w.publisher.gate()["active"] and not w.preview()["clips"]
        assert "先翻开第一页" not in str(read().people)


@pytest.mark.parametrize("column", ["本人最长消息", "本人完整句", "个人年初与年末 · 代表发言"])
def test_old_personal_line_chosen_in_any_column_is_used_once(tmp_path, column):
    from scripts.yearbook.catalog import fingerprint
    from scripts.yearbook.production import build

    plan, run = create_demo(tmp_path)
    text = "先翻开第一页。"
    with closing(Workspace(plan, run, demo=True)) as w:
        ctx = _source(w, {})
        msg = ctx.rows[0]
        uid = msg["sender"]
        # 还原旧版按栏目分别保存的三行，而非用新版去重后的候选冒充旧输入。
        for scope in ("本人最长消息", "本人完整句"):
            ctx.offer("word", f"language:{scope}:{uid}:{text}", scope, f"仅本人 · 1 次 · 完整原话：{text}", ["m0"],
                      evidence=dict(scope=scope, quote_ids=["m0"], hits_sha256=fingerprint(["m0"]), sender=uid))
        ctx.offer("fun", "personal:bookend:m0", "个人年初与年末 · 代表发言", text, ["m0"],
                  evidence=dict(quote_ids=["m0"], sender=uid, ms=msg["ms"], first="m0", last="m6"))
        key, = [k for k, row in ctx.candidates.items() if row["title"] == column]
        src = tmp_path / "earlier.json"
        atomic(src, dict(batch=w.catalog.signature, items=list(ctx.candidates.values())))
        w.import_candidates(src)
        w.decide([key], ["excerpt"], "approved")
        revision = w.store.revision

    with closing(Workspace(plan, run, demo=True)) as w:
        current = _source(w, {})
        build(current)
        for page in ("B06", "B12"):
            assert text in str(current.people[uid][page])
        assert [k for k, row in current.candidates.items() if text in row["text"]] == [key]
        assert text not in str(current.people["55502"]) and text not in str(current.people[""])
        assert w.store.revision == revision
        bad = dict(ctx.candidates[key], text="不是那条原句")
        atomic(src, dict(batch=w.catalog.signature, items=[bad]))
        w.import_candidates(src)
        w.choose([key], "approved")
        unverified = _source(w, {})
        build(unverified)
        assert text not in str(unverified.people)


def test_summary_includes_overlapping_selected_clips(tmp_path):
    from scripts.yearbook.edition import coordinate

    with closing(Workspace(*create_demo(tmp_path), demo=True)) as w:
        path = tmp_path / "overlap.json"
        atomic(path, dict(batch=w.catalog.signature, items=[
            dict(category="clip", id="copy", anchors=["m0", "m7"], highlights=["m0"])]))
        w.import_candidates(path)
        w.choose([item["id"] for item in w.rows("clip")], "approved")
        assert len(w.preview()["clips"]) == 2
        assert "选入回放 2 段" in coordinate(w, "calculate")["summary"]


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
        ctx = _source(w, {})
        _materials(ctx, w, lambda *_: "image", lambda *_: "file")
        assert set(ctx.downloads) == set(ctx.game_images) == set(ctx.offline_images) == {pic[6:]}
        assert not ctx.game_clips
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
