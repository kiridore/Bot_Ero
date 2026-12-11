"""议事厅孤儿时间线事件清理脚本自检：dry-run 不动库、--apply 才删、已读回执级联清除。

用临时 DB（绝不触碰真实 data.db），以子进程运行 scripts/purge_forum_timeline_orphans.py。
独立进程运行: python test/scripts/check_purge_forum_timeline_orphans.py
（pytest 由 test/test_webapp_api_suites.py 子进程纳入统一回归）
"""

import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

_tmp = tempfile.mkdtemp(prefix="botero_purge_forum_test_")
_db = os.path.join(_tmp, "test.db")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _env import write_config  # 同目录 helper：生成临时 config.yaml

os.environ["BOTERO_CONFIG"] = write_config(_tmp, paths={"db": _db})

from core.database_manager import init_schema  # noqa: E402

SCRIPT = PROJECT_ROOT / "scripts" / "purge_forum_timeline_orphans.py"
NOW = "2026-12-12 10:00:00"
fail = 0


def check(name, ok, extra=""):
    global fail
    print(f"{'ok' if ok else 'FAIL'} - {name}" + (f" {extra}" if extra else ""))
    if not ok:
        fail += 1


_conn = sqlite3.connect(_db)
init_schema(_conn, _conn.cursor())
_c = _conn.cursor()

# 存活帖子 + 存活评论 + 软删占位评论；帖 2 已不存在（其评论 12 也已不存在）
_c.execute(
    "INSERT INTO forum_posts (id, author_user_id, type, title, body_json, status,"
    " pinned, created_at, updated_at) VALUES (1, '1', 'post', '活帖', '', 'open', 0, ?, ?)",
    (NOW, NOW),
)
for cid, body, status in ((10, "活评论", "ok"), (11, "", "deleted")):
    _c.execute(
        "INSERT INTO forum_comments (id, post_id, author_user_id, body_text, status, created_at)"
        " VALUES (?, 1, '1', ?, ?, ?)",
        (cid, body, status, NOW),
    )

# 事件：3 条应保留（活帖 / 活评论 / 活帖的投票结束）+ 4 条孤儿 + 1 条非 forum 源
events = [
    ("e_post_live", "forum", "forum_post:1", True),
    ("e_comment_live", "forum", "forum_comment:10", True),
    ("e_close_live", "forum", "forum_poll_close:1", True),
    ("e_post_gone", "forum", "forum_post:2", False),
    ("e_comment_gone", "forum", "forum_comment:12", False),
    ("e_comment_soft", "forum", "forum_comment:11", False),
    ("e_close_gone", "forum", "forum_poll_close:2", False),
    ("e_tools", "tools", "tools_link:1", True),
]
for eid, source, key, _ in events:
    _c.execute(
        "INSERT INTO timeline_events (id, source, received_at, actor_id, title, dedup_key)"
        " VALUES (?, ?, ?, '1', ?, ?)",
        (eid, source, NOW, f"标题 {key}", key),
    )
# 已读回执：孤儿事件 1 条（应随事件级联消失）+ 存活事件 1 条（应保留）
for uid, eid in (("1", "e_comment_gone"), ("1", "e_post_live")):
    _c.execute("INSERT INTO timeline_read_events (user_id, event_id) VALUES (?, ?)", (uid, eid))
_conn.commit()

ORPHAN_KEYS = {"forum_post:2", "forum_comment:12", "forum_comment:11", "forum_poll_close:2"}
KEEP_KEYS = {"forum_post:1", "forum_comment:10", "forum_poll_close:1", "tools_link:1"}


def run_script(*args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=PROJECT_ROOT, env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=120,
    )


def keys():
    _conn.commit()
    return {row[0] for row in _conn.execute("SELECT dedup_key FROM timeline_events")}


# —— dry-run：列出 4 条，不动库 ——
p = run_script()
check("dry-run 退出码 0", p.returncode == 0, p.stderr[-400:])
check("dry-run 列出全部 4 条孤儿", all(k in p.stdout for k in ORPHAN_KEYS), p.stdout)
check("dry-run 不列存活事件", not any(k in p.stdout for k in KEEP_KEYS), p.stdout)
check("dry-run 未改动数据库", keys() == ORPHAN_KEYS | KEEP_KEYS)
check("dry-run 提示加 --apply", "--apply" in p.stdout, p.stdout)

# —— --apply：只删孤儿，已读回执级联 ——
p = run_script("--apply")
check("apply 退出码 0", p.returncode == 0, p.stderr[-400:])
check("apply 报告删除 4 条", "已删除 4 条事件" in p.stdout, p.stdout)
check("只剩存活事件", keys() == KEEP_KEYS, sorted(keys()))
check(
    "孤儿事件的已读回执已级联删除",
    _conn.execute(
        "SELECT COUNT(*) FROM timeline_read_events WHERE event_id = 'e_comment_gone'"
    ).fetchone()[0] == 0,
)
check(
    "存活事件的已读回执保留",
    _conn.execute(
        "SELECT COUNT(*) FROM timeline_read_events WHERE event_id = 'e_post_live'"
    ).fetchone()[0] == 1,
)

# —— 幂等：再跑一次无事可做 ——
p = run_script("--apply")
check("重复执行提示无需清理", "没有孤儿事件" in p.stdout, p.stdout)
check("重复执行后数据不变", keys() == KEEP_KEYS)

_conn.close()

print()
print("PASS" if fail == 0 else f"{fail} FAILURES")
raise SystemExit(1 if fail else 0)
