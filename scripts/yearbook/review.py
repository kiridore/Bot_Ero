"""年鉴本机审核库。工作台传入本批的语义数据（包括实际文件摘要），不从旧批补候选。"""
import hashlib
import json
import sqlite3
import stat
import threading
from collections import defaultdict
from graphlib import TopologicalSorter
from pathlib import Path
from typing import Callable, NamedTuple


CATEGORIES = ("recovery", "clip", "image", "word", "fun", "award", "game", "bot")
PURPOSES = ("replay", "excerpt", "game", "share", "offline")

_SCHEMA = """
BEGIN EXCLUSIVE;
CREATE TABLE meta (singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                   revision INTEGER NOT NULL CHECK(revision>=0), rule TEXT NOT NULL, change_id TEXT);
INSERT INTO meta VALUES (1, 0, '', NULL);
CREATE TABLE items (id TEXT PRIMARY KEY, category TEXT NOT NULL, title TEXT NOT NULL,
                    payload TEXT NOT NULL, fingerprint TEXT NOT NULL);
CREATE INDEX by_category ON items(category);
CREATE TABLE links (item TEXT REFERENCES items(id) ON DELETE CASCADE, position INTEGER,
                    dep TEXT NOT NULL, PRIMARY KEY(item, position));
CREATE TABLE decisions (item TEXT REFERENCES items(id) ON DELETE CASCADE, purpose TEXT,
                        state TEXT NOT NULL, reason TEXT NOT NULL, fingerprint TEXT NOT NULL,
                        PRIMARY KEY(item, purpose));
CREATE TABLE withdrawals (item TEXT PRIMARY KEY);
CREATE TABLE resolutions (kind TEXT, key TEXT, value TEXT NOT NULL, PRIMARY KEY(kind, key));
CREATE TABLE progress (singleton INTEGER PRIMARY KEY CHECK(singleton=1), value TEXT NOT NULL);
INSERT INTO progress VALUES (1, '{}');
PRAGMA user_version=1;
COMMIT;
"""


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(*fields) -> str:
    return hashlib.sha256(_json(fields).encode()).hexdigest()


def _name(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


class _Row(NamedTuple):
    category: str
    title: str
    payload: str
    fingerprint: str


def _snapshot(items: list[dict], rule: str) -> dict[str, _Row]:
    """按依赖顺序计算指纹。缺失的依赖保留边，撤项不能把原对象变成无依赖对象。"""
    by_id = {}
    for item in items:
        if (not isinstance(item, dict) or not _name(item.get("id")) or item["id"] in by_id
                or item.get("category") not in CATEGORIES or not isinstance(item.get("title"), str)
                or not isinstance(item.get("payload"), dict) or not isinstance(item.get("deps"), list)
                or not all(map(_name, item["deps"]))):
            raise ValueError("审核候选格式错误或编号重复")
        by_id[item["id"]] = item
    graph = {key: item["deps"] for key, item in by_id.items()}
    fingerprints = {}
    for key in TopologicalSorter(graph).static_order():
        if key in by_id:
            item = by_id[key]
            payload = item["payload"].copy()
            payload.pop("uses", None)  # 仅排队次数；依赖次数的衍生项在自身保存实际依据。
            deps = [(dep, fingerprints.get(dep)) for dep in graph[key]]
            fingerprints[key] = _digest(rule, key, item["category"], payload, deps)
    return {key: _Row(item["category"], item["title"], _json(item["payload"]), fingerprints[key])
            for key, item in by_id.items()}


def selection_state(key: str, states: dict[str, str]) -> str:
    """旧版正选：浏览不等于选入，其他用途也不能替代片段回放确认。"""
    if "rejected" in states.values():
        return "rejected"
    if "changed" in states.values():
        return "changed"
    if key.startswith("clip:"):
        return states.get("replay", "pending")
    return "approved" if "approved" in states.values() else "pending"


def quote_ids(payload):
    basis = payload.get("basis")
    if not isinstance(basis, dict):
        return []
    # 旧候选也有题型和有序锚点；只追踪实际摘录，不把行为依据、图片或排名当成引语。
    anchors = payload.get("anchors", [])
    if basis.get("mode") in ("连续复读", "集体复读"):
        return anchors
    question = basis.get("question")
    if isinstance(question, dict):
        if question.get("variant") == "text":
            return anchors
        if question.get("variant") in ("speaker", "image", "action"):
            return anchors[:1]
    return basis.get("quote_ids", [])


def personal_quote(item):
    payload = item["payload"]
    basis = payload.get("basis")
    if item["category"] in ("word", "fun") and isinstance(basis, dict) and basis.get("sender"):
        return quote_ids(payload)
    return []


def _clip_range(payload):
    if "start" in payload and "end" in payload:
        return _digest(payload["start"], payload["end"])


class ReviewStore:
    """独占连接直至 close；后台同步与前台读取串行，不将未提交状态缓存到连接外。"""

    def __init__(self, path: Path):
        self.before_change: Callable[[set[str], int], str | None] | None = None
        self._lock = threading.RLock()
        self.change: dict = {}
        try:
            info = path.lstat()
        except FileNotFoundError:
            new = True
        else:
            new = False
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_size
                    or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError("审核库为空或不是独立文件")
        self._db = sqlite3.connect(path, timeout=0, check_same_thread=False)
        try:
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.execute("PRAGMA locking_mode=EXCLUSIVE")
            if new:
                self._db.executescript(_SCHEMA)
            else:
                with self._db:
                    self._db.execute("BEGIN EXCLUSIVE")
                    self._verify()
        except BaseException:
            self.close()
            raise

    def _verify(self):
        db = self._db
        if (db.execute("PRAGMA user_version").fetchone() != (1,)
                or db.execute("PRAGMA quick_check").fetchone() != ("ok",)
                or db.execute("PRAGMA foreign_key_check").fetchone()):
            raise ValueError("审核库损坏或版本不兼容")
        meta = db.execute("SELECT revision,rule,change_id FROM meta WHERE singleton=1").fetchone()
        if not meta or not isinstance(meta[0], int):
            raise ValueError("审核修订记录损坏")
        rows = _snapshot(self.items(), meta[1])
        for key, digest in db.execute("SELECT id,fingerprint FROM items"):
            if digest != rows[key].fingerprint:
                raise ValueError("候选与依赖指纹不符")
        for key, purpose, state, reason, digest in db.execute(
                "SELECT item,purpose,state,reason,fingerprint FROM decisions"):
            if (purpose not in PURPOSES or state not in ("approved", "pending", "rejected", "changed")
                    or digest != _digest(rows[key].fingerprint, purpose, state, reason)):
                raise ValueError("审核决定与依据不符")
        db.execute("SELECT item FROM withdrawals LIMIT 1")
        db.execute("SELECT kind,key,value FROM resolutions LIMIT 1")
        self.load_progress()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @property
    def revision(self) -> int:
        with self._lock:
            return self._db.execute("SELECT revision FROM meta").fetchone()[0]

    @property
    def change_id(self) -> str | None:
        with self._lock:
            return self._db.execute("SELECT change_id FROM meta").fetchone()[0]

    @property
    def lock(self):
        return self._lock

    def _advance(self, affected: set[str] | None = None, **operation):
        revision = self.revision + 1
        change_id = None
        if affected and self.before_change:
            self.change = operation
            try:
                change_id = self.before_change(affected, revision)
            finally:
                self.change = {}
            if change_id is not None and not _name(change_id):
                raise ValueError("停用变更编号无效")
        self._db.execute("UPDATE meta SET revision=?, change_id=coalesce(?,change_id)", (revision, change_id))

    def sync(self, items: list[dict], rule: str, *, resolutions=()) -> set[str]:
        if not isinstance(items, list) or not _name(rule):
            raise ValueError("缺少候选清单或规则版本")
        with self._lock, self._db as db:
            rows = _snapshot(items, rule)
            old = {row[0]: _Row(*row[1:]) for row in db.execute("SELECT id,category,title,payload,fingerprint FROM items")}
            removed = old.keys() - rows.keys()
            updates = [item for item in items if rows[item["id"]] != old.get(item["id"])]
            rule_changed = db.execute("SELECT rule FROM meta").fetchone()[0] != rule
            # 旧库可能已经撤下原话，却未关联当时的复读或题干；未改动的候选也须核对。
            blocked_quotes = self.resolutions("withdrawn_quote")
            linked = set()
            if blocked_quotes:
                linked = {item["id"] for item in items
                          if any(mid in blocked_quotes for mid in quote_ids(item["payload"]))} - self.withdrawn_ids()
            if not (updates or removed or rule_changed or resolutions or linked):
                return set()
            db.executemany("INSERT OR REPLACE INTO resolutions VALUES (?,?,?)",
                           ((kind, key, _json(value)) for kind, key, value in resolutions))
            changed = {key for key in rows.keys() & old.keys() if rows[key].fingerprint != old[key].fingerprint}
            affected = self.impacted(removed) if removed else set()
            if rule_changed:
                db.execute("DELETE FROM resolutions WHERE kind='access'")
            # 例外排除不能因某批缺少原图、下一批找回同编号而被默认选择覆盖。
            for key in removed:
                db.execute("""INSERT OR REPLACE INTO resolutions
                              SELECT 'excluded:' || purpose, item, 'true' FROM decisions
                              WHERE item=? AND state='rejected'""", (key,))
            db.executemany("DELETE FROM items WHERE id=?", ((key,) for key in removed))
            db.executemany("""INSERT INTO items VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                              category=excluded.category,title=excluded.title,payload=excluded.payload,
                              fingerprint=excluded.fingerprint""",
                           ((item["id"], *rows[item["id"]]) for item in updates))
            db.executemany("DELETE FROM links WHERE item=?", ((key,) for key in changed))
            db.executemany("INSERT INTO links VALUES (?,?,?)",
                           ((item["id"], pos, dep) for item in updates for pos, dep in enumerate(item["deps"])
                            if item["id"] in changed or item["id"] not in old))
            for kind, key in db.execute("SELECT kind,key FROM resolutions WHERE kind LIKE 'excluded:%'").fetchall():
                if key in rows:
                    self._record(key, kind.split(":", 1)[1], "rejected", "沿用已有排除", rows[key].fingerprint)
                    db.execute("DELETE FROM resolutions WHERE kind=? AND key=?", (kind, key))
            blocked = self.resolutions("withdrawn_range")
            if blocked:
                db.executemany("INSERT OR IGNORE INTO withdrawals VALUES (?)",
                               ((item["id"],) for item in updates if item["category"] == "clip"
                                and _clip_range(item["payload"]) in blocked))
            if linked:
                db.executemany("INSERT INTO withdrawals VALUES (?)", ((key,) for key in linked))
                db.executemany("DELETE FROM decisions WHERE item=?", ((key,) for key in linked))
                affected.update(linked)
            db.execute("UPDATE meta SET rule=?", (rule,))
            for key in changed:
                if rule_changed:
                    reason = "适用规则变化"
                elif old[key].category != rows[key].category or old[key].payload != rows[key].payload:
                    reason = "内容或范围变化"
                else:
                    reason = "关联依据变化"
                for purpose, state in db.execute("SELECT purpose,state FROM decisions WHERE item=?", (key,)).fetchall():
                    if state == "approved":
                        affected.add(key)
                    self._record(key, purpose, "changed" if state == "approved" else state, reason, rows[key].fingerprint)
            affected = self.impacted(affected) if affected else set()
            if rule_changed and old:
                affected.add("rules")  # 纯统计包也受到全局排除规则影响。
            self._advance(affected, kind="sync", resolutions=list(resolutions))
            return changed | removed | linked | (rows.keys() - old.keys())

    def get(self, item_id: str) -> dict:
        with self._lock:
            row = self._db.execute("SELECT category,title,payload FROM items WHERE id=?", (item_id,)).fetchone()
            if not row:
                raise KeyError(item_id)
            deps = self._db.execute("SELECT dep FROM links WHERE item=? ORDER BY position", (item_id,))
            return dict(id=item_id, category=row[0], title=row[1], payload=json.loads(row[2]),
                        deps=[dep for dep, in deps])

    def items(self, category: str | None = None) -> list[dict]:
        with self._lock:
            if category is not None and category not in CATEGORIES:
                raise ValueError("无效审核类别")
            if category is None:
                rows = self._db.execute("SELECT id,category,title,payload FROM items")
            else:
                rows = self._db.execute("SELECT id,category,title,payload FROM items WHERE category=?", (category,))
            result = {key: dict(id=key, category=kind, title=title, payload=json.loads(payload), deps=[])
                      for key, kind, title, payload in rows}
            for key, dep in self._db.execute("SELECT item,dep FROM links ORDER BY item,position"):
                if key in result:
                    result[key]["deps"].append(dep)
            return list(result.values())

    def _decision(self, item_id: str, purpose: str) -> tuple[str, str]:
        if purpose not in PURPOSES:
            raise ValueError("无效素材用途")
        with self._lock:
            if self.withdrawn(item_id):
                return "rejected", "已撤下"
            row = self._db.execute("SELECT state,reason FROM decisions WHERE item=? AND purpose=?", (item_id, purpose))
            return row.fetchone() or ("pending", "")

    def statuses(self) -> dict[str, dict[str, str]]:
        """仅返回已有决定；撤下项单列在 withdrawn_ids，不为待审队列展开五列。"""
        with self._lock:
            result = {}
            for key, purpose, state in self._db.execute("SELECT item,purpose,state FROM decisions"):
                result.setdefault(key, {})[purpose] = state
            return result

    def state(self, item_id: str, purpose: str) -> str:
        return self._decision(item_id, purpose)[0]

    def reason(self, item_id: str, purpose: str) -> str:
        return self._decision(item_id, purpose)[1]

    def _record(self, key, purpose, state, reason, digest):
        self._db.execute("INSERT OR REPLACE INTO decisions VALUES (?,?,?,?,?)",
                         (key, purpose, state, reason, _digest(digest, purpose, state, reason)))

    def decide(self, ids: list[str], purposes: list[str] | None, decision: str, reason: str = "", *, related=()) -> None:
        if (not isinstance(ids, list) or not ids or not all(map(_name, ids))
                or (purposes is not None and (not isinstance(purposes, list) or not purposes
                                             or not all(p in PURPOSES for p in purposes)))
                or decision not in ("approved", "rejected", "pending") or not isinstance(reason, str)):
            raise ValueError("审核对象、用途或决定无效")
        with self._lock, self._db as db:
            revoked, images = set(), set()
            for key in ids:
                row = db.execute("SELECT fingerprint,category FROM items WHERE id=?", (key,)).fetchone()
                if not row or self.withdrawn(key):
                    raise ValueError("候选不存在或已撤下")
                if purposes is None:
                    # 仅在明确操作这项时收敛旧决定；继续用旧库可识别的原生槽位。
                    previous = dict(db.execute("SELECT purpose,state FROM decisions WHERE item=?", (key,)))
                    prior = selection_state(key, previous)
                    if decision == "approved" and prior == "rejected":
                        raise ValueError("请先明确取消排除")
                    db.execute("DELETE FROM decisions WHERE item=?", (key,))
                    slot = {"image": "replay", "clip": "replay", "game": "game"}.get(row[1], "excerpt")
                    changes = [(slot, prior)]
                else:
                    changes = [(p, self.state(key, p)) for p in purposes]
                for purpose, prior in changes:
                    if decision != "approved" and prior == "approved":
                        revoked.add(key)
                    if purpose == "replay" and row[1] == "image":
                        if purposes is not None and decision == "approved" and prior in ("rejected", "changed"):
                            raise ValueError("请先明确取消配图排除，再重新选择片段")
                        if (prior in ("rejected", "changed")) != (decision == "rejected"):
                            images.add(key)
                    self._record(key, purpose, decision, reason, row[0])
            if images:
                for clip in self.impacted(images) - images:
                    selected = db.execute("""SELECT i.fingerprint FROM items i JOIN decisions d ON i.id=d.item
                                             WHERE i.id=? AND i.category='clip'
                                             AND d.purpose='replay' AND d.state='approved'""", (clip,)).fetchone()
                    if selected:
                        self._record(clip, "replay", "changed", "配图排除变化，请重新选择片段", selected[0])
                revoked.update(images)
            if related:
                self._invalidate([*revoked, *related], kind="decide", ids=ids, related=related,
                                 purposes=purposes, decision=decision, reason=reason)
            else:
                self._advance(self.impacted(revoked) if revoked else set(), kind="decide", ids=ids,
                              purposes=purposes, decision=decision, reason=reason)

    def allowed(self, item_id: str, purpose: str) -> bool:
        if not _name(item_id) or purpose not in PURPOSES:
            return False
        with self._lock:
            # 回放只选择片段本身；配图例外由最终可见消息裁剪，不授予图本身其他用途。
            if purpose == "replay" and self._db.execute(
                    "SELECT 1 FROM items WHERE id=? AND category='clip'", (item_id,)).fetchone():
                return self.state(item_id, purpose) == "approved"
            denied = self._db.execute("""
                WITH RECURSIVE required(id) AS (
                    VALUES(?) UNION SELECT dep FROM links JOIN required ON item=required.id
                )
                SELECT 1 FROM required r
                LEFT JOIN decisions d ON d.item=r.id AND d.purpose=?
                LEFT JOIN withdrawals w ON w.item=r.id
                WHERE d.state IS NOT 'approved' OR w.item IS NOT NULL LIMIT 1
            """, (item_id, purpose)).fetchone()
            return not denied

    def impacted(self, ids: list[str] | set[str]) -> set[str]:
        with self._lock:
            reverse = defaultdict(list)
            for key, dep in self._db.execute("SELECT item,dep FROM links"):
                reverse[dep].append(key)
            result = set(ids)
            todo = list(result)
            while todo:
                for key in reverse.get(todo.pop(), ()):
                    if key not in result:
                        result.add(key)
                        todo.append(key)
            return result

    def withdrawn_ids(self) -> set[str]:
        with self._lock:
            return {key for key, in self._db.execute("SELECT item FROM withdrawals")}

    def withdrawn(self, item_id: str) -> bool:
        with self._lock:
            return bool(self._db.execute("SELECT 1 FROM withdrawals WHERE item=?", (item_id,)).fetchone())

    def withdrawal_scope(self, ids) -> set[str]:
        keys = set(ids)
        clips = {item["id"]: _clip_range(item["payload"]) for item in self.items("clip")}
        ranges = {clips[k] for k in keys if clips.get(k)}
        return keys | {k for k, span in clips.items() if span in ranges}

    def withdraw(self, ids: list[str], *, quotes=(), related=()) -> None:
        if not isinstance(ids, list) or not ids or not all(map(_name, ids)):
            raise ValueError("撤下对象无效")
        with self._lock, self._db as db:
            # 范围与编号同时保留，重导、另取编号或改精彩点都不能复活同一段聊天。
            ids = sorted(self.withdrawal_scope(ids))
            for key in ids:
                row = db.execute("SELECT payload FROM items WHERE id=? AND category='clip'", (key,)).fetchone()
                if row and (span := _clip_range(json.loads(row[0]))):
                    db.execute("INSERT OR IGNORE INTO resolutions VALUES ('withdrawn_range', ?, 'true')", (span,))
            db.executemany("INSERT OR IGNORE INTO withdrawals VALUES (?)", ((key,) for key in ids))
            db.executemany("DELETE FROM decisions WHERE item=?", ((key,) for key in ids))
            db.executemany("INSERT OR IGNORE INTO resolutions VALUES ('withdrawn_quote', ?, 'true')",
                           ((mid,) for mid in quotes))
            self._invalidate([*ids, *related], kind="withdraw", ids=ids, quotes=quotes, related=related)

    def invalidate(self, ids: list[str], *, resolutions=()) -> None:
        if not isinstance(ids, list) or not ids or not all(map(_name, ids)):
            raise ValueError("待确认对象无效")
        with self._lock, self._db as db:
            db.execute("BEGIN")
            db.executemany("INSERT OR REPLACE INTO resolutions VALUES (?,?,?)",
                           ((kind, key, _json(value)) for kind, key, value in resolutions))
            self._invalidate(ids, kind="invalidate", ids=ids)

    def _invalidate(self, keys, **operation):
        affected = self.impacted(keys)
        for key in affected:
            rows = self._db.execute("""SELECT purpose,i.fingerprint FROM decisions d JOIN items i ON i.id=d.item
                                       WHERE d.item=? AND d.state='approved'""", (key,)).fetchall()
            for purpose, digest in rows:
                self._record(key, purpose, "changed", "撤下或授权变更，需重新确认", digest)
        self._advance(affected, **operation)

    def resolve(self, kind: str, key: str, value: dict) -> None:
        if not _name(kind) or not _name(key) or not isinstance(value, dict):
            raise ValueError("复核记录无效")
        with self._lock, self._db as db:
            db.execute("INSERT OR REPLACE INTO resolutions VALUES (?,?,?)", (kind, key, _json(value)))
            self._advance()

    def resolutions(self, kind: str) -> dict[str, dict]:
        with self._lock:
            rows = self._db.execute("SELECT key,value FROM resolutions WHERE kind=?", (kind,))
            return {key: json.loads(value) for key, value in rows}

    def save_progress(self, value: dict) -> None:
        if not isinstance(value, dict):
            raise ValueError("进度无效")
        with self._lock, self._db as db:
            db.execute("UPDATE progress SET value=?", (_json(value),))

    def load_progress(self) -> dict:
        with self._lock:
            return json.loads(self._db.execute("SELECT value FROM progress").fetchone()[0])
