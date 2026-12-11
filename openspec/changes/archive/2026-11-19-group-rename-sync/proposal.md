# 群改名后团名不更新（含改回原名）

## Why

跑团记录与准备卡片的群名只在「开录 / 刷新准备卡片」那一刻取一次，之后再也不看：

- 开录时 `cached_group_name()` 写进 `meta.group_name`，进程级缓存 `_group_name_cache` 更是保存到进程结束；
- `_ensure_record_group_name()` 只在**字段为空**时兜底补写（结束/恢复路径）；
- 心跳虽然有 `fetch_group_list()`（每 5 分钟一次，用于判断群解散），但只取了群号集合，不看名字。

于是群改名后（尤其是先改名、又改回原名），记录与准备卡片上一直是旧名字，用户看到的团名与群名脱节。

## What Changes

- `core/onebot_client.py`：新增 `fetch_group_names()` → `{群号: 群名}`；`fetch_group_list()` 改为复用它的键（一次 HTTP，两种用法）。
- `plugins/trpg_session/__init__.py`：
  - 新增 `_sync_group_name(group_id, name)`：更新进程缓存、把新名字写进**正在录制**的 `meta.group_name`、写进**准备中**的 `pending.json`；名字为空时不动。
  - 心跳改用 `fetch_group_names()`：解散判断用键集合，同时对「正在录制 / 正在准备」的群做群名同步（改名、改回原名都会生效）。
- 已归档（已 `end`）的记录保持历史值：它们不在 `recording_sessions` 里，心跳不会碰。

## Capabilities

### Modified Capabilities

- `trpg-session-recording`：群名在录制/准备期间的同步口径。

## Scope and Compatibility

- 只影响「正在准备 / 正在录制」：已结束的记录仍是结束时的名字。
- 心跳本来就是每 5 分钟一次并已请求 `get_group_list`，不新增请求；`fetch_group_list` 的返回值语义不变。
- 版本 2.4.1。

## Acceptance Criteria

| 编号 | 可执行验证 | 通过条件 |
|---|---|---|
| AC01 改名同步 | `python -m pytest test/test_trpg_session.py -q -k GroupRename` | 录制中 `meta.group_name` 由「旧团名」变「新团名」 |
| AC02 改回原名 | 同上 | 再改回顾名后 `meta.group_name` 回到「旧团名」 |
| AC03 准备卡片 | 同上 | `pending.json` 的 `group_name` 同步更新 |
| AC04 缓存刷新 | 同上 | 心跳后 `cached_group_name()` 直接返回新名字，不再打接口 |
| AC05 已结束不改 | 同上 | 结束后心跳不修改 `meta.group_name` |
| AC06 解散判断不变 | `python -m pytest test/test_trpg_session.py -q -k Heartbeat` | 群不在列表时仍自动归档 |
| AC07 全量回归 | `python -m pytest -q` | 全绿 |
| AC08 文档与归档 | `openspec validate trpg-session-recording --strict`；归档与实现同一 commit | `CHANGELOG [2.4.1]` 与 `BOTERO_VERSION` 一致 |
