# 群名同步 — 验收记录

实施分支：`master`；版本 2.4.1。

| 验收项 | 证据 | 结果 |
|---|---|---|
| AC01 改名同步 | `TestGroupRename::test_rename_updates_recording_title` | 通过 |
| AC02 改回原名 | `test_rename_back_restores_title` | 通过 |
| AC03 准备卡片 | `test_rename_updates_pending_card` | 通过 |
| AC04 缓存刷新 | `test_rename_refreshes_name_cache`（`resolve_group_name` 未被调用） | 通过 |
| AC05 已结束不改 | `test_finished_record_keeps_history` | 通过 |
| AC06 解散判断不变 | `TestHeartbeat`、`TestPendingCleanup` 全过 | 通过 |
| AC07 全量回归 | `python -m pytest -q` → **1065 passed**（5:56） | 通过 |
| AC08 文档与归档 | `openspec validate trpg-session-recording --strict` valid；`CHANGELOG [2.4.1]` 与 `BOTERO_VERSION = "2.4.1"` 一致；同一 commit 归档 | 通过 |

## 时间线（修前 / 修后）

| 时刻 | 修前 `meta.group_name` | 修后 |
|---|---|---|
| 开录 | 旧团名 | 旧团名 |
| 群里改名 → 新团名（5 分钟内） | 旧团名 | **新团名** |
| 再改回旧团名（5 分钟内） | 旧团名 | **旧团名** |
| 结束录制后群里改名 | 旧团名 | 旧团名（保持历史） |

## 注意

- 同步粒度是心跳周期（`HEARTBEAT_MINUTES = 5`），改名后最多 5 分钟才反映到页面；网页侧需要**重新打开/刷新记录列表**才看到（列表本身不轮询）。
- 已结束的记录不跟随群名变化是刻意的：那是这场团的正式名字。
