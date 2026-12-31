# Proposal: 移除年报全站开放开关（yearbook.online）

## Why

所有者确认快捷直链是唯一使用的部署方式，并已明确拒绝任何网页入口（2026-12-31 决议：只提供 URL 访问方式）。`yearbook.online` 作为「正式全站开放 + 首页入口」的开关已无可达前端：快捷部署包永不触发入口，一键部署脚本还会在 `online: true` 时拒绝安装。该键在运维中只剩混淆作用——2026-12-31 留言 403 故障的排查即被它干扰。

## What Changes

- 删除 `core/config.py` 中 `yearbook.online` 的读取与 `YEARBOOK_ONLINE` 常量；配置文件残留该键时静默忽略，`online: false` 旧配置行为不变。
- 正式站准入简化为「社区登录 + 快捷部署控制记录」，遗留 `yearbook.test_user` 单账号测试语义保持不变（豁免直链检查、解锁旧手工启用）。
- `deploy_yearbook.py` 安装前提只剩「yearbook 配置有效」，不再检查 online。
- 旧 `manage_yearbook activate` 仅在配置合法 `test_user` 时可用，提示语更新；`status` 不再显示 online 模式。
- `X-Yearbook-Entry` 仅回环预览发出；首页 `timeline.js` 探测代码保留不动。
- 留言附件清理条件改为仅直链模式。
- 文档同步：config.example.yaml、docs/yearbook-deployment.md、docs/webapp-api.md、specs/web-gallery.md、CHANGELOG 2.11.0。

## Capabilities

- `yearbook-publishing`（MODIFIED：正式交付与回环验收分离）
- `yearbook-replay`（MODIFIED：默认关闭与社区登录）

## Scope and Compatibility

- 不改 `timeline.js`、页面 DOM、按钮或导航；响应头不在 OpenAPI 契约内，快照无需刷新，App 无关。
- 已知部署（VPS）使用 `online: false`，删除后行为不变；含 `online: true` 的假想旧配置将切换为直链模式，属预期收紧，不做迁移。
- 版本 2.11.0。

## Acceptance Criteria

| 编号 | 验收 |
|---|---|
| DO-01 | 含 `yearbook.online: true` 的临时配置：读者仍按快捷控制记录准入，edition 响应无 `X-Yearbook-Entry`，一键部署安装成功 |
| DO-02 | 仅配 `test_user`（无 online 键）：该账号可读非直链授权的生效包，其他账号 404 |
| DO-03 | 合法配置下一键部署成功；`yearbook` 段缺失或 `test_user` 非法仍拒装 |
| DO-04 | 旧 `activate` 无 `test_user` 拒绝并提示改用快捷部署；配 `test_user` 后可启用；`stop`/`status`/`check` 行为不变 |
| DO-05 | 正式站任何 edition 响应无 `X-Yearbook-Entry`；回环预览保留该头；`timeline.js` 未改动 |
| DO-06 | 配置示例、部署手册、API 文档、specs/web-gallery.md、CHANGELOG 2.11.0 同步；全量 pytest 绿（仅计划内用例变化） |
