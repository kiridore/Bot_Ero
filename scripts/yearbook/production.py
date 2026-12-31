"""制作机年度核算。输入始终是已核验批次；证据和账号不属于对外正文。"""
import hashlib
import json
from collections import Counter
from copy import copy
from pathlib import Path

from core.yearbook_format import EXPORT, MEDIA
from scripts.prepare_yearbook import checked, emit, local, require
from scripts.yearbook.catalog import excerpt, fingerprint
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.release import atomic, digest, display, load, opaque, public_image, safe_file
from scripts.yearbook.workspace import AUDITED_FILES


def compare(workspace, path):
    data = load(checked(path))
    require(data["batch"] == workspace.catalog.signature, "候选批次不符")
    result = {"新增": [], "内容或依据变化": [], "未变化": []}
    seen = set()
    for row in data["items"]:
        clip = row["category"] == "clip"
        key = ("clip:custom-" if clip else row["category"] + ":") + row["id"]
        require(key not in seen, "重复候选")
        seen.add(key)
        current = workspace.index.get(key)
        if not current:
            status = "新增"
        else:
            p = current["payload"]
            if clip:
                same = ([p["start"], p["end"]] == row["anchors"]
                        and p["highlights"] == row.get("highlights", []))
            elif "basis" in row:
                same = fingerprint(row) == p.get("signature")
            else:
                same = (all(row.get(k) == p.get(k) for k in ("text", "title", "metric", "answer", "day"))
                        and row.get("anchors", []) == p.get("anchors") and sorted(row.get("deps", [])) == current["deps"])
            status = "未变化" if same else "内容或依据变化"
        result[status].append(f"{row.get('title', '聊天片段')} · {key}")
    return result


def _family(ctx, workspace):
    def name(key):
        item = workspace.index[key]
        if key.startswith("image:"):
            return key[6:]
        return (item["payload"].get("basis") or {}).get("word", item["title"])

    for key, group in workspace.store.resolutions("family").items():
        if not group or key not in workspace.index or workspace.index[key]["payload"].get("family") != group:
            continue
        # 撤下阻止整组图片出现在成品中，不改变同图发送次数和年度名次。
        if not key.startswith("image:") and workspace.withdrawals.intersection(group["ids"]):
            continue
        target = ctx.image_groups if key.startswith("image:") else ctx.word_groups
        target[name(key)] = name(group["ids"][0])


def book_selection(workspace):
    """整本只隐藏原文本身不宜展示的消息，不写回选择；拼接后的校验仍由发布器执行。"""
    hidden = set()
    for key in workspace.approved()["replay"]:
        for row in workspace.checked_clip(workspace.index[key]):
            for part in row["parts"]:
                if part["type"] == "text":
                    try:
                        display(part["text"], workspace.identities)
                    except ValueError:
                        hidden.add(row["id"])
                        break
    book = copy(workspace)
    book.hidden_quotes = workspace.hidden_quotes | hidden
    return book


def _source(workspace, sources):
    hashes = {}
    for name in AUDITED_FILES:
        with safe_file(workspace.run_dir, name).open("rb") as f:
            hashes[name] = hashlib.file_digest(f, "sha256").hexdigest()
    require(workspace.demo or hashes == {k: workspace.audit["outputs"][k] for k in AUDITED_FILES},
            "核验文件有变化，须重新复核")
    stats = load(safe_file(workspace.run_dir, "stats.json"))
    require(workspace.catalog.signature == hashes["messages.jsonl"] and workspace.catalog.stats_hash == hashes["stats.json"],
            "消息或统计内容已变")
    # P0 的 batch 混合了审计、媒体与消息；工作台导入只认消息文件本身。
    stats["messages_sha256"] = hashes["messages.jsonl"]
    rows = workspace.catalog.read(0, len(workspace.catalog.positions) - 1)
    counts = Counter(row["sender"] for row in rows if not row["bot"])
    require({uid: item["messages"] for uid, item in stats["people"].items()} == counts
            and sum(counts.values()) == stats["members"]["messages"]
            and len(rows) == stats["everyone"]["messages"] == sum(counts.values()) + stats["bot"]["messages"],
            "个人、群友、小埃和总量未对齐")
    ctx = BookContext(rows=rows, stats=stats, identities=workspace.identities,
                      sources=dict(sources or {}, group=str(workspace.config["group"]),
                                   aliases=workspace.config.get("aliases", [])),
                      approved={use: set(ids) for use, ids in workspace.approved().items()},
                      decided=set(workspace.statuses) | workspace.withdrawals, hidden_quotes=workspace.hidden_quotes,
                      denied=workspace.withdrawals | {k for k, v in workspace.statuses.items() if "rejected" in v.values()},
                      signatures={k: item["payload"]["signature"] for k, item in workspace.index.items()
                                  if item["payload"].get("signature")})
    _family(ctx, workspace)
    return ctx


def _materials(ctx, workspace, put_media, put_file):
    # 原头像是封面与本人身份；用于题面还需核对整题。
    for uid in ctx.stats["people"]:
        if workspace.identities[uid].get("avatar"):
            portrait = public_image(workspace.avatar_bytes(uid))[0]
            ctx.avatars[uid] = put_media(portrait, "image/png")
            ctx.game_avatars[uid] = portrait
    downloads = ctx.facts["image_exports"] = []
    keys = set().union(*(ctx.approved[p] for p in ("excerpt", "game", "offline")))
    for item in sorted(keys):
        if item.startswith("clip:"):
            rows = workspace.replay_rows(workspace.index[item])
            if ctx.allowed(item):
                for row in rows:
                    parts = row["parts"]
                    if len(parts) == 1 and parts[0]["type"] == "text":
                        ctx.selected_lines[row["id"]] = (row["sender"], parts[0]["text"].strip())
            if ctx.allowed(item, "game"):
                ctx.game_clips.update(dict.fromkeys([row["id"] for row in rows], item))
            if ctx.allowed(item, "offline"):
                messages = []
                for row in rows:
                    text = excerpt(row, ctx.identities) if all(p["type"] in ("text", "face") for p in row["parts"]) else ""
                    if text.strip():
                        messages.append(dict(nickname=ctx.names[row["sender"]], text=display(text, ctx.identities)))
                if messages:
                    ctx.offline_clips.append(dict(messages=messages))
        if not item.startswith("image:"):
            continue
        raw = workspace.image_bytes(item)
        if not raw:
            continue
        key = item[6:]
        large, small, animated = public_image(raw)
        if ctx.allowed(item, "game"):
            ctx.game_images[key] = large
        if ctx.allowed(item, "offline"):
            ctx.offline_images[key] = large
        if not ctx.allowed(item):
            continue
        mime = "image/gif" if animated else "image/png"
        ctx.media[key] = put_media(large, mime)
        ctx.thumbs[key] = put_media(small, "image/png")
        if animated:
            ctx.animated.add(key)
        if ctx.allowed(item, "share"):
            asset = put_file(large)
            downloads.append(dict(key=asset, label="表情包", mime=mime))
            ctx.downloads[key] = EXPORT + asset


def _bookends(ctx):
    speakers = ctx.stats["people"]
    members = [dict(label=ctx.names[uid], image=ctx.avatars.get(uid, "")) for uid in speakers]
    moments = {}
    for row in ctx.rows:
        if clip := ctx.clips.get(row["id"]):
            moments.setdefault(clip, dict(clip=clip, label=f"{local(row['ms']):%m月%d日 %H:%M}"))
    ctx.chapters["00"] = dict(key="00", title="板油还不可以休息哦", blocks=[])
    ctx.chapters["02"] = dict(key="02", title="目录", blocks=[])
    ctx.chapters["E01"] = dict(key="E01", title="写在最后", blocks=[
        dict(key="members", items=members),
        dict(key="moments", items=list(moments.values())[:5]),
    ])


def build(ctx):
    from scripts.yearbook import (awards_book, bot_book, group_book, language_book, museum_book,
                                  personal_book, quiz_book)
    _bookends(ctx)
    for module in (group_book, language_book, museum_book, bot_book, awards_book, personal_book, quiz_book):
        module.build(ctx)
    museum_book.build_people(ctx)


def algorithms():
    root = Path(__file__).parent
    shared = ("production", "facts", "workspace", "catalog", "review", "edition_context",
              "release", "edition", "collection")
    modules = [*root.glob("*_book.py"), *(root / (name + ".py") for name in shared),
               root.parent / "prepare_yearbook.py", root.parent / "collect_yearbook.py",
               root.parents[1] / "core" / "yearbook_format.py"]
    return {p.name: digest(p.read_bytes()) for p in modules}


def record(ctx, folder: Path, rule: str):
    metrics = []
    for key in ("members", "bot", "everyone"):
        values = ctx.stats[key]
        metrics.append(dict(key="messages", subject=key, unit="条", value=values["messages"],
                            denominator=len(ctx.stats["items"]), window=[ctx.stats["start_ms"], ctx.stats["cutoff_ms"]],
                            valid=True, evidence=ctx.stats["batch"]))
    facts = {k: ctx.facts[k] for k in ("group_records", "awards", "fun", "question_counts",
             "language_rules", "vocabulary", "adoptions", "bot_counts") if k in ctx.facts}
    atomic(folder / "metrics.json", dict(batch=ctx.stats["messages_sha256"], facts_batch=ctx.stats["batch"],
                                         metrics=metrics, facts=facts, modules=algorithms(),
                                         rule=rule, sources=fingerprint(ctx.sources)))
    atomic(folder / "candidates.json", dict(batch=ctx.stats["messages_sha256"], items=list(ctx.candidates.values())))
    with (folder / "evidence.jsonl").open("x", encoding="utf8") as stream:
        for key, row in ctx.candidates.items():
            emit(stream, dict(row, item=key, build=folder.name, rule=rule, fingerprint=fingerprint(row),
                              allowed=[purpose for purpose in ctx.approved if ctx.allowed(key, purpose)
                                       and ctx.signatures.get(key) == fingerprint(row)]))
    from core.yearbook_format import SCORE_NAMES
    questions = ctx.facts["question_counts"]
    public = "、".join(f"{SCORE_NAMES[k]} {n}" for k, n in questions["public"].items())
    variants = questions["variants"]
    playable = "、".join(f"{size} 题 {sum(n >= size for n in questions['personal'].values())}"
                        for size in (5, 10, 20))
    speakers = len(ctx.stats["people"])
    clips = set(ctx.clips.values()).union(*ctx.other_clips.values())
    return (f"群友消息 {ctx.stats['members']['messages']} 条，{speakers} 位发言者，"
            f"选入回放 {len(clips)} 段，馆藏 {len(ctx.museum)} 件，候选 {len(ctx.candidates)} 项\n"
            f"当前可玩题数（至少 5 题开局）：综合 {questions['mixed']}、{public}。\n"
            f"猜后续：文字 {variants['text']}、图片 {variants['image']}。\n"
            f"猜表情包：首发 {variants['first']}、最常用 {variants['most']}、冠军 {variants['champion']}、"
            f"次数 {variants['range']}、局部 {variants['crop']}。\n"
            f"个人挑战可开局：{playable}（共 {speakers} 位发言者）。选材后重新核算，未选入的候选题不计入。")
