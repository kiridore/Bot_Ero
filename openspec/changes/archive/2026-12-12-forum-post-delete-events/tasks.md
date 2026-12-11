# 实施与验收任务

- [x] 1.1 数据层：`core/db/forum.py` 新增 `list_comment_ids(post_id)`（该帖全部评论 id，升序，不过滤状态）。对应 AC01、AC03。
- [x] 1.2 Web 层：`webapp/forum/app.py::delete_post` 删除前取评论 id，删除成功后先撤回各 `forum_comment:{id}`、再撤回 `forum_poll_close:{post_id}`、最后撤回 `forum_post:{post_id}`。对应 AC01–AC04。
- [x] 1.3 测试：`test/scripts/check_forum_comment_threads_api.py` 增加删帖连带撤回断言（打桩 key 序列 + 真实 timeline 端到端）。对应 AC01–AC06。
- [x] 1.4 文档：`specs/web-gallery.md` 删帖行、`specs/timeline-protocol.md` forum 源口径同步改写。对应 AC08。
- [x] 1.5 交付：`CHANGELOG [2.4.3]`、`BOTERO_VERSION` 2.4.3、`openspec validate forum-timeline-events --strict`、归档与实现同一 commit。对应 AC07、AC08。
