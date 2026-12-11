# 删帖后，该帖回复的时间线事件滞留不删

## Why

所有者原始报告：

> 在议事厅删除了帖子后，时间线对应的帖子消失了，但是如果帖子有回复，回复的时间线时间不会正常删除

现状核对（`webapp/forum/app.py::delete_post`）：删帖只撤回 `forum_post:{id}` 一条事件，而该帖的派生事件另有两条来源：

| 事件 key | 何时产生 | 帖被硬删后 |
|---|---|---|
| `forum_comment:{comment_id}` | 每条评论/回复（`_emit_comment_event`） | 评论行被 FK 级联删除，事件留在信息流里，点开目标 `/forum/{post_id}` 已 404 |
| `forum_poll_close:{post_id}` | 投票手动关闭（`close_poll` 路由）或过期自动关闭（`plugins/forum_notify`） | 同上，残留「投票「X」已结束」卡片指向 404 |

`delete_post` 是物理删除（`DELETE FROM forum_posts`，FK CASCADE 清评论/选项/投票/标签关联），所以删完之后再想按帖反查评论 id 已经查不到了——必须在删除之前取。

## What Changes

- `core/db/forum.py`：新增 `list_comment_ids(post_id)`，返回该帖全部评论 id（含软删占位行，按 id 升序）；不做状态过滤，因为删帖是物理删，任何残留行都会消失。
- `webapp/forum/app.py::delete_post`：删除前记录评论 id 列表；删除成功后按 `forum_comment:{id}` 逐条撤回，再撤回 `forum_poll_close:{post_id}`（投票帖才有，撤回不存在的 key 由服务端返回 `deleted=0`，无副作用），**最后**撤回 `forum_post:{post_id}`。
- 撤回顺序固定为「先子后父」：既有的删帖断言取 `retract_event.call_args`（最后一次调用）判 `forum_post:{id}`，先子后父让该断言在不改测试意图的前提下继续成立。
- 撤回失败不影响删除：best-effort 由 `core/timeline_client.retract_event` 自己保证（内部捕获异常、重试一次、只记日志），路由不重复捕获（遵循「不要画蛇添足包只 log 的 try/except」）。时间线服务挂掉时帖子仍删除成功，残留的孤儿事件需部署侧处理。
- 投票结束事件按 `forum_poll_close:{post_id}` **无条件**撤回，不先判帖子是否为投票：撤回不存在的 key 由服务端返回 `deleted=0`，省一次查询、少一个分支。
- 文档：`specs/web-gallery.md`（`DELETE /api/forum/posts/{id}` 行）、`specs/timeline-protocol.md`（`forum` 源 dedup key 与撤回口径）。
- **不做什么**：不清理历史遗留的孤儿事件（此前已删的帖子行已不存在，无法从帖子反查，只能另做一次性的 DB 扫描）；不改评论删除的既有语义（有存活回复 → 软删占位且只撤回自身、子回复事件保留；无存活回复 → 硬删）；不改编辑语义（撤回旧事件并按同 key 重发）。

## Capabilities

### New Capabilities

- `forum-timeline-events`：议事厅派生时间线事件（帖子 / 回复 / 投票关闭）的生命周期——发表即推送、编辑按同 key 重发、**删除帖子时连同其全部派生事件一起撤回**。

## Scope and Compatibility

- 社区版与私有版**完全一致**：无 edition 分支，行为由同一份 `webapp/forum/app.py` 决定。
- 旧数据：已存在的孤儿事件不会被追溯清理（见上「不做什么」），本次只保证「从现在起删帖不留残留」。已删帖子在时间线上的残留卡片对用户仍可见，需要清时按部署侧一次性处理。
- 客户端：撤回发生在服务端（`DELETE /api/timeline/events/by-key`），网页与 Flutter App 都只是重新拉取信息流，无需改动；`app/openapi/openapi.json` 不受影响（无 API 形状变更）。
- 新增一次 DB 查询（`SELECT id FROM forum_comments WHERE post_id = ?`）与至多 N+2 次时间线 DELETE 请求（N=评论数），都在删帖的同步路径内；时间线客户端超时 5 秒/次、失败仅记日志，帖与评论数量级为个位数，可接受。
- 版本 2.4.2 → **2.4.3**（修复 patch）。

## Acceptance Criteria

| 编号 | 可执行验证 | 通过条件 |
|---|---|---|
| AC01 回复事件随帖撤回 | `python test/scripts/check_forum_comment_threads_api.py` | 删除含 2 条评论的帖子后，`retract_event` 依次收到 `forum_comment:{c1}`、`forum_comment:{c2}`、`forum_poll_close:{pid}`、`forum_post:{pid}` |
| AC02 撤回顺序先子后父 | 同上 | 该次删除的**最后一次** `retract_event` 调用 key 为 `forum_post:{pid}` |
| AC03 投票结束事件随帖撤回 | 同上 | 关闭投票后再删除该帖，撤回调用包含 `forum_poll_close:{pid}` |
| AC04 无评论帖不撤评论 | 同上 | 删除无评论的帖，撤回 key 列表里不含任何 `forum_comment:` 前缀项 |
| AC05 真实时间线端到端 | 同上（该文件末尾用 TestClient 分发真实 emit/retract，走真实 `timeline_events` 表） | 创建帖 + 2 条回复 + 一个关闭的投票后 `GET /api/timeline` 四条事件均在；删除该帖后同一接口不再有这四条（帖、2 条回复、投票结束） |
| AC06 既有语义不变 | `python test/scripts/check_forum_comment_threads_api.py`、`python test/scripts/check_forum_edit_api.py` | 评论软删占位只撤回自身、编辑按同 key 重发、删帖后 `forum_post:{id}` 的既有断言全部通过 |
| AC07 全量回归 | `python -m pytest -q` | 全绿 |
| AC08 文档与归档 | `openspec validate forum-timeline-events --strict`；归档与实现同一 commit | `CHANGELOG [2.4.3]` 与 `BOTERO_VERSION` 一致 |
