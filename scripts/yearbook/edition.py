"""整本年报：核算、预览、生成、导出是互不替代的本地操作。"""
import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path

from core.yearbook_format import ASSET, EXPORT, MEDIA, PAGES, REPORT, STORED, TEMPLATES, book_files, pictures
from scripts.prepare_yearbook import checked, disjoint, folded, require
from scripts.yearbook import production
from scripts.yearbook.production import compare
from scripts.yearbook.release import atomic, digest, load, opaque, safe_file
from webapp.yearbook.edition_models import ChapterContent, Edition, Item, PersonalContent


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def _audit_text(value, accounts, aliases):
    if isinstance(value, str):
        if ASSET.fullmatch(value) or value.startswith((MEDIA, EXPORT)):
            return
        require(not re.search(r"u_[\w-]{12,}|https?://|(?:file|data|javascript):|\d{9,}", value, re.I)
                and not any(uid in value for uid in accounts), "正文存在不可展示的账号或原始地址")
        if aliases:
            normalized = folded(value)
            require(not any(alias in normalized for alias in aliases), "正文需复核，不能出包")
    elif isinstance(value, dict):
        for child in value.values():
            _audit_text(child, accounts, aliases)
    elif isinstance(value, list):
        for child in value:
            _audit_text(child, accounts, aliases)


def _receipt(workspace):
    return dict(batch=workspace.catalog.signature, rule=workspace.rule, review=workspace.store.revision,
                change=workspace.store.change_id, gate=workspace.publisher.ready()["serial"])


class _Book:
    def __init__(self, workspace, folder, preview, sources):
        self.w = workspace
        self.folder = folder
        self.preview = preview
        self.sources = sources
        self.receipt = _receipt(workspace)
        self.clips = defaultdict(list)
        self.people = {}
        self.summary = ""

    def context(self, put_media, put_file):
        ctx = production._source(self.w, self.sources)
        # 章节仍跳到最后一段；出题还要知道哪些重叠片段能提前揭晓答案。
        ctx.clips = {mid: keys[-1] for mid, keys in self.clips.items()}
        ctx.other_clips = {mid: keys[:-1] for mid, keys in self.clips.items() if len(keys) > 1}
        production._materials(ctx, self.w, put_media, put_file)
        production.build(ctx)
        self.summary = production.record(ctx, self.folder, self.w.rule)
        return ctx

    def write(self, stage, manifest, authors, dependencies, save):
        from core.yearbook_format import SCORE_SHEET
        from scripts.yearbook.keepsakes import build as keepsakes, score_sheet

        def put_media(raw, mime):
            key = opaque()
            save("media/" + key, raw)
            manifest["media"][key] = mime
            return MEDIA + key

        def put_file(raw):
            key = opaque()
            save("exports/" + key, raw)
            return key

        ctx = self.context(put_media, put_file)
        self.people = {uid: opaque() for uid in ctx.stats["people"]}
        require(set(ctx.chapters) == set(STORED) and set(ctx.people) == {*self.people, ""}, "缺少主题或个人报告")
        aliases = {folded(x) for x in self.w.config.get("aliases", [])} - {""}
        references = defaultdict(list)

        def public(path, obj):
            _audit_text(obj, self.w.identities, aliases)
            for url in set(pictures(obj)):
                asset = url[len(MEDIA):]
                require(asset in manifest["media"], "正文引用了不存在的图片")
                references[asset].append(path)
            save(path, _json(obj))

        manifest["format"] = 3
        if self.preview or self.w.demo:
            manifest["preview_only"] = True
        header = Edition(name="板油还不可以休息哦 · 2026 年度回顾", revision=manifest["revision"],
                         chapters=list(PAGES), cutoff_ms=manifest["cutoff_ms"], notice="")
        public("book.json", header.model_dump())
        for chapter, doc in ctx.chapters.items():
            require(ChapterContent.model_validate(doc).key == chapter, "章节键不一致")
            public(f"chapters/{chapter}.json", doc)
        for key, entry in ctx.entries.items():
            require(ASSET.fullmatch(key) and ChapterContent.model_validate(entry).key in ("T04", "T05"),
                    "无效的展示条目")
            public(f"entries/{key}.json", entry)
        for item in ctx.museum:
            require(Item.model_validate(item).entry in ctx.entries, "无效藏品")
        public("museum.json", ctx.museum)
        for uid, person in [*self.people.items(), ("", "guest")]:
            pages = ctx.people[uid]
            profile = dict(nickname=ctx.names.get(uid, ""), avatar=ctx.avatars.get(uid, ""),
                           titles=[], templates=list(TEMPLATES), pages=[pages[k] for k in REPORT])
            PersonalContent.model_validate(profile)
            public(f"people/{person}.json", profile)
            usage = ctx.facts.get("bot_usage", {}).get(uid, {})
            if usage:
                require(ChapterContent.model_validate(usage).key == "C02", "小埃个人数据未对齐")
            public(f"usage/{person}.json", usage)
        save("media-index.json", _json(references))
        shared = {ctx.media[k] for k in ctx.downloads} | set(ctx.avatars.values())
        shared.update(ctx.thumbs[k] for k in ctx.downloads)

        def read_shareable(url):
            require(url in shared, "该图未获准传播")
            name = "media/" + url[len(MEDIA):]
            data = safe_file(stage, name).read_bytes()
            require(digest(data) == manifest["files"][name], "分享图内容已变")
            return data

        save(SCORE_SHEET, score_sheet())
        works = keepsakes(ctx, put_file, read_shareable)
        for uid, person in [*self.people.items(), ("", "guest"), ("*", "public")]:
            for dataset, records in (("souvenirs", works), ("questions", ctx.facts["questions"])):
                items = records.get(uid, [])
                _audit_text(items, self.w.identities, aliases)
                save(f"{dataset}/{person}.json", _json(items))
        for key, raw in ctx.facts.get("question_assets", {}).items():
            require(ASSET.fullmatch(key), "题库图编号错误")
            save("questions/media/" + key, raw)
        save("images.json", _json(ctx.facts["image_exports"]))
        # 用途并集仅用于失效追踪，从不据此扩大某个用途。
        dependencies.update(key for ids in ctx.approved.values() for key in ids)
        require(set(manifest["files"]) == book_files(manifest["files"], self.people.values()) |
                {"stats.json", *(f"media/{k}" for k in manifest["media"]), *(f"clips/{k}.json" for k in manifest["clips"])},
                "发布文件不完整")

    def finish(self, stage, manifest, authors, dependencies):
        require(_receipt(self.w) == self.receipt, "核算期间审核状态改变")
        atomic(stage / "manifest.json", manifest)
        transfer = dict(year=2026, group_id=manifest["group_id"], active=manifest["revision"],
                        manifest_sha256=digest((stage / "manifest.json").read_bytes()),
                        review=manifest["review"], authors=authors, people=self.people)
        if self.preview:
            reader = self.folder / "reader"
            target = reader / "releases" / manifest["revision"]
            target.parent.mkdir(parents=True)
            stage.rename(target)
            gate = {k: v for k, v in transfer.items() if k != "review"}
            atomic(reader / "gate.json", dict(gate, serial=1, min_review=manifest["review"], pending=None))
        else:
            stage.rename(self.folder / "release")
            atomic(self.folder / "transfer.json", transfer)
            atomic(self.folder / "ready.json", dict(self.receipt, dependencies=sorted(dependencies),
                   metrics=digest((self.folder / "metrics.json").read_bytes()),
                   transfer=digest((self.folder / "transfer.json").read_bytes())))


def _origin(workspace, version):
    if not isinstance(version, str) or not ASSET.fullmatch(version):
        raise ValueError("请选择正式版次")
    require(not workspace.demo, "演练包仅可本机预览")
    folder = checked(workspace.work / "editions" / version)
    receipt = load(safe_file(folder, "ready.json"))
    state = _receipt(workspace)
    require(all(receipt[k] == v for k, v in state.items()), "选材已变，请重新生成")
    transfer = safe_file(folder, "transfer.json").read_bytes()
    require(digest(transfer) == receipt["transfer"], "交付映射已变")
    record = json.loads(transfer)
    raw = safe_file(folder / "release", "manifest.json").read_bytes()
    require(digest(raw) == record["manifest_sha256"], "正式包清单已变")
    manifest = json.loads(raw)
    require(manifest["format"] == 3 and record["active"] == manifest["revision"] == folder.name
            and not manifest.get("preview_only"), "不是指定的正式包")
    return folder, receipt, transfer, raw, manifest


def _export(workspace, version, target):
    require(target and not Path(target).exists(), "请指定不存在的导出目录")
    target = checked(target)
    disjoint(target, workspace.work, workspace.root)
    for private in (workspace.source, (workspace.plan.parent / workspace.config["qq_cache"]).resolve()):
        disjoint(target, private)
    state = _receipt(workspace)
    folder, _, transfer, raw, manifest = _origin(workspace, version)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "result"
        release = stage / "release"
        release.mkdir(parents=True)
        for name, expected in manifest["files"].items():
            data = safe_file(folder / "release", name).read_bytes()
            require(digest(data) == expected, "成品文件损坏，不能导出")
            path = release / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (release / "manifest.json").write_bytes(raw)
        (stage / "transfer.json").write_bytes(transfer)
        with workspace.store.lock:
            require(not target.exists() and state == _receipt(workspace), "目标已存在或选材状态已变")
            stage.rename(target)
    return dict(path=str(target), summary="已导出。请单独核对 transfer.json SHA-256：" + digest(transfer),
                candidates="", version="")


def coordinate(workspace, action, *, sources=None, version=None, target=None):
    workspace._check()
    directory = checked(workspace.work / "editions")
    if action == "export":
        return _export(workspace, version, target)
    require(action in ("calculate", "preview", "generate"), "不支持此操作")
    folder = directory / opaque()
    folder.mkdir(parents=True)
    original_hidden = workspace.hidden_quotes
    workspace = production.book_selection(workspace)
    skipped = len(workspace.hidden_quotes - original_hidden)
    book = _Book(workspace, folder, action == "preview", sources)
    if action == "calculate":
        for key in workspace.approved()["replay"]:
            if key.startswith("clip:"):
                for row in workspace.replay_rows(workspace.index[key]):
                    book.clips[row["id"]].append(key)
        # 临时引用不属于读者包，也不写入候选证据。
        book.context(lambda raw, mime: MEDIA + digest(raw)[:32], lambda raw: digest(raw)[:32])
        require(book.receipt == _receipt(workspace), "选材状态已变，请重新核算")
        result = ""
    else:
        result = workspace.publisher.build(workspace, edition=book)
    if skipped:
        book.summary += f"\n选段内有 {skipped} 条原消息含疑似账号或地址，整本不展示；原选择与全年统计不变。"
    return dict(path=str(folder), summary=book.summary, version=result if action == "generate" else "",
                candidates=str(folder / "candidates.json") if action == "calculate" else "")
