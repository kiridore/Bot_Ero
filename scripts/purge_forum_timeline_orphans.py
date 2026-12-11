"""议事厅孤儿时间线事件清理脚本：删除「帖子/评论已不存在、但卡片还在时间线上」的残留事件。

背景：2.4.3 之前 `DELETE /api/forum/posts/{id}` 只撤回 `forum_post:{id}`，帖下每条回复
`forum_comment:{id}` 与投票结束 `forum_poll_close:{id}` 留在信息流里，点开是 404。
2.4.3 起删帖会连带撤回，但**此前**已删的帖子只能靠本脚本清一次。

判定（仅 `source='forum'`）：
- `forum_comment:<id>`：评论行已不存在，或已软删占位（`status='deleted'`，按既有语义其事件本就该撤回）
- `forum_poll_close:<post_id>` / `forum_post:<post_id>`：帖子行已不存在

删除走 `DELETE FROM timeline_events`，并开 `PRAGMA foreign_keys=ON`，让
`timeline_read_events` 的 `ON DELETE CASCADE` 一并清掉对应已读回执。

触碰**真实 data.db**（非测试），须在项目根目录运行。默认只列清单不动库：
    python scripts/purge_forum_timeline_orphans.py            # 只报告
    python scripts/purge_forum_timeline_orphans.py --apply     # 真删
"""

import argparse
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core import config  # noqa: E402

# dedup_key 前缀长度决定 id 起始位置：'forum_comment:' 14、'forum_poll_close:' 17、'forum_post:' 11
_COMMENT_SQL = """
    SELECT e.id, e.dedup_key, e.received_at, e.title, '评论已删除' AS reason
    FROM timeline_events e
    WHERE e.source = 'forum' AND e.dedup_key LIKE 'forum_comment:%'
      AND (
        NOT EXISTS (SELECT 1 FROM forum_comments c
                    WHERE c.id = CAST(substr(e.dedup_key, 15) AS INTEGER))
        OR EXISTS (SELECT 1 FROM forum_comments c
                   WHERE c.id = CAST(substr(e.dedup_key, 15) AS INTEGER)
                     AND c.status = 'deleted')
      )
"""
_POLL_CLOSE_SQL = """
    SELECT e.id, e.dedup_key, e.received_at, e.title, '投票帖已删除' AS reason
    FROM timeline_events e
    WHERE e.source = 'forum' AND e.dedup_key LIKE 'forum_poll_close:%'
      AND NOT EXISTS (SELECT 1 FROM forum_posts p
                      WHERE p.id = CAST(substr(e.dedup_key, 18) AS INTEGER))
"""
_POST_SQL = """
    SELECT e.id, e.dedup_key, e.received_at, e.title, '帖子已删除' AS reason
    FROM timeline_events e
    WHERE e.source = 'forum' AND e.dedup_key LIKE 'forum_post:%'
      AND NOT EXISTS (SELECT 1 FROM forum_posts p
                      WHERE p.id = CAST(substr(e.dedup_key, 12) AS INTEGER))
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="清理议事厅孤儿时间线事件（真实 data.db）")
    parser.add_argument("--apply", action="store_true", help="真的删除（默认只列清单）")
    args = parser.parse_args()

    conn = sqlite3.connect(str(config.DB_PATH))
    conn.execute("PRAGMA foreign_keys=ON")
    cur = conn.cursor()
    try:
        rows = []
        for sql in (_COMMENT_SQL, _POLL_CLOSE_SQL, _POST_SQL):
            cur.execute(sql)
            rows.extend(cur.fetchall())

        if not rows:
            print("没有孤儿事件，无需清理。")
            return

        for event_id, key, received_at, title, reason in rows:
            print(f"  [{reason}] {received_at}  {key}  {title}")
        print(f"\n共 {len(rows)} 条孤儿事件。")

        if not args.apply:
            print("未改动（dry-run）。确认无误后加 --apply 执行删除。")
            return

        deleted = 0
        for event_id, *_ in rows:
            cur.execute("DELETE FROM timeline_events WHERE id = ?", (event_id,))
            deleted += cur.rowcount
        conn.commit()
        print(f"已删除 {deleted} 条事件（对应已读回执经 FK CASCADE 一并清除）。")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
