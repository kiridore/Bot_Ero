"""QQChatExporter 分片导出 → 私有、待审年鉴素材。只离线读取，见 specs/yearbook-data.md。"""
import argparse
import hashlib
import html
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import unicodedata
from bisect import bisect_left
from collections import ChainMap, Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.yearbook.facts import ordered_media
from scripts.yearbook.identity import read_avatars, write_identity
from scripts.yearbook.media import inspect_image


CN = timezone(timedelta(hours=8))
HASH = re.compile(r"[0-9a-f]{32}")
CONTEXT_MS = 60_000


def require(ok, why):
    if not ok:
        raise ValueError(why)


def local(ms):
    return datetime.fromtimestamp(ms / 1000, CN)


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def emit(stream, data):
    stream.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")


def folded(text):
    text = unicodedata.normalize("NFKC", html.unescape(unquote(text))).casefold()
    return "".join(ch for ch in text if ch.isalnum())


def checked(path):
    """拒绝目录别名，包括 Windows junction；不能先 resolve 再判断。"""
    path = Path(os.path.abspath(path))
    for part in (*reversed(path.parents), path):
        if not os.path.lexists(part):
            break
        check_entry(part)
    return path


def check_entry(path):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT), "路径不能包含链接或重解析点")
    require(stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
            "路径不是独立的目录或普通文件")
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino


def disjoint(*roots):
    for i, root in enumerate(roots):
        for other in roots[:i]:
            require(not root.is_relative_to(other) and not other.is_relative_to(root),
                    "输出、源数据、QQ 缓存或对照目录冲突")


def rows(source, chunks, checksums):
    for chunk in chunks:
        name = chunk["fileName"]
        require(re.fullmatch(r"c\d+\.jsonl", name), "分片名异常")
        path = checked(source / "chunks" / name)
        require(path.stat().st_size == chunk["bytes"], f"{name} 字节数不符")
        digest = hashlib.sha256()
        count = 0
        row = {}
        with path.open("rb") as f:
            for count, line in enumerate(f, 1):
                digest.update(line)
                row = json.loads(line)
                if count == 1:
                    require(row["timestamp"] == chunk["startTsMs"], f"{name} 起点不符")
                yield row, name, count, line
        require(count == chunk["count"] and count > 0, f"{name} 行数不符")
        require(row["timestamp"] == chunk["endTsMs"], f"{name} 终点不符")
        require(checksums.setdefault(name, digest.hexdigest()) == digest.hexdigest(),
                f"{name} 扫描中发生变化")


def asset_key(e):
    d = e["data"]
    key = d["md5"] if e["type"] == "image" else d["emojiId"]
    key = key.lower()
    require(HASH.fullmatch(key) and len(set(key)) > 1, "图片标识不合法")
    return key


def inspect_source(source, plan, manifest, checksums, trace):
    stats, chunks = manifest["statistics"], manifest["chunked"]["chunks"]
    require(manifest["chatInfo"]["peerUid"] == plan["group"] and plan["group"], "群不匹配")
    declared = [c["fileName"] for c in chunks]
    require(chunks and declared == sorted(x.name for x in checked(source / "chunks").glob("*.jsonl")),
            "存在缺失、错序或额外分片")
    excluded = plan["exclude_uid"]
    require(excluded and plan["aliases"] and all(map(folded, plan["aliases"])), "缺少排除规则")
    require(excluded != plan["bot_uid"], "身份规则冲突")
    ids, seq, days, authors, accounts, names = set(), set(), set(), {}, {}, {}
    normal_seq, senders, types, resources = set(), Counter(), Counter(), Counter()
    aliases, forbidden_media, quotes, times = set(plan["aliases"]), set(), set(), []
    media_keys, links, exported = set(), defaultdict(set), {}
    repeats = previous = 0
    for r, _, _, _ in rows(source, chunks, checksums):
        t, key, number = r["timestamp"], r["id"], int(r["seq"])
        require(type(t) is int and local(t).year == plan["year"] and t >= previous, "消息年份或时间顺序异常")
        require(isinstance(key, str) and key.isascii() and key.isdigit() and key not in ids, "消息 ID 为空、非数字或重复")
        previous = t
        ids.add(key)
        days.add(local(t).date())
        types[r["type"]] += 1
        seq.add(number)
        s, content = r["sender"], r["content"]
        uid, uin = s.get("uid"), s.get("uin")
        if trace:
            trace.source(key, len(ids), uin, t)
        resources.update(res["type"] for res in content["resources"])
        for e in content["elements"]:
            if e["type"] not in ("image", "market_face"):
                continue
            h = asset_key(e)
            media_keys.add(h)
            if uid == excluded:
                forbidden_media.add(h)
            if e["type"] == "image":
                location = e["data"].get("localPath")
                if location:
                    name = location.replace("\\", "/").lower()
                    require(re.fullmatch(r"(?:images|files)/[^/:]+", name)
                            and name.split("/")[1].startswith(h)
                            and exported.setdefault(name, h) == h, "导出图片路径或标识不符")
                alt = HASH.search(e["data"].get("filename", "").lower())
                if alt and alt[0] != h:
                    links[h].add(alt[0])
                    links[alt[0]].add(h)
        if uid == excluded:
            aliases.update(s[k] for k in ("name", "nickname", "groupCard", "remark") if s.get(k))
            times.append(t)
            body = ""
            for e in content["elements"]:
                if e["type"] == "text":
                    body += e["data"]["text"]
            body = folded(body)
            if len(body) >= 8:
                quotes.add(body)
        if r["system"] or r["recalled"]:
            continue
        require(uid and isinstance(uin, str) and uin.isascii() and uin.isdigit() and uin != "0", "普通消息缺少有效身份")
        require(authors.setdefault(uid, uin) == uin and accounts.setdefault(uin, uid) == uid,
                "UID 和账号映射不唯一")
        if s.get("nickname"):
            names[uid] = s["nickname"]
        repeats += int(number in normal_seq)
        normal_seq.add(number)
        senders[uid] += 1

    require(len(ids) == stats["totalMessages"] and types == stats["messageTypes"], "总数或类型不符")
    require(len(stats["senders"]) == len(senders) and senders == {s["uid"]: s["messageCount"] for s in stats["senders"]}, "发言人数或条数不符")
    require(resources == stats["resources"]["byType"], "资源类型或数量不符")
    require(excluded in senders and plan["bot_uid"] in senders, "排除账号或机器人没有命中")
    aliases.update(s["name"] for s in stats["senders"] if s["uid"] == excluded and s.get("name"))
    aliases.update((excluded, authors[excluded]))
    terms = {folded(a) for a in aliases}
    require(all(terms), "排除关键词为空")
    gaps = []
    numbers = sorted(seq)
    for a, b in zip(numbers, numbers[1:]):
        if b > a + 1:
            gaps.append({"left_seq": a, "right_seq": b, "left": [], "right": [], "unseen": b - a - 1})
    jan1 = min(days).replace(month=1, day=1)
    dates = (jan1 + timedelta(days=i) for i in range((jan1.replace(year=jan1.year+1)-jan1).days))
    audit = {
        "first_ms": chunks[0]["startTsMs"], "cutoff_ms": previous,
        "files": checksums, "rows": len(ids), "ordinary": sum(senders.values()),
        "authors": len(authors), "days": len(days),
        "first": local(chunks[0]["startTsMs"]).isoformat(), "last": local(previous).isoformat(),
        "dates_without_records": [d.isoformat() for d in dates if d not in days],
        "repeated_seq": len(ids) - len(numbers), "repeated_ordinary_seq": repeats,
        "seq_gaps": len(gaps), "unseen_seq": sum(g["unseen"] for g in gaps),
        "resources": resources,
    }
    return audit, authors, names, terms, forbidden_media, quotes, times, media_keys, links, exported, gaps


def normalize(row, authors, terms, forbidden, quotes, parents):
    """只重建白名单字段；不继承导出 HTML、引用预览、嵌套转发、昵称、资源地址。"""
    text = ""
    parts = []
    for e in row["content"]["elements"]:
        k, d = e["type"], e["data"]
        part = {"type": k}
        if k == "text":
            text += d["text"]
            part["text"] = d["text"]
        elif k == "reply":
            ref = d.get("referencedMessageId")
            parent = parents.get(ref) if isinstance(ref, str) else None
            if (not parent or ref != d.get("messageId") or parent[0] != d.get("senderUin")
                    or parent[1] // 1000 != d.get("timestamp")):
                return "unverified_or_removed_parent"
            part["id"] = ref
        elif k == "at":
            uin = authors.get(d.get("uid"))
            if not uin or d.get("uin") not in (uin, "0") or uin in terms:
                return "unverified_or_blocked_mention"
            part["uin"] = uin
        elif k in ("image", "market_face"):
            key = asset_key(e)
            if key in forbidden:
                return "shared_media"
            part["key"] = key
            if k == "image":
                require(d["subType"] in ("photo", "sticker"), "未知图片类型")
                part["subtype"] = d["subType"]
        elif k == "face" and str(d["id"]).isdigit():
            part["id"] = str(d["id"])
        else:
            return "opaque_payload"
        parts.append(part)
    body = folded(text)
    if not parts or body in quotes or any(term in body for term in terms):
        return "blocked_content"
    return parts


def clean(source, plan, manifest, output, cache, *, trace=None, avatars=None, checksums=None):
    if checksums is None:
        checksums = {}
    audit, authors, names, terms, forbidden, quotes, times, keys, links, exported, gaps = inspect_source(
        source, plan, manifest, checksums, trace)
    portraits, audit["avatar_format_mismatches"] = read_avatars(avatars, authors[plan["exclude_uid"]], forbidden)
    found, matched = index_media(cache, keys, links, forbidden, source, exported)
    audit["export_images"] = {"declared_paths": len(exported), "matched_paths": matched}
    del keys, links, exported
    bot = authors[plan["bot_uid"]]
    audit["bot_account"] = bot
    rules = [1, plan["bot_uid"], plan["exclude_uid"], CONTEXT_MS, sorted(terms), sorted(quotes)]
    audit["rules_sha256"] = hashlib.sha256(json.dumps(rules).encode()).hexdigest()
    audit["media_links_sha256"] = hashlib.sha256(json.dumps(sorted(forbidden)).encode()).hexdigest()
    write_identity(output, manifest["statistics"]["senders"], authors, names, plan["exclude_uid"], portraits, forbidden)
    boundaries = defaultdict(list)
    for gap in gaps:
        for side in ("left", "right"):
            boundaries[gap[side + "_seq"]].append(gap[side])
    resolutions = trace.start(audit) if trace else {}
    removed, retained, images, market = Counter(), Counter(), Counter(), Counter()
    parents, info, first = {}, {}, {}
    # 未应用决定的复现批与本轮共用原始顺序，遮掉恢复的父项以独立重算旧隔离集合。
    restored = {}
    original_parents = ChainMap(restored, parents)
    last_seq = None
    interrupted = original_break = True
    with ((output / "messages.jsonl").open("w", encoding="utf-8") as clean_file,
          (output / "review_ids.txt").open("w", encoding="ascii") as review):
        for order, (r, chunk, line, raw) in enumerate(rows(source, manifest["chunked"]["chunks"], checksums), 1):
            t, n, s, key = r["timestamp"], int(r["seq"]), r["sender"], r["id"]
            for edge in boundaries.get(n, ()):
                edge.append({"id": key, "order": order, "ms": t, "chunk": chunk, "line": line,
                             "sha256": hashlib.sha256(raw).hexdigest()})
            if last_seq is not None and n not in (last_seq, last_seq + 1):
                interrupted = original_break = True
            last_seq = n
            if r["system"] or r["recalled"]:
                parts = "system_or_recall"
            elif s["uid"] == plan["exclude_uid"]:
                parts = "excluded"
            else:
                parts = normalize(r, authors, terms, forbidden, quotes, parents)
            reason = parts if isinstance(parts, str) else None
            original_reason = reason
            if restored and any(e["type"] == "reply" for e in r["content"]["elements"]) and reason not in (
                    "system_or_recall", "excluded"):
                before = normalize(r, authors, terms, forbidden, quotes, original_parents)
                original_reason = before if isinstance(before, str) else None
            if reason is None:
                p = bisect_left(times, t - CONTEXT_MS)
                if p < len(times) and times[p] <= t + CONTEXT_MS:
                    original_reason = original_reason or "nearby_review"
                    if resolutions.get(key) != hashlib.sha256(raw).hexdigest():
                        reason = "nearby_review"
                        review.write(key + "\n")
            item = None
            if not reason:
                uin = s["uin"]
                parents[key] = (uin, t)
                retained[uin] += 1
                item = {"id": key, "ms": t, "sender": uin, "bot": uin == bot,
                        "break_before": interrupted, "parts": parts}
                if original_reason:
                    restored[key] = None
            if trace:
                trace.record(r, chunk, line, raw, order, reason, item, original_reason, original_break)
            original_break = bool(original_reason)
            interrupted = bool(reason)
            if reason:
                removed[reason] += 1
                continue
            emit(clean_file, item)
            for e in r["content"]["elements"]:
                if e["type"] not in ("image", "market_face"):
                    continue
                key, d = asset_key(e), e["data"]
                first.setdefault(key, {"first_id": r["id"], "first_ms": t})
                if d.get("subType") == "sticker":
                    first[key]["sticker"] = True
                if e["type"] == "image":
                    dims = (d["size"], d["width"], d["height"])
                    require(info.setdefault(key, dims) == dims, "同图属性不一致")
                    images[key] += 1
                else:
                    market[key] += 1
    for gap in gaps:
        gap.update(left_ms=gap["left"][-1]["ms"], right_ms=gap["right"][0]["ms"])
    dump(output / "gaps.json", gaps)
    require(sum(retained.values()) + sum(removed.values()) == audit["rows"], "消息未守恒")
    require(not (images.keys() & market.keys()), "图片和表情标识冲突")
    audit.update(removed=removed, kept=sum(retained.values()), bot=retained[bot],
                 members=len(retained.keys() - {bot}), review_required=True)
    if trace:
        trace.finish(audit, gaps)
    return audit, images, market, info, forbidden, first, found


def index_media(cache, keys, links, forbidden, source, exported):
    """只对导出涉及的文件计算指纹。同图的异名、原件、转码和缩略图必须一起排除。"""
    require(checked(cache / "Pic").is_dir(), "没有找到指定 QQ 图片缓存")
    found = defaultdict(list)
    names = keys | links.keys() | forbidden

    def register(key, kind, path):
        before = check_entry(path)
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "md5").hexdigest()
        require(check_entry(path) == before, "图片扫描中发生变化")
        entry = (kind, path, digest, before)
        found[key].append(entry)
        if digest != key:
            links[key].add(digest)
            links[digest].add(key)
            if digest in keys:
                found[digest].append(entry)

    # 只枚举固定目录，不把不可信的 localPath 拼成磁盘路径。
    matched = 0
    for folder in ("images", "files"):
        base = checked(source / "resources" / folder)
        if not base.is_dir():
            continue
        for path in base.iterdir():
            key = exported.get(f"{folder}/{path.name.lower()}")
            if key:
                register(key, "Export", path)
                matched += 1

    for folder in ("Pic", "Emoji/emoji-recv", "Emoji/personal_emoji", "Emoji/marketface"):
        root = checked(cache / folder)
        paths = [root] if folder == "Emoji/personal_emoji" else root.glob("*")
        for base in paths:
            if not base.exists():
                continue
            check_entry(base)
            if not base.is_dir():
                continue
            kinds = ("",) if folder == "Emoji/marketface" else ("Ori", "Thumb")
            for kind in kinds:
                for path in checked(base / kind).glob("*"):
                    key = path.name[:32].lower()
                    if (key not in names
                            or path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".suf"}):
                        continue
                    register(key, kind, path)
    pending = list(forbidden)
    while pending:
        for other in links.get(pending.pop(), ()):
            if other not in forbidden:
                forbidden.add(other)
                pending.append(other)
    return found, matched


def recover_one(key, files, expected, forbidden, target, issues):
    best, score = None, ()
    for kind, path, expected_digest, stamp in sorted(files, key=lambda f: (f[2] != key, f[0] != "Export", f[0] != "Ori", f[1])):
        require(check_entry(checked(path)) == stamp, "图片扫描后发生变化")
        raw = path.read_bytes()
        digest = hashlib.md5(raw).hexdigest()
        require(digest == expected_digest and digest not in forbidden, "图片已变化或命中隔离集合")
        try:
            meta = inspect_image(raw)
        except ValueError:
            issues["invalid_or_unreadable"] += 1
            continue
        w, h, fmt = meta["width"], meta["height"], meta["format"]
        if expected is None:
            label, rank = "market_preview", 1
        elif digest == key:
            if (len(raw), w, h) != expected:
                issues["original_metadata_mismatch"] += 1
                continue
            label, rank = "original", 3
        elif kind in ("Export", "Ori") and (w, h) == expected[1:]:
            label, rank = "cache_copy", 2
        elif kind == "Thumb":
            label, rank = "thumbnail", 1
        else:
            issues["unconfirmed_copy"] += 1
            continue
        candidate = (rank, kind == "Export", w * h, len(raw))
        if candidate <= score:
            continue
        score = candidate
        best = raw, {"quality": label, "source": "export" if kind == "Export" else "qq_cache",
                     "width": w, "height": h, "bytes": len(raw),
                     "md5": digest, "path": f"media/{key[:2]}/{key}.{fmt}"}
        if label == "original":
            break
    if best is None:
        return {"quality": "missing", "unsafe": True} if files else {"quality": "missing"}
    raw, record = best
    file = target / record["path"]
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(raw)
    return record


def recover(output, images, market, info, forbidden, first, found, *, selected=()):
    issues = Counter()
    stats = {kind: {name: Counter() for name in ("keys", "uses", "sources")}
             for kind in ("image", "market_face")}
    selected = set(selected)
    priority = {k: k in selected or v.get("sticker", False) for k, v in first.items()}
    with ((output / "media.jsonl").open("w", encoding="utf-8") as index,
          (output / "needs_original.jsonl").open("w", encoding="utf-8") as missing):
        for i, key in enumerate(ordered_media(images, market, priority), 1):
            kind = "image" if key in images else "market_face"
            count = images.get(key, 0) + market.get(key, 0)
            result = recover_one(key, found.get(key, []), info.get(key), forbidden, output, issues)
            label = result["quality"]
            stats[kind]["keys"][label] += 1
            stats[kind]["uses"][label] += count
            if label != "missing":
                stats[kind]["sources"][result["source"]] += 1
            item = {"key": key, "type": kind, "uses": count, **first[key], **result}
            emit(index, item)
            if label != "original":
                emit(missing, item)
            if i % 2000 == 0:
                print(f"media: {i}/{len(first)}", flush=True)
    return {**stats, "candidate_issues": issues}


def inputs(plan_path, output, *other):
    plan_path = checked(plan_path)
    plan = json.loads(plan_path.read_bytes())
    source = checked(plan_path.parent / Path(plan["source"]).expanduser())
    cache = checked(plan_path.parent / Path(plan["qq_cache"]).expanduser())
    disjoint(checked(output), source, cache, *other)
    return plan, source, cache


def generate(plan_path, stage, plan, source, cache, *, trace=None, selected=()):
    plan_raw = plan_path.read_bytes()
    require(json.loads(plan_raw) == plan, "输入清单发生变化")
    manifest_path = checked(source / "manifest.json")
    avatars_path = checked(source / "avatars.json")
    raw = manifest_path.read_bytes()
    manifest = json.loads(raw)
    avatars = avatars_path.read_bytes() if avatars_path.exists() else None
    chunks = manifest["chunked"]["chunks"]
    paths = [plan_path, manifest_path, source / "chunks", source / "resources", avatars_path]
    for chunk in chunks:
        require(re.fullmatch(r"c[0-9]+\.jsonl", chunk["fileName"]), "分片名异常")
        paths.append(source / "chunks" / chunk["fileName"])
    stamps = {p: check_entry(p) if checked(p).exists() else None for p in paths}
    sums = {"manifest.json": hashlib.sha256(raw).hexdigest()}
    if avatars is not None:
        sums["avatars.json"] = hashlib.sha256(avatars).hexdigest()
    if trace:
        trace.check_source(sums, chunks)
    require(shutil.disk_usage(stage).free >= sum(c["bytes"] for c in chunks), "临时空间不足")
    audit, images, market, info, forbidden, first, found = clean(
        source, plan, manifest, stage, cache, trace=trace, avatars=avatars, checksums=sums)
    audit["input_sha256"] = hashlib.sha256(plan_raw).hexdigest()
    print(f"Checked {audit['rows']} messages; preparing {len(images)} images", flush=True)
    manual = plan.get("selected_media", [])
    require(isinstance(manual, list), "重点图片标识不合法")
    selected = set(selected).union(manual)
    require(all(isinstance(k, str) and HASH.fullmatch(k) for k in selected), "重点图片标识不合法")
    needed = sum(max((stamp[0] for _, _, _, stamp in found.get(k, ())), default=0) for k in first)
    require(shutil.disk_usage(stage).free >= needed, "图片恢复空间不足")
    audit["media"] = recover(stage, images, market, info, forbidden, first, found, selected=selected)
    del images, market, info, forbidden, first
    dump(stage / "audit.json", audit)
    if trace:
        from scripts.yearbook.facts import build_facts
        build_facts(stage, selected=selected)
    for entries in found.values():
        for _, path, _, stamp in entries:
            require(check_entry(path) == stamp, "图片处理期间发生变化")
    for path, stamp in stamps.items():
        require((check_entry(path) if checked(path).exists() else None) == stamp, "清单或分片处理期间发生变化")
    require(plan_path.read_bytes() == plan_raw and manifest_path.read_bytes() == raw and
            (avatars_path.read_bytes() if avatars_path.exists() else None) == avatars, "输入清单或头像发生变化")
    return audit


def prepare(plan_path, output):
    plan_path, output = checked(plan_path), checked(output)
    require(not os.path.lexists(output), "输出已存在，请指定新目录")
    plan, source, cache = inputs(plan_path, output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "result"
        stage.mkdir()
        audit = generate(plan_path, stage, plan, source, cache)
        require(not os.path.lexists(output), "输出已存在")
        stage.rename(output)
    return audit


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="私有输入清单")
    parser.add_argument("output", type=Path, help="新的私有输出目录")
    args = parser.parse_args()
    report = prepare(args.plan, args.output)
    print(report["media"])
