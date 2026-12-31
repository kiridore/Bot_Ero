"""制作机上的定位索引；只在打开依据或组装已审片段时读取消息。"""
import hashlib
import json
import re
from array import array
from bisect import bisect_left
from collections import defaultdict, deque
from typing import overload

from scripts.prepare_yearbook import asset_key, folded, local, require, rows
from scripts.yearbook.evidence_media import EvidenceMedia
from scripts.yearbook.release import digest, load, safe_file


def lines(path):
    with path.open("rb") as f:
        for line in f:
            yield json.loads(line)


def fingerprint(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def candidate(category, key, title, payload, deps=()) -> dict:
    return dict(id=category + ":" + key, category=category, title=title, payload=payload, deps=sorted(set(deps)))


def images(row):
    return ["image:" + p["key"] for p in row["parts"] if p["type"] in ("image", "market_face")]


def excerpt(row, identities):
    values = []
    for p in row["parts"]:
        kind = p["type"]
        if kind == "text":
            values.append(p["text"])
        elif kind == "at":
            values.append("@" + identities[p["uin"]]["nickname"])
        elif kind == "reply":
            values.append("[引用 " + p["id"] + "]")
        elif kind == "face":
            values.append(p.get("label") or "[QQ表情 " + p["id"] + "]")
        else:
            values.append("[图片]")
    return "".join(values)


def face_labels(source, audit, config, expected):
    """名称是原消息内该元素的属性；同一编号不一定使用同一写法。"""
    if not expected:
        return {}
    labels = {}
    aliases = set(config["aliases"])
    for row, _, _, _ in rows(source, audit["chunks"], dict(audit["files"])):
        sender = row["sender"]
        if sender.get("uid") == config["exclude_uid"]:
            aliases.update(sender[k] for k in ("name", "nickname", "groupCard", "remark") if sender.get(k))
            continue
        mid = row["id"]
        if mid not in expected:
            continue
        for index, code in expected[mid]:
            element = row["content"]["elements"][index]
            d = element["data"]
            require(element["type"] == "face" and str(d["id"]) == code, "表情依据错位")
            raw = d.get("name")
            match = re.fullmatch(r"/([A-Za-z一-鿿]{1,16})|\[([A-Za-z一-鿿]{1,16})\]", raw) if isinstance(raw, str) else None
            if match:
                labels[mid, index] = "[" + (match[1] or match[2]) + "]"
    terms = {folded(a) for a in aliases}
    return {k: name for k, name in labels.items() if not any(t in folded(name) for t in terms)}


class Catalog:
    def __init__(self, run, source, audit=None, config=None):
        self.run, self.source = run, source
        self.identities = load(safe_file(run, "identity.json"))
        self.path = safe_file(run, "messages.jsonl")
        self.positions, self.uses, self.suggestions = {}, defaultdict(list), {}
        self.offsets, self.times, self.breaks = array("Q"), array("Q"), bytearray()
        faces = defaultdict(list)
        window = deque()
        h = hashlib.sha256()
        with self.path.open("rb") as f:
            offset = 0
            for i, line in enumerate(f):
                h.update(line)
                r = json.loads(line)
                require(r["id"] not in self.positions and r["sender"] in self.identities, "消息定位或作者不可核实")
                self.positions[r["id"]] = i
                self.offsets.append(offset)
                offset += len(line)
                self.times.append(r["ms"])
                self.breaks.append(int(r["break_before"]))
                for index, part in enumerate(r["parts"]):
                    if part["type"] == "face":
                        faces[r["id"]].append((index, part["id"]))
                for k in set(images(r)):
                    self.uses[k].append(i)
                day = (r["ms"] + 28_800_000) // 86_400_000
                if r["break_before"] or day not in self.suggestions:
                    window.clear()
                while window and r["ms"] - self.times[window[0]] > 60_000:
                    window.popleft()
                window.append(i)
                if day not in self.suggestions or len(window) > self.suggestions[day][0]:
                    self.suggestions[day] = (len(window), window[len(window)//2])
        self.signature = h.hexdigest()
        self.faces = face_labels(source, audit, config, faces) if audit and not audit.get("demo") else {}
        self.stats_hash = digest(safe_file(run, "stats.json").read_bytes())
        self.review = {}
        self.chunk_offsets = {}
        self.evidence_media: EvidenceMedia | None = None
        self.evidence_paths = {}
        review = set(safe_file(run, "review_ids.txt").read_text(encoding="ascii").splitlines())
        removed = 0
        for e in lines(safe_file(run, "evidence.jsonl")):
            if e["id"] in review and e.get("reason") == "nearby_review":
                self.review[e["id"]] = {k: e[k] for k in ("sha256", "chunk", "line")}
                if "order" in e:
                    self.review[e["id"]]["position"] = e["order"] - 1 - removed
            if e.get("reason") != "kept":
                removed += 1
        require(set(self.review) == review, "隔离证据不完整")
        self.media = {i["key"]: i for i in lines(safe_file(run, "media.jsonl"))}
        for p in lines(safe_file(run, "priority.jsonl")):
            self.media[p["key"]].update(p)

    def read(self, start, end):
        require(0 <= start <= end < len(self.offsets), "无效消息范围")
        with self.path.open("rb") as f:
            f.seek(self.offsets[start])
            result = [json.loads(next(f)) for _ in range(end - start + 1)]
        for row in result:
            self._label(row)
        return result

    def _label(self, row):
        for i, p in enumerate(row["parts"]):
            if p["type"] == "face" and (row["id"], i) in self.faces:
                p["label"] = self.faces[row["id"], i]

    def evidence_rows(self, ids):
        """词条、奖项与题库经常指向同一条，按文件顺序一并取出。"""
        result = {}
        with self.path.open("rb") as f:
            for mid in sorted(set(ids).intersection(self.positions), key=self.positions.__getitem__):
                f.seek(self.offsets[self.positions[mid]])
                row = json.loads(f.readline())
                require(row["id"] == mid, "候选定位已变")
                self._label(row)
                result[mid] = row
        return result

    def _raw(self, mid):
        e = self.review[mid]
        name = e["chunk"]
        require(re.fullmatch(r"c[0-9]+\.jsonl", name), "隔离证据路径异常")
        path = safe_file(self.source, "chunks/" + name)
        with path.open("rb") as f:
            if name not in self.chunk_offsets:
                offsets, pos = array("Q"), 0
                for line in f:
                    offsets.append(pos)
                    pos += len(line)
                self.chunk_offsets[name] = offsets
            index = e["line"] - 1
            require(0 <= index < len(self.chunk_offsets[name]), "证据行号无效")
            f.seek(self.chunk_offsets[name][index])
            line = f.readline()
        require(e["sha256"] in (digest(line), digest(line.rstrip(b"\r\n"))), "原始依据已变化")
        row = json.loads(line)
        require(row["id"] == mid, "隔离编号不符")
        return row

    def evidence(self, mid, *, confirm=False):
        row = self._raw(mid)
        text, pictures = [], []
        for el in row["content"]["elements"]:
            kind, data = el["type"], el["data"]
            if kind in ("image", "market_face"):
                key = asset_key(el)
                if self.media.get(key, {}).get("path"):
                    pictures.append("image:" + key)
                elif self.evidence_media and (path := self.evidence_media.find(row, el)):
                    self.evidence_paths["evidence:" + key] = path
                    pictures.append("evidence:" + key)
                else:
                    require(not confirm, "图片无法核实，请保留隔离")
                    text.append("[图片无法核实，保留隔离]")
                    continue
                text.append("[图片，请核对使用现场]")
            elif kind == "at":
                uid = data.get("uin")
                require(not confirm or uid in self.identities, "提及身份无法核实，请保留隔离")
                text.append("@" + self.identities.get(uid, {}).get("nickname", "未核实"))
            elif kind == "reply":
                target = data.get("referencedMessageId")
                require(not confirm or target in self.positions, "引用无法核实，请保留隔离")
                text.append("[引用 " + str(target) + "]")
            else:
                text.append(data["text"] if kind == "text" else "[" + kind + "]")
        uid = row.get("sender", {}).get("uin")
        return dict(id=mid, nickname=self.identities.get(uid, {}).get("nickname", "待核实"),
                    time=local(row["timestamp"]).strftime("%Y-%m-%d %H:%M:%S"), text="".join(text),
                    images=pictures, inside=True, break_before=True)

    def suggestion(self, center):
        a = b = center
        while a > 0 and not self.breaks[a] and center - a < 20 and self.times[center] - self.times[a-1] <= 300_000:
            a -= 1
        while (b + 1 < len(self.times) and not self.breaks[b+1] and b - center < 20
               and self.times[b+1] - self.times[center] <= 300_000):
            b += 1
        rows = self.read(a, b)
        return dict(start=rows[0]["id"], end=rows[-1]["id"], highlights=[rows[center-a]["id"]])

    def clip(self, key, bounds):
        a, b = self.positions[bounds["start"]], self.positions[bounds["end"]]
        require(a <= b and all(a <= self.positions[k] <= b for k in bounds["highlights"]),
                "精彩点必须位于选定片段内")
        records = self.read(a, b)
        people = {r["sender"] for r in records}
        people.update(p["uin"] for r in records for p in r["parts"] if p["type"] == "at")
        evidence = {u: self.identities[u] for u in people}
        context = self.read(max(0, a-20), min(len(self.times)-1, b+20))
        title = f"{local(records[0]['ms']):%m月%d日 %H:%M} · {len(records)} 条"
        payload = dict(bounds, text=excerpt(records[0], self.identities), content=fingerprint(records),
                       context=fingerprint(context), people=fingerprint(evidence),
                       reason="按一分钟消息密度推荐，起止和精彩点须人工核对")
        return candidate("clip", key, title, payload, (k for row in records for k in images(row)))

    def _saved_clip(self, key, bounds):
        valid = [mid for mid in bounds["highlights"] if mid in self.positions]
        clip = self.clip(key, dict(bounds, highlights=valid))
        if valid != bounds["highlights"]:
            clip["payload"]["invalid"] = "精彩点已不在当前批次，请重新保存范围"
        return clip

    def candidates(self, ranges):
        for mid, ev in self.review.items():
            yield candidate("recovery", mid, "待复核 · " + mid, dict(ev, reason="邻近隔离，核实无关后须重算"))
        for key, data in self.media.items():
            payload = {k: data.get(k) for k in ("path", "quality", "sha256", "md5", "uses", "frames", "unsafe")}
            payload["family"] = None
            yield candidate("image", key, "图片 · " + key[:10], payload)
        last_end = -1
        for _, center in self.suggestions.values():
            key = local(self.times[center]).date().isoformat()
            bounds = ranges.get(key)
            if not bounds or not all(x in self.positions for x in (bounds["start"], bounds["end"])):
                if center <= last_end:
                    continue
                bounds = self.suggestion(center)
                if self.positions[bounds["start"]] <= last_end:
                    bounds["start"] = self.read(last_end + 1, last_end + 1)[0]["id"]
            last_end = self.positions[bounds["end"]]
            yield self._saved_clip(key, bounds)
        for key, bounds in ranges.items():
            if key.startswith("custom-") and bounds["start"] in self.positions and bounds["end"] in self.positions:
                yield self._saved_clip(key, bounds)

    def scene(self, item, extra):
        key, c, p = item["id"], item["category"], item["payload"]
        if c == "recovery":
            mid = key[9:]
            pivot = self.review[mid].get("position")
            if pivot is None:
                pivot = bisect_left(self.times, self._raw(mid)["timestamp"])
            start, end = max(0, pivot-5), min(len(self.times), pivot+5)
            result = list(_SceneRows(self, range(start, end), ()))
            result.insert(pivot - start, self.evidence(mid))
            return result
        if c == "clip":
            lo, hi = self.positions[p["start"]], self.positions[p["end"]]
            positions = range(max(0, lo-extra), min(len(self.times), hi+extra+1))
            return _SceneRows(self, positions, range(lo, hi+1))
        positions = self.uses.get(key, []) if c == "image" else [self.positions[x] for x in p.get("anchors", [])]
        return _SceneRows(self, positions)


class _SceneRows:
    """只保存定位；连续片段和分散的使用现场均每页只打开一次消息文件。"""

    def __init__(self, catalog, positions, selected=None):
        self.catalog = catalog
        self.positions = positions
        self.selected = selected

    def __len__(self):
        return len(self.positions)

    def position(self, mid):
        return self.positions.index(self.catalog.positions[mid])

    def __iter__(self):
        return self._rows(range(len(self)))

    @overload
    def __getitem__(self, index: int) -> dict: ...

    @overload
    def __getitem__(self, index: slice) -> list[dict]: ...

    def __getitem__(self, index):
        indices = range(len(self))[index]
        if isinstance(index, slice):
            return list(self._rows(indices))
        return next(self._rows([indices]))

    def _rows(self, indices):
        catalog = self.catalog
        with catalog.path.open("rb") as f:
            next_pos = None
            for i in indices:
                pos = self.positions[i]
                if pos != next_pos:
                    f.seek(catalog.offsets[pos])
                row = json.loads(f.readline())
                next_pos = pos + 1
                for n, part in enumerate(row["parts"]):
                    if part["type"] == "face" and (row["id"], n) in catalog.faces:
                        part["label"] = catalog.faces[row["id"], n]
                yield dict(id=row["id"], nickname=catalog.identities[row["sender"]]["nickname"],
                           time=local(row["ms"]).strftime("%Y-%m-%d %H:%M:%S"), text=excerpt(row, catalog.identities),
                           images=images(row), break_before=row["break_before"] or (i > 0 and pos != self.positions[i-1] + 1),
                           inside=self.selected is None or pos in self.selected)
