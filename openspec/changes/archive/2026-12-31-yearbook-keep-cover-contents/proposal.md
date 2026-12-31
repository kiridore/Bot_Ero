# 年报 2.9.2：只保留封面和目录的精简

## Why

所有者原始指令：「revert这个新的改动，只保留封面和目录的修改」。上次提交 `ba3bd0e` 不仅修改了封面和目录，也改了后续各篇的文字与布局。

## What Changes

- 保留 2.9.1 的封面邀请语、目录加减号、点击区域和可访问名称。
- 除封面和目录外，恢复 `39614d2`（2.9.0）的正文、统计展示、挑战、尾声、留言与收藏界面，包括「写在最后」眉题。
- 收窄年报阅读规范，恢复对应测试。不新增或删除指令、数据文件、数据库表、页面路径。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `yearbook-edition`：精简要求只适用于封面和目录，不要求正文采用 2.9.1 的展示方式。

## Scope and Compatibility

社区版与私有版两者一致。仅修复浏览器呈现，patch 版本 2.9.1 → 2.9.2。既有部署沿用 R1 和旧数据，不重制、不迁移。不变更登录、直链、API、核算、下载内容、社区其他页面或 App。

## Impact

涉及年报静态资源、前端回归、阅读规范、版本号及更新日志。历史提交、已归档验收和版本记录保留。

## Acceptance Criteria

| 编号 | 验证方式 | 通过条件 |
| --- | --- | --- |
| KC-01 | `node test/test_yearbook_cover.js`；`git diff ba3bd0e -- webapp/static/yb-cover.js webapp/static/yb-cover.css` | 测试通过；相对 2.9.1 只恢复尾声眉题与样式，封面、目录无差异。 |
| KC-02 | `git diff --exit-code 39614d2 -- webapp/static ':(exclude)webapp/static/yb-cover.*'`；`git diff 39614d2 -- webapp/static/yb-cover.js webapp/static/yb-cover.css` | 其余静态文件无差异；共用文件的差异只涉及封面邀请语及目录展开控件，尾声与 2.9.0 一致。 |
| KC-03 | 在隔离站点登录打开 `/yearbook/2026`，以 1360、390、320 像素宽度从封面打开目录、展开章节、查看总览、月份与尾声 | 封面无第二段邀请语，目录可展开并进入正文；正文显示原有标题与统计，尾声显示「写在最后」，无整页横向溢出。 |
| KC-04 | `python -m pytest -q --disable-warnings`、`openspec validate 2026-12-31-yearbook-keep-cover-contents --strict`（归档前）、`openspec validate yearbook-edition --strict` | 全量回归及对应严格校验通过；版本与日志一致。 |
