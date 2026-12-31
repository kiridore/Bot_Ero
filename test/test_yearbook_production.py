"""年度候选依据、可见范围和重算，不访问真实制作库。"""
import json

import pytest

from scripts.yearbook.demo import create_demo
from scripts.yearbook.edition_context import BookContext, candidate_token
from scripts.yearbook.production import _materials, _source, compare
from scripts.yearbook.release import atomic
from scripts.yearbook.workspace import Workspace


@pytest.fixture
def space(tmp_path):
    plan, run = create_demo(tmp_path)
    w = Workspace(plan, run, demo=True)
    try:
        yield w
    finally:
        w.close()


def offer(ctx, choice="蓝色", purpose="game"):
    return ctx.offer("game", "blue", "是哪种颜色", "蓝色或红色", ["m2"],
                     evidence={"choices": ["红色", choice]}, purpose=purpose)


def test_summary_counts_playable_questions_not_candidates(space):
    from scripts.yearbook.edition import coordinate

    result = coordinate(space, "calculate")
    summary = result["summary"]
    assert "至少 5 题开局" in summary and "综合 0、猜发言者 0、猜后续 0、猜月份 0、猜表情包 0" in summary
    assert "猜后续：文字 0、图片 0。" in summary
    assert "猜表情包：首发 0、最常用 0、冠军 0、次数 0、局部 0" in summary
    assert "个人挑战可开局：" in summary and "共 2 位发言者" in summary
    assert "5 题 " in summary and "10 题 0" in summary and "20 题 0" in summary
    assert all(account not in summary for account in space.identities)


def test_book_skips_link_message_without_changing_selection(tmp_path):
    from contextlib import closing
    from scripts.yearbook.production import book_selection

    plan, run = create_demo(tmp_path)
    path = run / "messages.jsonl"
    rows = [json.loads(s) for s in path.read_text(encoding="utf8").splitlines()]
    rows[2]["parts"][0]["text"] = "https://example.org/"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")
    with closing(Workspace(plan, run, demo=True)) as w:
        key = w.rows("clip")[0]["id"]
        w.range(key, "m0", "m4", ["m2", "m3"])
        w.choose([key], "approved")
        book = book_selection(w)
        kept = book.replay_rows(book.index[key])
        assert [r["id"] for r in kept] == ["m0", "m1", "m3", "m4"]
        assert kept[2]["break_before"] and book.hidden_quotes == {"m2"}
        assert not w.hidden_quotes and w.approved()["replay"] == [key]
        clip = book.preview()["clips"][0]
        assert clip["highlights"] == [clip["messages"][2]["id"]]
        assert not any(p["kind"] == "reply" for p in clip["messages"][2]["parts"])


def test_recompute_and_change_answer(space):
    ctx = _source(space, {})
    assert not offer(ctx)
    key, = ctx.candidates
    path = space.work / "items.json"
    data = dict(items=list(ctx.candidates.values()), batch=space.catalog.signature)
    atomic(path, data)
    assert len(compare(space, path)["新增"]) == 1
    space.import_candidates(path)
    assert not offer(_source(space, {}))
    space.decide([key], ["game"], "approved")
    before = _source(space, {})
    assert offer(before) and not offer(before, purpose="share")
    assert len(compare(space, path)["未变化"]) == 1
    space.import_candidates(path)
    assert offer(_source(space, {}))
    after = _source(space, {})
    assert not offer(after, "橙色")
    atomic(path, dict(data, items=list(after.candidates.values())))
    assert len(compare(space, path)["内容或依据变化"]) == 1
    space.import_candidates(path)
    assert space.store.state(key, "game") == "changed"
    assert not offer(_source(space, {}), "橙色")


def test_text_sources_do_not_admit_unrelated_images(space):
    clip = space.rows("clip")[0]
    ref, photo = clip["id"], clip["deps"][0]
    space.choose([ref], "approved")

    def questions(ctx):
        return [ctx.offer("game", title, title, "选项与揭晓", ["m0"], [ref, *extra],
                          purpose="game", evidence={"question": {"prompt": title}})
                for title, extra in (("文字", []), ("图片", [photo]))]

    ctx = _source(space, {})
    assert questions(ctx) == [False, False]
    path = space.work / "game.json"
    atomic(path, dict(items=list(ctx.candidates.values()), batch=space.catalog.signature))
    space.import_candidates(path)
    space.choose(list(ctx.candidates), "approved")
    ctx = _source(space, {})
    _materials(ctx, space, lambda *args: "avatar", lambda *_: pytest.fail("不能生成分享图"))
    assert ctx.game_clips["m0"] == ref and ctx.offline_clips
    assert not ctx.game_images and not ctx.offline_images and not ctx.media
    assert questions(ctx) == [True, False]
    space.choose([photo], "approved")
    assert questions(_source(space, {})) == [True, True]
    space.choose([photo], "rejected")
    assert questions(_source(space, {})) == [False, False]
    space.choose([ref], "approved")
    assert questions(_source(space, {})) == [True, False]
    space.withdraw([ref])
    assert questions(_source(space, {})) == [False, False]


def test_withdrawing_a_quote_tracks_the_source_not_the_column(space):
    from scripts.yearbook.production import build

    def compute():
        ctx = _source(space, {})
        build(ctx)
        return ctx

    ctx = compute()
    # 旧核算独立提报过同一条原句的两个栏目，保留旧指纹检验兼容性。
    from scripts.yearbook import personal_book
    old = _source(space, {})
    personal_book.build(old)
    first = next(k for k, row in ctx.candidates.items() if row["anchors"] == ["m0"]
                 and row["basis"].get("sender") == "55501")
    last = next(k for k, row in old.candidates.items() if row["anchors"] == ["m0"])
    ctx.candidates[last] = old.candidates[last]
    quotes = [first, last]
    assert first != last
    path = space.work / "items.json"
    atomic(path, dict(items=list(ctx.candidates.values()), batch=space.catalog.signature))
    space.import_candidates(path)
    clip = space.rows("clip")[0]["id"]
    space.decide([clip], ["replay", "offline", "game"], "approved")
    space.decide(quotes, ["excerpt"], "approved")
    space.decide([quotes[0]], ["excerpt"], "rejected")
    assert space.store.allowed(quotes[1], "excerpt")  # 仍保留另一栏的旧记录，但不允许它放行。
    assert "先翻开第一页" not in str(compute().people["55501"])
    space.decide([quotes[0]], ["excerpt"], "approved")
    assert "先翻开第一页" in str(compute().people["55501"]["B12"])
    assert any(quotes[1] in line for line in space.impact([quotes[0]]))
    space.withdraw([quotes[0]])
    assert set(quotes) <= space.withdrawals
    assert "先翻开第一页" not in str(compute().people["55501"])
    assert space.store.state(clip, "replay") == "changed"
    space.decide([clip], ["replay", "offline", "game"], "approved")
    visible = space.preview()["clips"][0]["messages"]
    assert "先翻开第一页" not in str(visible)
    assert all(p["kind"] != "reply" for p in visible[0]["parts"])
    ctx = _source(space, {})
    _materials(ctx, space, lambda *_: "avatar", lambda *_: "file")
    assert "m0" not in ctx.game_clips and "先翻开第一页" not in str(ctx.offline_clips)
    copy = space.index[quotes[1]]
    atomic(path, dict(items=[dict(category=copy["category"], id="same-quote", title="另一栏",
                                 **{k: copy["payload"][k] for k in ("text", "anchors", "basis")})],
                      batch=space.catalog.signature))
    space.import_candidates(path)
    assert "fun:same-quote" in space.withdrawals


def test_repeated_quotes_are_withdrawn_across_columns_and_reimport(space):
    from scripts.yearbook.language_book import build

    def compute():
        ctx = _source(space, {})
        for row in ctx.rows[:3]:
            row["parts"] = [dict(type="text", text="先翻开第一页。")]
        build(ctx)
        return ctx

    ctx = compute()
    repeat, = [k for k, row in ctx.candidates.items() if row["basis"].get("mode") == "连续复读"]
    assert ctx.candidates[repeat]["basis"]["quote_ids"] == ["m0", "m1", "m2"]
    personal, = [k for k, row in ctx.candidates.items()
                 if row["basis"].get("sender") == "55501" and row["basis"].get("quote_ids") == ["m0", "m2"]]
    assert "先翻开第一页。" in ctx.candidates[personal]["text"]
    path = space.work / "repeat.json"
    atomic(path, dict(items=list(ctx.candidates.values()), batch=space.catalog.signature))
    space.import_candidates(path)
    space.decide([repeat, personal], ["excerpt"], "approved")
    assert "先翻开第一页。" in str(compute().chapters["A07"])
    assert any(repeat in line for line in space.impact([personal]))
    space.withdraw([personal])
    assert repeat in space.withdrawals
    legacy = ctx.candidates[repeat]
    legacy["basis"].pop("quote_ids")
    atomic(path, dict(items=[dict(legacy, id="earlier")], batch=space.catalog.signature))
    space.import_candidates(path)
    assert "word:earlier" in space.withdrawals
    space.import_candidates(path)
    assert "先翻开第一页。" not in str(compute().chapters["A07"])


def test_retired_award_cannot_reappear_from_an_old_selection(space):
    token = candidate_token("award", "A11:R27")
    key = "award:" + token
    path = space.work / "retired.json"
    award = dict(category="award", id=token, title="旧奖", text="连续发言", anchors=["m0"])
    atomic(path, dict(batch=space.catalog.signature, items=[award]))
    space.import_candidates(path)
    assert key in space.index and all(row["id"] != key for row in space.rows("award"))
    with pytest.raises(ValueError, match="奖项已取消"):
        space.choose([key], "approved")
    space.store.decide([key], ["excerpt"], "approved")
    space.publisher.finish()
    space._refresh()
    assert space._state(key) == "approved"  # 保留旧库选择，不再交付此奖项。
    assert all(key not in items for items in space.approved().values())


def test_old_game_distractor_is_a_quote_not_a_statistic(space):
    def item(variant):
        return dict(category="game", id=variant, title="题干", text="选项", anchors=["m0", "m1", "m2", "m3", "m4"],
                    basis=dict(question=dict(variant=variant)))

    path = space.work / "earlier.json"
    source = dict(category="word", id="line", title="完整句", text="原话", anchors=["m4"], basis=dict(quote_ids=["m4"]))
    stem = dict(source, id="stem", anchors=["m0"], basis=dict(quote_ids=["m0"]))
    atomic(path, dict(batch=space.catalog.signature, items=[source, stem, item("text"), item("action"), item("first")]))
    before = {row["id"] for row in space.rows("game")}
    space.import_candidates(path)
    assert {row["id"] for row in space.rows("game")} == before | {"game:text", "game:first"}
    with pytest.raises(ValueError, match="行为后续"):
        space.choose(["game:action"], "approved")
    space.store.decide(["game:action"], ["game"], "approved")  # 旧工作台曾经选入
    space.publisher.finish()
    space._refresh()
    assert all("game:action" not in keys for keys in space.approved().values())
    space.withdraw(["word:line"])
    assert "game:text" in space.withdrawals
    assert space.withdrawals.isdisjoint({"game:first", "game:action"})
    space.withdraw(["word:stem"])
    assert "game:action" in space.withdrawals and "game:first" not in space.withdrawals


def test_reopen_reconciles_earlier_quote_removal_without_reimport(tmp_path):
    from contextlib import closing

    plan, run = create_demo(tmp_path)
    with closing(Workspace(plan, run, demo=True)) as old:
        path = old.work / "prior.json"
        game = dict(category="game", id="first", title="猜发言者", text="选项", anchors=["m0"],
                    basis=dict(question=dict(variant="speaker")))
        source = dict(category="word", id="line", title="完整句", text="原话", anchors=["m0"],
                      basis=dict(quote_ids=["m0"]))
        atomic(path, dict(batch=old.catalog.signature, items=[source, game, dict(game, id="other", anchors=["m1"])]))
        old.import_candidates(path)
        old.decide(["game:first", "game:other"], ["game"], "approved")
        # 旧版已保存撤下原话，但未识别同一题干。
        old.store.withdraw(["word:line"], quotes=["m0"])
        old.publisher.finish()
        assert old.store.allowed("game:first", "game")
        before = old.store.revision
    for _ in range(2):
        with closing(Workspace(plan, run, demo=True)) as work:
            assert "game:first" in work.withdrawals
            assert not work.store.allowed("game:first", "game")
            assert work.store.allowed("game:other", "game")
            assert work.store.revision == before + 1


def test_withdrawing_confirmed_image_family_stops_all_variants(space):
    images = [row["id"] for row in space.rows("image") if space.image_path(row["id"])]
    a, b, other = images
    space.group([a, b])
    space.decide(images, ["excerpt", "share", "offline", "game"], "approved")
    assert any(b in line for line in space.impact([a]))
    space.withdraw([a])
    assert {a, b} <= space.withdrawals
    assert other not in space.withdrawals
    ctx = _source(space, {})
    _materials(ctx, space, lambda *_: "media", lambda *_: "file")
    for output in (ctx.media, ctx.downloads, ctx.game_images, ctx.offline_images):
        assert set(output) == {other[6:]}

    from scripts.yearbook.museum_book import build

    # 展示许可变动不能把已确认 12 次的同图拆开，令 10 次的次名变成冠军。
    seed = ctx.rows[0]
    ctx.rows = [dict(seed, id=f"sticker-{i}", break_before=not i,
                     parts=[dict(type="image", subtype="sticker", key=key[6:])])
                for i, key in enumerate([a]*6 + [b]*6 + [other]*10)]
    build(ctx)
    assert sorted(sum(v["counts"].values()) for v in ctx.facts["museum"].values()) == [10, 12]
    visible, = ctx.museum
    assert visible.get("value") != "镇馆之宝"
    blocks = {b["key"]: b["items"] for b in ctx.chapters["A08"]["blocks"]}
    assert not blocks["champions"]
    assert blocks["wall"][0]["note"] == "当月第 2 名"


def test_collection_identifies_shared_algorithms(monkeypatch):
    from pathlib import Path
    from scripts.yearbook.production import algorithms

    before = algorithms()
    read = Path.read_bytes
    for module in ("production.py", "facts.py", "workspace.py", "catalog.py", "edition_context.py"):
        monkeypatch.setattr(Path, "read_bytes", lambda p: read(p) + (b"# changed" if p.name == module else b""))
        assert algorithms() != before, module


def test_changed_message_file_is_not_a_valid_recalculation(space):
    path = space.run_dir / "messages.jsonl"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="消息或统计内容已变"):
        _source(space, {})


def test_source_must_have_anchor_or_verifiable_reference(space):
    ctx = BookContext()
    for digest in ("", "xyz", "0" * 63):
        with pytest.raises(ValueError):
            ctx.offer("bot", "menu", "菜单", "第一版", evidence={"source": "history", "digest": digest})
    assert not ctx.offer("bot", "menu", "菜单", "第一版", evidence={"source":"history", "digest":"f" * 64})
    p = space.work / "items.json"
    atomic(p, dict(batch=space.catalog.signature, items=list(ctx.candidates.values())))
    space.import_candidates(p)
    data = json.loads(p.read_bytes())
    data["items"][0]["basis"]["source"] = "chat"
    atomic(p, data)
    with pytest.raises(ValueError):
        space.import_candidates(p)
