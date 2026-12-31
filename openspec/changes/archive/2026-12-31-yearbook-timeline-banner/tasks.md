# 时间线年度总结横幅任务

## 1. 年报展示许可

- [x] 1.1 [B2] 调整 `webapp/yearbook/chapters.py` 中已核验版次的展示许可条件，更新 `test/scripts/check_yearbook_online.py`，用合成包运行该脚本，验证快捷部署、未部署、单账号、停供、回环预览及匿名边界。
- [x] 1.2 [B2、B5] 修订 `docs/webapp-api.md`、`docs/yearbook-deployment.md`、`kb/OPERATIONS.md` 和 `specs/web-gallery.md`，核对正式版展示条件、无需重装及停供行为与测试一致；确认现有响应头不改变 OpenAPI 模型和 Flutter 契约。

## 2. 首页显示与交互

- [x] 2.1 [B1、B3] 将报头入口改为时间线栏内的单条横幅，外层随许可显隐，仅四字为链接并沿用点击复核。补齐文案、目标地址、列表更新、切号与失败断言，运行 `node test/test_yearbook_online.js && node test/test_timeline_render.js`。
- [x] 2.2 [B1、B4] 在 `webapp/static/timeline.css` 去掉旧按钮和箭头样式，沿用主题配色、下划线和焦点提示。扩充 `test/browser/paper.py` 离线版次响应及布局断言，执行 B4，检查三主题、桌面与手机截图并记录三轮首条位置。
- [x] 2.3 [B1、B5] 更新 `docs/yearbook-2026.md` 的入口指引及验收条件，不代签上线确认；在 `CHANGELOG.md` 与 `core/config.py` 同步 2.12.0，核对版本和实际链接文案。

## 3. 整体验收

- [x] 3.1 [B1–B5] 执行提案全部验收命令和全量 pytest，严格校验本变更及三项相关规范，在 `acceptance.md` 逐项记录结果、截图位置与裁定；确认无真实数据或无关差异。

## Workflow follow-up

- 全部通过后按仓库流程归档，严格复验合并后的规范。归档与实现保持同一逻辑变更，不自动推送或部署。
