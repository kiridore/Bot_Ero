"""固定导出双向取证。旧索引在临时库中只留字段指纹与定位，不参与清洗。"""
import hashlib
import json
import os
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from scripts.prepare_yearbook import (
    checked, check_entry, dump, emit, generate, inputs, local, require,
)


REPORT = "P0核验报告.md"
_FIELDS = ("ms", "sender", "bot", "break_before", "parts")


def _signature(row):
    parts = row["parts"]
    digest = hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).digest()
    refs = [[i, p["id"]] for i, p in enumerate(parts) if p["type"] == "reply"]
    return (row["ms"], row["sender"], row["bot"], row["break_before"], digest, json.dumps(refs))


def _diff(counts, before, after):
    if before == after:
        return None
    fields = []
    if not before or not after:
        status = "added" if after else "removed"
    else:
        fields = [k for k, a, b in zip(_FIELDS, before, after) if a != b]
        status = "break_only" if fields == ["break_before"] else "changed"
    counts[status] += 1
    old = dict(json.loads(before[-1])) if before else {}
    new = dict(json.loads(after[-1])) if after else {}
    changes = []
    for i in sorted(old.keys() | new.keys()):
        if old.get(i) == new.get(i):
            continue
        kind = "added" if i not in old else "removed" if i not in new else "changed"
        counts["replies_" + kind] += 1
        changes.append({"index": i, "before": old.get(i), "after": new.get(i)})
    if changes:
        counts["reply_messages"] += 1
    return {"status": status, "fields": fields, "replies": changes}


def _file_hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _applicable(runs, audit, requested):
    """仅承认同一规则下已实际隔离过的行；一次决定不能预先批准其后代。"""
    if not requested:
        return {}
    result = {}
    for run in sorted(runs.iterdir(), reverse=True):
        if run.name.startswith(".") or not checked(run).is_dir():
            continue
        path = checked(run / "audit.json")
        if not path.is_file():
            continue
        saved = json.loads(path.read_bytes())
        if not saved.get("verified") or any(saved.get(k) != audit[k] for k in (
                "files", "rules_sha256", "media_links_sha256")):
            continue
        evidence = checked(run / "evidence.jsonl")
        require(_file_hash(evidence) == saved["evidence_sha256"], "历史隔离证据损坏")
        with evidence.open(encoding="utf-8") as stream:
            for line in stream:
                item = json.loads(line)
                if item["reason"] == "nearby_review" and requested.get(item["id"]) == item["sha256"]:
                    result[item["id"]] = item["sha256"]
        if len(result) == len(requested):
            break
    return result


class _Trace:
    def __init__(self, db, stream, batch, prior, runs, resolutions):
        self.db, self.stream, self.runs, self.requested = db, stream, runs, resolutions
        self.files = {}
        self.old_diff = Counter()
        self.new_diff = Counter()
        self.review_diff = Counter()
        self.causes = Counter()
        self.original_removed = Counter()
        self.invalid = {}
        self.original_invalid = {}
        self.old_only = []
        self.unresolved = []
        self.replies = Counter()
        self.boundaries = []
        self.batch_position = 0
        self.prior_proof = {}
        self.previous_reasons = {}
        db.execute("CREATE TABLE raw(id TEXT PRIMARY KEY, pos INTEGER, sender TEXT, ms INTEGER) WITHOUT ROWID")
        db.execute("CREATE TABLE candidate(ver INTEGER, id TEXT, ms INTEGER, sender TEXT, bot INTEGER, "
                   "brk INTEGER, parts BLOB, refs TEXT, pos INTEGER, PRIMARY KEY(ver, id)) WITHOUT ROWID")
        self.batch = self._read(batch, "audit.json")
        self.prior = self._read(prior, "audit.json")
        self._load(prior, self.prior, 0)
        self._load(batch, self.batch, 1)
        self.old_gaps = self._read(batch, "gaps.json")
        review = self._file(batch, "review_ids.txt").read_text(encoding="ascii").splitlines()
        self.review = set(review)
        require(len(self.review) == len(review) == self.batch["removed"].get("nearby_review", 0),
                "原批隔离编号重复或数量不符")
        self.pending_review = set(self.review)
        # 原批没有规则指纹。首次逐条复现成功后才可按完全相同的两份旧索引重用取证结果。
        self.baseline = hashlib.sha256("".join(_file_hash(path) for path in self.files).encode()).hexdigest()

    def _file(self, root, name):
        path = checked(root / name)
        require(path.is_file(), "旧证据不足：缺少 " + name)
        self.files[path] = check_entry(path)
        return path

    def _read(self, root, name):
        return json.loads(self._file(root, name).read_bytes())

    def _load(self, root, audit, version):
        require("kept" in audit, "旧证据不足：缺少候选计数")
        if "rows" in audit:
            require(audit["rows"] == audit["kept"] + sum(audit["removed"].values()), "旧批计数未守恒")
        previous = count = bots = 0
        media = {}
        with self._file(root, "messages.jsonl").open(encoding="utf-8") as stream:
            for count, line in enumerate(stream, 1):
                row = json.loads(line)
                key = row["id"]
                require(isinstance(key, str) and key.isascii() and key.isdigit() and type(row["ms"]) is int
                        and previous <= row["ms"] and isinstance(row["sender"], str) and row["sender"].isdigit()
                        and type(row["bot"]) is bool and type(row["break_before"]) is bool and row["parts"],
                        "旧批消息证据不完整或顺序不符")
                previous = row["ms"]
                bots += row["bot"]
                self.db.execute("INSERT INTO candidate VALUES (?,?,?,?,?,?,?,?,?)", (version, key, *_signature(row), count))
                for part in row["parts"]:
                    if part["type"] == "reply":
                        ref = part.get("id")
                        require(isinstance(ref, str) and ref != key and self.db.execute(
                            "SELECT 1 FROM candidate WHERE ver=? AND id=?", (version, ref)).fetchone(),
                            "旧批回复缺少可核实的父项")
                    if version and part["type"] in ("image", "market_face"):
                        entry = media.setdefault(part["key"], [part["type"], key, previous, 0])
                        require(entry[0] == part["type"], "原批图片类型冲突")
                        entry[-1] += 1
        require(count == audit["kept"] and bots == audit.get("bot", bots), "旧证据不足：候选条数不符")
        if version:
            with self._file(root, "media.jsonl").open(encoding="utf-8") as stream:
                for line in stream:
                    row = json.loads(line)
                    require(media.pop(row["key"], None) == [row[k] for k in ("type", "first_id", "first_ms", "uses")],
                            "原批媒体引用不符")
            require(not media, "原批媒体索引不完整")

    def check_source(self, sums, chunks):
        expected = self.batch["files"]
        # 旧版仅声明 manifest 和分片；不能反推旧头像的字节。
        names = {c["fileName"] for c in chunks}
        require(names | {"manifest.json"} == expected.keys() - {"avatars.json"} and
                all(expected.get(k) == v for k, v in sums.items() if k in expected) and
                ("avatars.json" not in expected or "avatars.json" in sums), "固定清单或头像摘要不符")
        sums.update(expected)
        require([k for k in expected if k in names] == [c["fileName"] for c in chunks], "原批分片顺序不符")
        self.boundaries = [{k: c[k] for k in ("fileName", "bytes", "count", "startTsMs", "endTsMs")}
                           for c in chunks]
        self.by_chunk = {part["fileName"]: part for part in self.boundaries}

    def source(self, key, order, sender, ms):
        self.db.execute("INSERT INTO raw VALUES (?,?,?,?)", (key, order, sender, ms))

    def start(self, audit):
        for field in ("rows", "first", "last", "repeated_seq", "seq_gaps", "unseen_seq", "ordinary",
                      "authors", "days", "repeated_ordinary_seq", "resources"):
            require(audit[field] == self.batch[field], "原批与固定导出不符：" + field)
        original = self.batch
        reproduction = None
        for previous in self.runs.iterdir():
            if previous.name.startswith("."):
                continue
            saved = checked(previous / "audit.json")
            if not saved.is_file():
                continue
            meta = json.loads(saved.read_bytes())
            if meta.get("verified") and meta.get("reproduced") and meta.get("baseline_sha256") == self.baseline:
                require(meta["files"] == audit["files"], "已核验固定源头像或分片摘要漂移")
                original = meta
                reproduction = previous
                self.prior_proof = meta["prior_only_reasons"]
                break
        self.media_changed = original.get("media_links_sha256", audit["media_links_sha256"]) != audit["media_links_sha256"]
        self.rules_changed = self.media_changed or original.get("rules_sha256", audit["rules_sha256"]) != audit["rules_sha256"]
        if self.rules_changed and reproduction is not None:
            evidence = checked(reproduction / "evidence.jsonl")
            require(_file_hash(evidence) == original["evidence_sha256"], "原批复现证据损坏")
            with evidence.open(encoding="utf-8") as stream:
                self.previous_reasons = {e["id"]: e["original_reason"] for e in map(json.loads, stream)
                                         if e["original_reason"] != "kept"}
            require(all(self.previous_reasons.get(k) == v for k, v in self.prior_proof.items()),
                    "原批复现首因与证据不符")
        audit.update(baseline_sha256=self.baseline, reproduced=not self.rules_changed)
        for ver, key in self.db.execute("SELECT ver, id FROM candidate WHERE NOT EXISTS "
                                        "(SELECT 1 FROM raw WHERE raw.id=candidate.id)"):
            require(not ver, "原批候选不在固定导出")
            self.unresolved.append(key)
        return _applicable(self.runs, audit, self.requested)

    def _parents(self, row, order):
        result = []
        for i, part in enumerate(row["content"]["elements"]):
            if part["type"] != "reply":
                continue
            d = part["data"]
            ref, other = d.get("referencedMessageId"), d.get("messageId")
            ref = ref if isinstance(ref, str) else None
            parent = self.db.execute("SELECT pos, sender, ms FROM raw WHERE id=?", (ref,)).fetchone()
            checks = {"exists": bool(parent), "id_match": bool(ref and ref == other),
                      "earlier": bool(parent and parent[0] < order),
                      "sender_match": bool(parent and parent[1] == d.get("senderUin")),
                      "second_match": bool(parent and parent[2] // 1000 == d.get("timestamp"))}
            edge = {"index": i, "referenced_id": ref, "message_id": other if isinstance(other, str) else None,
                    **checks}
            for label, rejected in (("original", self.original_invalid), ("current", self.invalid)):
                failed = rejected.get(ref)
                edge[label] = {"parent_reason": failed[0] if failed else None,
                               "first_invalid": failed[1] if failed else None if all(checks.values()) else row["id"]}
            self.replies["elements"] += 1
            self.replies["invalid"] += edge["current"]["first_invalid"] is not None
            result.append(edge)
        if result:
            self.replies["messages"] += 1
        return result

    def record(self, row, chunk, line, raw, order, reason, item, original_reason, original_break):
        key = row["id"]
        part = self.by_chunk[chunk]
        if line == 1:
            part["first"] = {"id": key, "order": order, "sha256": hashlib.sha256(raw).hexdigest()}
        if line == part["count"]:
            part["last"] = {"id": key, "order": order, "sha256": hashlib.sha256(raw).hexdigest()}
        versions = self.db.execute("SELECT ver, ms, sender, bot, brk, parts, refs, pos FROM candidate WHERE id=? "
                                   "AND ver IN (0,1)", (key,))
        pair = {}
        for v in versions:
            pair[v[0]] = v[1:-1]
            if v[0] == 1:
                self.batch_position += 1
                require(self.batch_position == v[-1], "原批与同秒源顺序不符")
        prior, batch = pair.get(0), pair.get(1)
        current = _signature(item) if item else None
        if original_reason:
            self.original_removed[original_reason] += 1
        if not self.rules_changed:
            baseline = None
            if not original_reason:
                if current is None:
                    raise ValueError("复现时已保留的消息被错误移除")
                baseline = (*current[:3], original_break, *current[4:])
            require(baseline == batch, "原批候选与未应用决定的复现结果不符")
            require((key in self.review) == (original_reason == "nearby_review"), "原批隔离集合不符")
        self.pending_review.discard(key)
        if reason == "nearby_review":
            transition = "still" if key in self.review else "new"
        elif key in self.review:
            transition = "other_reason" if reason else "released"
        else:
            transition = None
        if transition:
            self.review_diff[transition] += 1
        a = _diff(self.old_diff, prior, batch)
        b = _diff(self.new_diff, batch, current)
        parents = self._parents(row, order)
        if b:
            if b["status"] == "break_only":
                cause = "break_before"
            elif "shared_media" in (reason, self.previous_reasons.get(key)):
                cause = "media_link"
            elif "unverified_or_removed_parent" in (reason, original_reason, self.previous_reasons.get(key)):
                cause = "parent_chain"
            elif original_reason == "nearby_review" and item:
                cause = "resolution"
            else:
                cause = "rule"
            b["cause"] = cause
            self.causes[cause] += 1
        if a and a["status"] == "removed":
            proven = self.prior_proof.get(key) if self.rules_changed else original_reason
            self.old_only.append((key, proven, len(parents)))
            if not proven or not parents:
                self.unresolved.append(key)
        for why, label, index in ((original_reason, "original", self.original_invalid),
                                  (reason, "current", self.invalid)):
            if why:
                root = key
                if why == "unverified_or_removed_parent":
                    root = next(p[label]["first_invalid"] for p in parents if p[label]["first_invalid"])
                index[key] = (why, root)
        if reason or original_reason or parents or a or b:
            emit(self.stream, {"id": key, "chunk": chunk, "line": line, "order": order,
                               "sha256": hashlib.sha256(raw).hexdigest(), "reason": reason or "kept",
                               "original_reason": original_reason or "kept", "transition": transition,
                               "replies": parents, "prior_to_batch": a, "batch_to_run": b})

    def finish(self, audit, gaps):
        self.previous_reasons.clear()
        self.invalid.clear()
        self.original_invalid.clear()
        self.review.clear()
        require(not self.pending_review, "原批隔离编号不在导出中")
        if not self.rules_changed:
            require(self.original_removed == self.batch["removed"], "原批移除首因计数不符")
        require(len(self.old_gaps) == len(gaps), "原批断点数量不符")
        for old, gap in zip(self.old_gaps, gaps):
            if "left" in old:
                require(old == gap, "原批断点边界不符")
            else:
                require(old == {"unseen": gap["unseen"], "left_ms": gap["left"][-1]["ms"],
                                "right_ms": gap["right"][-1]["ms"]}, "旧版断点时间不符")
        require(not self.unresolved, f"旧证据不足：{len(self.unresolved)} 项未决，不能归因")
        checks = {"chunks": len(self.boundaries) == 12, "rows": audit["rows"] == 572213,
                  "cutoff": local(audit["cutoff_ms"]).strftime("%Y-%m-%d %H:%M:%S") == "2026-12-29 17:26:34",
                  "gaps": len(gaps) == 60, "unseen": audit["unseen_seq"] == 4251,
                  "prior_only": len(self.old_only) == 68, "batch_kept": self.batch["kept"] == 481018,
                  "batch_bot": self.batch["bot"] == 24354}
        audit.update(fixed_checks=checks, fixed_2026=all(checks.values()), chunks=self.boundaries,
                     prior_only_reasons={key: why for key, why, _ in self.old_only},
                     comparisons={"prior_to_batch": self.old_diff, "batch_to_run": self.new_diff,
                                  "review": self.review_diff, "causes": self.causes, "unresolved": 0}, replies=self.replies)

    def complete(self, run, audit):
        for path, stamp in self.files.items():
            require(check_entry(checked(path)) == stamp, "旧证据核验期间发生变化")
        lines = ["# P0 核验报告（私有）", "", "原批与导出同源；旧候选只证实其已有字段，不还原旧导出。",
                 f"固定 2026 基线符合：{audit['fixed_2026']}，{audit['fixed_checks']}",
                 f"首末：{audit['first']} 至 {audit['last']}，原批保留 {self.batch['kept']}。",
                 f"本轮：{audit['rows']} = 保留 {audit['kept']} + 移除 {dict(audit['removed'])}。",
                 f"断点 {audit['seq_gaps']}，未见序号 {audit['unseen_seq']}（不等于漏信数）。见 gaps.json。",
                 f"回复：{dict(self.replies)}；头像声明差异：{audit['avatar_format_mismatches']}。",
                 f"A 旧索引 → 原批：{dict(self.old_diff)}", f"B 原批 → 本轮：{dict(self.new_diff)}",
                 f"复现原批：{audit['reproduced']}。本轮差异分类：{dict(self.causes)}。",
                 f"隔离：{dict(self.review_diff)}；未决 0。逐行依据见 evidence.jsonl。",
                 "original 为本轮未应用隔离决定的复算；规则变化时旧差异首因仅取自已复现原批。", "", "## 分片"]
        for part in self.boundaries:
            lines.append(f"- {part['fileName']}：{part['count']} 条，{part['startTsMs']} → {part['endTsMs']}，"
                         f"{part['bytes']} 字节，SHA-256 {audit['files'][part['fileName']]}")
        lines.append("\n## 旧有原批无（证据 ID / 复现首因 / 回复元素数）")
        lines.extend(f"- {key} / {why} / {n}" for key, why, n in self.old_only)
        (run / REPORT).write_text("\n".join(lines) + "\n", encoding="utf-8")
        audit["outputs"] = {name: _file_hash(run / name) for name in (
            "messages.jsonl", "identity.json", "media.jsonl", "priority.jsonl", "review_ids.txt",
            "evidence.jsonl", "stats.json", "gaps.json")}
        audit.update(verified=True, evidence_sha256=audit["outputs"]["evidence.jsonl"])
        dump(run / "audit.json", audit)


def verify(plan_path: Path, batch: Path, comparison: Path, *, resolutions: dict | None = None,
           selected=()) -> Path:
    plan_path, batch, comparison = map(checked, (plan_path, batch, comparison))
    work = checked(plan_path.parent / "work")
    plan, source, cache = inputs(plan_path, work, batch, comparison)
    runs = checked(work / "runs")
    runs.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    destination = runs / token
    trace = None
    try:
        with tempfile.TemporaryDirectory(dir=runs, prefix=".checking-") as tmp:
            stage = Path(tmp) / "result"
            stage.mkdir()
            with (closing(sqlite3.connect(Path(tmp) / "index.sqlite3")) as db,
                  (stage / "evidence.jsonl").open("x", encoding="utf-8") as evidence):
                trace = _Trace(db, evidence, batch, comparison, runs, resolutions)
                audit = generate(plan_path, stage, plan, source, cache, trace=trace, selected=selected)
            trace.complete(stage, audit)
            require(not os.path.lexists(destination), "输出已存在")
            stage.rename(destination)
        return destination
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error) as exc:
        failed = checked(work / "failed" / token)
        failed.mkdir(parents=True)
        if isinstance(exc, KeyError):
            detail = "旧证据或原始必填字段不足"
        elif isinstance(exc, sqlite3.IntegrityError):
            detail = "旧批消息 ID 重复"
        elif isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
            detail = str(exc)
        else:
            detail = type(exc).__name__
        ids = "\n".join(trace.unresolved) if trace else ""
        (failed / REPORT).write_text(f"# 核验未通过（未决）\n{detail}\n{ids}\n", encoding="utf-8")
        raise ValueError("核验未通过：" + detail) from None
