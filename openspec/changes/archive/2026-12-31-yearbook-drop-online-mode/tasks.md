# Tasks

## 1. 配置与站点行为

- [x] 1.1 `core/config.py`：删除 `online` 解析与 `YEARBOOK_ONLINE`；`test_user` 无条件读取；`YEARBOOK_DIRECT_ALLOWED` 去 online 子句。（DO-02、DO-03）
- [x] 1.2 `webapp/yearbook/access.py`、`chapters.py`、`wall.py` 按设计表改条件。（DO-01、DO-05）
- [x] 1.3 `scripts/deploy_yearbook.py`、`scripts/manage_yearbook.py` 前提与提示更新。（DO-03、DO-04）

## 2. 测试

- [x] 2.1 更新 `test/scripts/check_yearbook_online.py`（模式/入口断言、配置夹具）、`test/test_yearbook_online_fixture.py`、`check_yearbook_wall.py`、`check_yearbook_production.py`、桌面提示测试；新增「残留 online 键被忽略」用例。（DO-01、DO-02、DO-05）
- [x] 2.2 全量 pytest 绿，用例名与上一版对照仅计划内差异。（DO-06）

## 3. 文档与收尾

- [x] 3.1 同步 config.example.yaml、docs/yearbook-deployment.md、docs/webapp-api.md、docs/web-apps-deployment.md、specs/web-gallery.md、specs/yearbook-editor.md、kb/QUICK_REFERENCE.md、CHANGELOG 2.11.0。（DO-06）
- [x] 3.2 OpenSpec 严格校验通过，归档与本实现同一 commit。（DO-06）
