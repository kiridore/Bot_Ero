# forum-timeline-events Specification

## Purpose

议事厅（`webapp/forum`、`plugins/forum_notify`）向时间线推送的派生事件全集及其生命周期：帖子事件 `forum_post:<post_id>`、每条评论/回复事件 `forum_comment:<comment_id>`、投票结束事件 `forum_poll_close:<post_id>`。本能力约束「事件在什么情况下产生、编辑、撤回」，不约束时间线读侧的载荷与隐私（见 `timeline-feed`）。

## ADDED Requirements

### Requirement: 删除帖子连带撤回该帖全部派生事件

`DELETE /api/forum/posts/{post_id}` 在删除成功后 SHALL 撤回该帖在时间线上的**全部**派生事件，而不只是帖子本身：该帖内的每条评论/回复按 `forum_comment:<comment_id>` 逐条撤回，投票结束事件按 `forum_poll_close:<post_id>` 无条件撤回（不预判该帖是否为投票——撤回不存在的 key 无副作用），最后按 `forum_post:<post_id>` 撤回帖子事件。评论 id 集合 MUST 在物理删除之前取得——删帖是 `DELETE FROM forum_posts`，评论行经 FK CASCADE 一并消失，之后无法再按帖反查。

撤回顺序 SHALL 为先子后父（评论 → 投票结束 → 帖子），使「该次删除的最后一次撤回是 `forum_post:<post_id>`」可用于既有断言。

撤回 MUST 为 best-effort：时间线服务不可达或撤回失败时，帖子删除本身照常成功并返回 `{"ok": true}`，失败只记日志（`core/timeline_client.retract_event` 现状）；撤回不存在的 key 必须无副作用（服务端返回 `deleted: 0`，不报错），因此非投票帖无需预判是否存在投票结束事件。

本要求不改变评论自身的删除语义：有存活回复时软删占位（`status='deleted'`）且只撤回该评论自己的事件、子回复事件保留；无存活回复时物理删除并撤回自身事件。也不改变编辑语义：编辑帖子/评论撤回旧事件并按同 key 重发最新内容。

#### Scenario: 有回复的帖子被删除

- **WHEN** 作者删除一帖，该帖有 1 条顶层评论与 2 条嵌套回复（三者各有一次成功的 `emit_event`）
- **THEN** 时间线依次收到 `forum_comment:<c1>`、`forum_comment:<r1>`、`forum_comment:<r2>`、`forum_post:<post_id>` 四次撤回；信息流中不再有该帖与这 3 条回复的卡片

#### Scenario: 已关闭投票帖被删除

- **WHEN** 作者删除一帖，该帖的投票此前已被关闭（已按 `forum_poll_close:<post_id>` 发过事件）
- **THEN** 撤回调用中包含 `forum_poll_close:<post_id>` 与 `forum_post:<post_id>`

#### Scenario: 无评论的非投票帖被删除

- **WHEN** 作者删除一帖，该帖没有任何评论、也不是投票
- **THEN** 撤回调用中包含 `forum_poll_close:<post_id>`（服务端返回 `deleted: 0`，无副作用）与 `forum_post:<post_id>`，不含任何 `forum_comment:` 项；删除返回 200 且该帖从信息流消失

#### Scenario: 时间线服务失败不影响删除

- **WHEN** 撤回调用抛出异常（时间线服务不可达）
- **THEN** `DELETE /api/forum/posts/{post_id}` 仍返回 200，帖子与评论已从数据库消失

#### Scenario: 评论软删占位语义不变

- **WHEN** 作者删除一条带存活回复的评论
- **THEN** 该评论变为占位（`status='deleted'`、正文清空），其自身事件按 `forum_comment:<comment_id>` 撤回，子回复的事件保留在信息流中
