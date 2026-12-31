# Acceptance

实现于 `master`（2.11.0），全量回归 1,268/1,268 通过、0 失败/错误/跳过，用例名与 2.10.0 精简版完全一致。专项演练均在隔离临时目录与合成数据上运行。

| 编号 | 结果 | 证据 |
|---|---|---|
| DO-01 | 通过 | `check_yearbook_online.py`：`check_legacy` 覆盖 `online: true/'true'/1/false` 等残留键，断言常量不存在、`YEARBOOK_DIRECT_ALLOWED` 为真；快捷部署成功且三账号 edition 均无 `X-Yearbook-Entry`。 |
| DO-02 | 通过 | 同脚本单账号段：仅配 `test_user` 时旧启用成功，`direct_test` 为真，其他账号页面/接口/媒体 404。 |
| DO-03 | 通过 | `check_quick`：合法配置一键部署成功；`yearbook` 段缺失、`test_user` 非法、群号不符、摘要未知、目录别名、IMAGE_ROOT/YEARBOOK_ROOT 重叠均拒装。 |
| DO-04 | 通过 | `check_online` 未配 `test_user` 时旧启用拒绝并提示改用快捷部署；配置后启用成功，复验/换版/停供/恢复演练全通过；`check_yearbook_production.py` 以 `test_user` 完成旧启用并经 `deploy_direct` 升级同版。 |
| DO-05 | 通过 | 正式站各账号 edition 均无 `X-Yearbook-Entry`；`check_online` 预览语境下该头为 `1`；`git diff` 确认 `webapp/static/`、`core/web/static/` 与 `timeline.js` 未改动。 |
| DO-06 | 通过 | config.example.yaml、部署手册、API 文档、web-apps 部署参考、specs/web-gallery.md、specs/yearbook-editor.md、kb/QUICK_REFERENCE.md、CHANGELOG 2.11.0 同步；提案与 `yearbook-publishing`、`yearbook-replay` 严格校验通过；全量回归见首行。 |
