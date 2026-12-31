"""离线工作台。所有决定来自本机操作，绝不从导入材料读取授权。"""
import hashlib
import re
from copy import copy
from graphlib import TopologicalSorter
from pathlib import Path

from scripts.prepare_yearbook import checked, require
from scripts.yearbook.catalog import Catalog, candidate, fingerprint, images
from scripts.yearbook.edition_context import candidate_token
from scripts.yearbook.release import Publisher, digest, load, safe_file
from scripts.yearbook.review import CATEGORIES, PURPOSES, ReviewStore, personal_quote, quote_ids, selection_state

AUDITED_FILES = ("messages.jsonl", "identity.json", "media.jsonl", "priority.jsonl", "review_ids.txt",
                 "evidence.jsonl", "stats.json", "gaps.json")
QUALITY = ("original", "cache_copy", "thumbnail", "market_preview", "missing")


WORD_KINDS = ("词条", "连续复读", "集体复读", "本人最长消息", "本人完整句", "辨识词例句", "其他原话")


def _word_info(payload):
    basis = payload.get("basis")
    if isinstance(basis, dict):
        if quotes := quote_ids(payload):
            kind = basis.get("mode") or basis.get("scope")
            return (kind if kind in WORD_KINDS[1:] else "其他原话"), len(quotes)
        # 词条只保留每月首尾定位，不能把锚点条数当成出现次数。
        months = basis.get("months")
        if (isinstance(months, list) and len(months) == 12
                and all(type(n) is int and n >= 0 for n in months)):
            return "词条", sum(months)
    return "词条", None


class Workspace:
    run_dir: Path
    audit: dict
    catalog: Catalog
    identities: dict
    rule: str

    def __init__(self, plan, run, *, demo=False):
        self.plan = checked(Path(plan))
        self.config = load(self.plan)
        self.demo = demo
        self.work = self.plan.parent / "work"
        self.source = checked(self.plan.parent / Path(self.config["source"]).expanduser())
        self.root = self.plan.parent / "reader"
        require(self.config["year"] == 2026 and self.work.resolve() == self.work, "工作区不合法")
        for private in (self.source, (self.plan.parent / Path(self.config["qq_cache"]).expanduser()).resolve()):
            for output in (self.work, self.root):
                require(not output.resolve().is_relative_to(private) and not private.is_relative_to(output.resolve()),
                        "工作区与源文件重叠")
        self.work.mkdir(exist_ok=True)
        self.index: dict[str, dict] = {}
        self.store = ReviewStore(self.work / "review.sqlite3")
        try:
            self.publisher = Publisher(self.work, self.root, self.config["group"], self.store)
            self._select(run)
        except BaseException:
            self.close()
            raise

    def close(self):
        self.store.close()

    def _select(self, run):
        folder = checked(Path(run))
        require(folder.parent == self.work / "runs", "仅可打开本工作区内的核验批次")
        audit = load(safe_file(folder, "audit.json"))
        if self.demo:
            require(audit.get("demo") is True, "仅可演练合成批次")
        else:
            require(audit.get("verified") is True and audit.get("fixed_2026") is True
                    and audit.get("input_sha256") == digest(self.plan.read_bytes()), "非本输入核验完成的固定批次")
            for name in AUDITED_FILES:
                with safe_file(folder, name).open("rb") as f:
                    require(hashlib.file_digest(f, "sha256").hexdigest() == audit.get("outputs", {}).get(name),
                            "核验文件已改变：" + name)
        catalog = Catalog(folder, self.source, audit, self.config)
        if audit.get("verified"):
            from scripts.yearbook.evidence_media import EvidenceMedia
            catalog.evidence_media = EvidenceMedia(self.plan, audit)
        staged = copy(self)
        staged.run_dir, staged.audit, staged.catalog = folder, audit, catalog
        staged.identities = catalog.identities
        staged.rule = fingerprint(["yearbook-2026-community-v2", audit.get("rules_sha256"), audit.get("media_links_sha256")])
        if self.publisher.gate()["pending"] or self.publisher.pending.exists():
            staged.index = {item["id"]: item for item in self.store.items()}
            staged._refresh()
        else:
            staged._sync()
            staged._check_files()
            active = self.publisher.gate()["active"]
            if active and not self.publisher.selection_matches(self.publisher.record(active), staged):
                self.publisher.suspend()
        self.__dict__.update(vars(staged))

    def _refresh(self):
        self.statuses = self.store.statuses()
        self.withdrawals = self.store.withdrawn_ids()
        self.hidden_quotes = set(self.store.resolutions("withdrawn_quote"))
        for key, states in self.statuses.items():
            if "rejected" in states.values():
                self.hidden_quotes.update(personal_quote(self.index[key]))
        self.recovered = self.store.resolutions("recover")
        self.manual = {k for k, v in self.store.resolutions("priority").items() if v["selected"]}
        ranges = self.store.resolutions("range")
        self.selected = set(self.manual)
        for clip in self.store.items("clip"):
            if clip["id"][5:] in ranges or self._state(clip["id"]) == "approved":
                self.selected.update(clip["deps"])

    def _sync(self, changes=()):
        self.publisher.ready()
        decisions = {kind: self.store.resolutions(kind) for kind in ("range", "family", "editorial")}
        for kind, key, value in changes:
            decisions[kind][key] = value
        groups = decisions["family"]
        items = list(self.catalog.candidates(decisions["range"]))
        editorial = decisions["editorial"].values()
        anchors = self.catalog.evidence_rows(mid for c in editorial for mid in c["payload"].get("anchors", []))
        retired = {"award:" + candidate_token("award", "A11:R27"): "此奖项已取消"}
        for c in editorial:
            p = c["payload"]
            if c["category"] == "game" and isinstance(p.get("basis"), dict):
                question = p["basis"].get("question")
                if isinstance(question, dict) and question.get("variant") == "action":
                    retired[c["id"]] = "行为后续已取消，请从新核算的候选中选题"
            if all(mid in anchors for mid in p.get("anchors", [])):
                evidence = [anchors[mid] for mid in p.get("anchors", [])]
                people = {r["sender"] for r in evidence}
                people.update(e["uin"] for r in evidence for e in r["parts"] if e["type"] == "at")
                p.pop("hidden", None)  # 清除旧工作区的逐人展示标记。
                p["evidence"] = fingerprint([evidence, {u: self.identities[u] for u in people}])
                p["family"] = None
                p.pop("invalid", None)
                if p.get("metric"):
                    try:
                        p["verified"] = self._answer(p)
                    except ValueError:
                        p["verified"] = None
                        p["invalid"] = "统计依据已变化，须修正并重新导入"
                items.append(c)
        index = {item["id"]: item for item in items}
        changes = list(changes)
        for key, group in groups.items():
            if not group.get("ids"):
                continue
            members = group["ids"]
            if (all(mid in index and self._groupable(index[mid]) for mid in members) and
                    group.get("fingerprint") == self._group_signature(index, members)):
                index[key]["payload"]["family"] = group
            else:
                changes.append(("family", key, {}))
        self.store.sync(items, self.rule, resolutions=changes)
        self.index = index
        self._retired = retired
        self.publisher.finish()
        self._refresh()

    def _state(self, key):
        if key in self.withdrawals:
            return "rejected"
        if key.startswith("recovery:"):
            evidence = self.recovered.get(key[9:])
            if evidence and evidence == {"sha256": self.catalog.review[key[9:]]["sha256"], "rule": self.rule}:
                return "approved"
        return selection_state(key, self.statuses.get(key, {}))

    def rows(self, category, status="", query="", sort="uses"):
        require(category in CATEGORIES, "无效分类")
        query = query.strip().casefold()
        result = []
        for key, row in self.index.items():
            if row["category"] != category or key in self._retired:
                continue
            state = self._state(key)
            if status and status != state:
                continue
            if query and query not in (row["title"] + key + row["payload"].get("text", "")).casefold():
                continue
            if category == "image":
                data = self.catalog.media[key[6:]]
                row = dict(row, payload=dict(row["payload"], similar=["image:" + k for k in data.get("similar", [])]))
            entry: dict = dict(row, state=state, withdrawn=key in self.withdrawals)
            if category == "word":
                entry["word_kind"], entry["frequency"] = _word_info(row["payload"])
            result.append(entry)
        if category == "image":
            def order(row):
                p = self.catalog.media[row["id"][6:]]
                if sort == "quality":
                    return QUALITY.index(p["quality"])
                if sort == "similar":
                    return (not p.get("similar"), p.get("feature") or "")
                if sort == "title":
                    return row["title"]
                return (row["id"] not in self.selected and not p.get("priority"), -p["uses"])
            result.sort(key=order)
        elif sort == "title":
            result.sort(key=lambda row: row["title"])
        elif category == "word":
            result.sort(key=lambda row: (row["frequency"] is None, -(row["frequency"] or 0)))
        return result

    def detail(self, key) -> dict:
        if key.startswith("evidence:"):
            require(key in self.catalog.evidence_paths, "取证图不在本批")
            return candidate("evidence", key[9:], "仅供本机核实，未进入候选", {})
        row = self.store.get(key)
        payload = row["payload"]
        if row["category"] == "recovery":
            ev = self.catalog.evidence(key[9:])
            payload["text"] = f"{ev['time']} · {ev['nickname']} · {ev['text']}"
        if row["category"] == "image":
            data = self.catalog.media[key[6:]]
            payload["similar"] = ["image:" + k for k in data.get("similar", [])]
            payload["source"] = data.get("source")
            payload["manual"] = key in self.manual
            payload["reason"] = "重点或已入选" if key in self.selected or data.get("priority") else "按需核对"
            if data.get("unsafe"):
                payload["reason"] = "文件损坏或不可核实，禁止作为历史缺图发布"
        reasons = sorted({self.store.reason(key, p) for p in PURPOSES} - {""})
        if reasons:
            payload["reason"] = "；".join(reasons)
        return dict(row, state=self._state(key),
                    withdrawn=key in self.withdrawals)

    def scene(self, key, extra=0):
        return self.catalog.scene(self.index[key], extra)

    def prioritize(self, key, selected):
        require(self.index[key]["category"] == "image" and type(selected) is bool, "只能调整图片优先级")
        self.publisher.ready()
        self.store.resolve("priority", key, {"selected": selected})
        self._refresh()

    def image_path(self, key):
        if key.startswith("evidence:"):
            path = checked(self.catalog.evidence_paths[key])
            require(hashlib.md5(path.read_bytes()).hexdigest() == key[9:], "取证图字节变化，保留隔离")
            return path
        require(key.startswith("image:"), "不是素材")
        payload = self.index[key]["payload"]
        if payload["quality"] == "missing":
            return None
        return safe_file(self.run_dir, payload["path"])

    def image_bytes(self, key):
        require(not self.index[key]["payload"].get("unsafe"), "不能把不可核实的文件当作历史缺图")
        try:
            path = self.image_path(key)
            if not path:
                return None
            raw = path.read_bytes()
            require(digest(raw) == self.store.get(key)["payload"]["sha256"], "图片内容已改变，请重新核验")
            return raw
        except (ValueError, OSError):
            if any("approved" in self.statuses.get(k, {}).values() for k in self.store.impacted([key])):
                self._invalidate({key})
            raise

    def avatar_bytes(self, uid):
        path = safe_file(self.run_dir, self.identities[uid]["avatar"])
        raw = path.read_bytes()
        require(digest(raw) == path.stem, "头像与审核依据不一致")
        return raw

    def checked_clip(self, item):
        p = item["payload"]
        a, b = self.catalog.positions[p["start"]], self.catalog.positions[p["end"]]
        current = self.catalog.clip(item["id"][5:], {k: p[k] for k in ("start", "end", "highlights")})
        require(current == item, "片段内容、引用或展示身份变化")
        rows = self.catalog.read(a, b)
        if not self.hidden_quotes:
            return rows
        visible = []
        gap = False
        for row in rows:
            if row["id"] in self.hidden_quotes:
                gap = True
                continue
            visible.append(dict(row, break_before=gap or row["break_before"]))
            gap = False
        return visible

    def omitted_quotes(self, dependencies):
        """仅在本机核对包内片段实际涉及的原话裁剪；无关的排除不影响原包。"""
        if not self.hidden_quotes:
            return None
        positions = self.catalog.positions
        covered = set()
        for key in dependencies:
            if key.startswith("clip:") and key in self.index:
                p = self.index[key]["payload"]
                covered.update(range(positions[p["start"]], positions[p["end"]] + 1))
        omitted = sorted(mid for mid in self.hidden_quotes if positions.get(mid) in covered)
        return fingerprint(omitted) if omitted else None

    def replay_rows(self, item):
        """先裁掉不可见配图和空消息，再按最终消息集处理引用、精彩点及作者。"""
        visible = []
        gap = False
        blocked = {k[6:] for k in item["deps"] if self._state(k) in ("rejected", "changed")}
        for row in self.checked_clip(item):
            parts = [p for p in row["parts"] if p["type"] not in ("image", "market_face")
                     or p["key"] not in blocked]
            if not any(p["type"] != "reply" and (p["type"] != "text" or p["text"].strip()) for p in parts):
                gap = True
                continue
            visible.append(dict(row, parts=parts, break_before=gap or row["break_before"]))
            gap = False
        return visible

    def range(self, key, start, end, highlights):
        self.publisher.ready()
        require(self.index[key]["category"] == "clip", "非聊天片段")
        bounds = dict(start=start, end=end, highlights=list(dict.fromkeys(highlights)))
        self.catalog.clip(key[5:], bounds)
        self._sync([("range", key[5:], bounds)])

    def _group_signature(self, index, ids):
        basis = []
        for key in ids:
            item = index[key]
            payload = {k: v for k, v in item["payload"].items() if k not in ("uses", "family")}
            basis.append((key, item["title"], payload, item["deps"]))
        return fingerprint([self.rule, basis])

    @staticmethod
    def _groupable(item):
        return item["category"] == "image" or (item["category"] == "word" and not quote_ids(item["payload"]))

    def group(self, ids):
        self.publisher.ready()
        family = sorted(set(ids))
        require(len(family) >= 2 and len({self.index[k]["category"] for k in family}) == 1
                and all(self._groupable(self.index[k]) for k in family)
                and not self.withdrawals.intersection(family), "只能归并同类的可用图片或词条，不能归并原话")
        groups = self.store.resolutions("family")
        require(all(not groups.get(k) or groups[k]["ids"] == family for k in family), "归并包含其他已确认分组")
        for key in family:
            if key.startswith("image:"):
                self.image_bytes(key)
        record = {"ids": family, "fingerprint": self._group_signature(self.index, family)}
        self._sync([("family", key, record) for key in family])

    def choose(self, ids, decision):
        self.decide(ids, None, decision)

    def decide(self, ids, purposes, decision):
        self.publisher.ready()
        for key in ids:
            item = self.index[key]
            require(item["category"] != "recovery", "隔离项只能单独核实，不能授予展示用途")
            if decision == "approved":
                if key in self._retired:
                    raise ValueError(self._retired[key])
                require(not item["payload"].get("invalid"), item["payload"].get("invalid"))
                if item["category"] == "image":
                    self.image_bytes(key)
                if item["category"] == "clip":
                    if purposes is None or "replay" in purposes:
                        rows = self.replay_rows(item)
                        require(rows, "排除配图后片段没有可展示的消息，请调整范围")
                        for image in {k for row in rows for k in images(row)}:
                            self.image_bytes(image)
                    else:
                        self.checked_clip(item)
        related = []
        if purposes is None and decision != "approved":
            originals = [k for k in ids if personal_quote(self.index[k])
                         and (self._state(k) == "rejected") != (decision == "rejected")]
            if originals:
                scope = self._withdrawal(originals)
                related = sorted(set(scope["ids"] + scope["related"]) - set(ids))
        self.store.decide(ids, purposes, decision, related=related)
        self.publisher.finish()
        self._refresh()

    def _withdrawal(self, ids):
        keys = self.store.withdrawal_scope(ids)
        quotes = set()
        for key in ids:
            item = self.index[key]
            family = item["payload"].get("family")
            if item["category"] == "image" and family:
                keys.update(family["ids"])
            quotes.update(quote_ids(item["payload"]))
        related = []
        if quotes:
            # 只有原话来源联动撤下；统计锚点不算引用，包含原话的片段可裁剪后重选。
            positions = self.catalog.positions
            points = [positions[mid] for mid in quotes if mid in positions]
            for key, row in self.index.items():
                p = row["payload"]
                if not quotes.isdisjoint(quote_ids(p)):
                    keys.add(key)
                elif row["category"] == "clip" and any(
                        positions[p["start"]] <= pos <= positions[p["end"]] for pos in points):
                    related.append(key)
        return dict(ids=sorted(keys), quotes=sorted(quotes), related=sorted(related))

    def withdraw(self, ids):
        self.publisher.ready()
        require(all(k in self.index for k in ids), "未知撤下对象")
        self.store.withdraw(**self._withdrawal(ids))
        self.publisher.finish()
        self._refresh()

    def recover(self, ids):
        self.publisher.ready()
        require(len(ids) == 1 and ids[0].startswith("recovery:") and ids[0] not in self.withdrawals,
                "必须逐条复核有效的邻近隔离项")
        mid = ids[0][9:]
        evidence = self.catalog.evidence(mid, confirm=True)
        for key in evidence["images"]:
            if key.startswith("evidence:"):
                self.image_path(key)
            else:
                self.image_bytes(key)
        self.store.resolve("recover", mid, {"sha256": self.catalog.review[mid]["sha256"], "rule": self.rule})
        self._refresh()

    def recompute(self):
        self.publisher.ready()
        if self.demo:
            self._sync()
            return
        from scripts.yearbook.audit import verify
        decisions = {mid: v["sha256"] for mid, v in self.recovered.items()
                     if v["rule"] == self.rule and "recovery:" + mid not in self.withdrawals}
        batch, prior = self.plan.parent / "p0_20261229_172647421", self.plan.parent / "p0_verified"
        run = verify(self.plan, batch, prior, resolutions=decisions, selected=[k[6:] for k in self.selected])
        self._select(run)

    def _answer(self, p):
        metric = p["metric"]
        require(metric in ("messages", "speakers"), "不支持的统计字段")
        day = next((r for r in load(self.run_dir / "stats.json")["items"] if r["day"] == p["day"]), None)
        if day is None or type(p["answer"]) is not int or day[metric] != p["answer"]:
            raise ValueError("统计答案与该批次不符")
        return day[metric]

    def import_candidates(self, path):
        self.publisher.ready()
        from scripts.yearbook.edition_context import has_source

        data = load(Path(path))
        require(data["batch"] == self.catalog.signature and isinstance(data["items"], list), "不是当前批次的依据")
        new = {}
        for row in data["items"]:
            c, key = row["category"], row["id"]
            require(re.fullmatch("[a-zA-Z0-9_-]{1,80}", key) and c in CATEGORIES[3:] + ("clip",),
                    "候选类别或编号无效")
            anchors = row.get("anchors", [])
            require(isinstance(anchors, list) and all(mid in self.catalog.positions for mid in anchors), "依据不在本批次")
            if c == "clip":
                require(len(anchors) == 2, "导入片段请提供起止消息")
                bounds = dict(start=anchors[0], end=anchors[1], highlights=row.get("highlights", []))
                self.catalog.clip(key, bounds)
                new["custom-" + key] = bounds
                continue
            require(isinstance(row["text"], str) and isinstance(row["title"], str) and row["text"].strip(),
                    "缺少需核对的文案")
            payload = dict(text=row["text"], title=row["title"], anchors=anchors)
            if row.get("metric"):
                payload.update({k: row[k] for k in ("metric", "day", "answer")})
                self._answer(payload)
            deps = row.get("deps", [])
            require(isinstance(deps, list) and all(k in self.index and not k.startswith("recovery:") for k in deps)
                    and (anchors or deps or row.get("metric") or has_source(c, row.get("basis"))), "缺失已核实的展示依据")
            if "basis" in row:
                payload.update(basis=row["basis"], signature=fingerprint(row))
                quotes = quote_ids(payload)
                require(isinstance(quotes, list) and all(mid in self.catalog.positions for mid in quotes)
                        and (not quotes or not set(anchors).isdisjoint(quotes)), "原话来源不在本批次")
            entry = candidate(c, key, row["title"], payload, deps)
            require(entry["id"] not in new, "导入编号重复")
            new[entry["id"]] = entry
        self._sync([("range" if key.startswith("custom-") else "editorial", key, value)
                    for key, value in new.items()])

    def approved(self):
        result = {p: [] for p in PURPOSES}
        selected = {key: self.index[key]["deps"] for key in self.statuses
                    if key not in self._retired and self._state(key) == "approved"}
        # 普通候选要求完整依赖；片段按最终消息裁剪，结构化题目另列实际用图。
        complete = set()
        for key in TopologicalSorter(selected).static_order():
            if key in selected and complete.issuperset(selected[key]):
                complete.add(key)
        for key, deps in selected.items():
            item = self.index[key]
            category = item["category"]
            if key not in complete and category != "clip":
                if not (key.startswith("game:annual-") and (item["payload"].get("basis") or {}).get("question")
                        and all(k.startswith(("clip:", "image:")) and k in selected for k in deps)):
                    continue
            if category == "clip":
                result["replay"].append(key)
            if category in ("game", "clip", "image"):
                result["game"].append(key)
            if category != "game":
                for purpose in ("excerpt", "share", "offline"):
                    result[purpose].append(key)
        return result

    def _invalidate(self, keys):
        self.store.invalidate(sorted(keys))
        self.publisher.finish()
        self._refresh()

    def _check_files(self):
        invalid, checked_avatars, checked_images = set(), set(), set()
        for key in self.statuses:
            if self._state(key) != "approved":
                continue
            try:
                if key.startswith("image:"):
                    self.image_bytes(key)
                elif key.startswith("clip:"):
                    item = self.store.get(key)
                    for row in self.replay_rows(item):
                        for image in images(row):
                            if image not in checked_images:
                                self.image_bytes(image)
                                checked_images.add(image)
                        uid = row["sender"]
                        if uid not in checked_avatars and self.identities[uid].get("avatar"):
                            self.avatar_bytes(uid)
                            checked_avatars.add(uid)
            except (ValueError, OSError, KeyError, StopIteration):
                invalid.add(key)
        if invalid:
            remaining = {k for k in invalid if "approved" in self.statuses.get(k, {}).values()}
            if remaining:
                self._invalidate(remaining)
            raise ValueError("已选图片、头像或片段发生变化，关联选择已失效，请重新核验")

    def _check(self):
        self.publisher.ready()
        require(self.demo or self.audit.get("fixed_2026") is True, "该批未完成正式 2026 核验")
        try:
            require(self.config == load(self.plan) and self.audit == load(safe_file(self.run_dir, "audit.json")),
                    "输入、核验信息或排除规则已变，必须复核")
            require(self.catalog.stats_hash == digest(safe_file(self.run_dir, "stats.json").read_bytes()),
                    "统计文件已改变")
            require(self.identities == load(safe_file(self.run_dir, "identity.json")), "身份依据已变化")
        except (ValueError, OSError):
            self._invalidate({"rules", *self.statuses})
            raise
        self._check_files()

    def preview(self):
        self._check()
        result = self.publisher.build(self, preview=True)
        assert isinstance(result, dict)
        return result

    def generate(self):
        self._check()
        version = self.publisher.build(self)
        assert isinstance(version, str)
        return version

    def versions(self):
        index = self.publisher.index
        if not index.is_dir():
            return []
        return [path.stem for path in sorted(index.glob("*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
                if re.fullmatch("[0-9a-f]{32}", path.stem) and (self.publisher.releases / path.stem).is_dir()
                and self.publisher.record(path.stem).get("format") == 2]

    def activate(self, revision):
        self._check()
        self.publisher.activate(revision, self)

    def suspend(self):
        self.publisher.suspend()

    def impact(self, ids):
        result = []
        scope = self._withdrawal(ids)
        for key in sorted(self.store.impacted(scope["ids"] + scope["related"])):
            if key not in self.index:
                continue
            row = self.index[key]
            reason = "直接对象" if key in ids else ("一并撤下" if key in scope["ids"] else "关联依赖")
            state = self._state(key)
            label = {"approved": "已选入", "pending": "未选入", "rejected": "已排除", "changed": "待确认"}[state]
            if key in self.withdrawals:
                label = "已永久撤下"
            elif state == "changed":
                label += "：" + self.detail(key)["payload"].get("reason", "内容或依赖有变化")
            result.append(f"{reason} · {row['title']} · {key} · {label}")
        return result

    def pending_summary(self):
        entry = self.publisher.interrupted()
        action = entry["action"]
        if action["kind"] == "decide":
            kind = {"rejected": "排除", "pending": "取消选择或排除", "approved": "选入"}[action["decision"]]
        else:
            kind = {"withdraw": "永久撤下", "sync": "同步依据变动", "invalidate": "选择失效"}[action["kind"]]
        return [kind, *self.impact(action.get("ids", entry["affected"]))]

    def reconcile(self):
        self.publisher.reconcile()
        self._sync()

    def save_progress(self, value):
        self.store.save_progress(dict(value, batch=self.run_dir.name))

    def load_progress(self):
        v = self.store.load_progress()
        return v if v.get("batch") == self.run_dir.name else {}
