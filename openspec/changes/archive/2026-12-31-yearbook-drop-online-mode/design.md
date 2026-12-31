# Design

## 常量映射

- `YEARBOOK_ONLINE` 删除；`_online` 不再读取。
- `YEARBOOK_TEST_USER`：原逻辑仅在 `online: false` 时读取；改为无条件读取并按原有正则校验（纯数字），非法值仍为 None。
- `YEARBOOK_DIRECT_ALLOWED`：去掉 online 子句；其余三项（yearbook 段为映射、test_user 合法、paths.yearbook 为合法字符串或缺省）保持。

## 行为映射

| 位置 | 原条件 | 新条件 |
|---|---|---|
| `access._needs_direct` | 非预览 且 非 ONLINE 且 非 test_user | 非预览 且 非 test_user |
| `chapters` 的 `X-Yearbook-Entry` | 非 gate.direct 且（ONLINE 或 预览） | 非 gate.direct 且 预览 |
| `wall` 清理 lifespan | ONLINE 或 direct_access() | direct_access() |
| `deploy_yearbook` 前提 | DIRECT_ALLOWED 且 非 ONLINE | DIRECT_ALLOWED |
| `manage_yearbook activate` 前提 | ONLINE 或 test_user | test_user |

## 兼容性

- 残留的 `online` 键被解析器自然忽略（只取已知键），不引入显式报错或迁移；含 `online: true` 的旧配置由此收紧为直链模式，属预期。
- `timeline.js` 的入口分支不可达但保留：正式站服务端永不发许可头；避免再次触碰社区首页。
- 响应头不在 `webapp-api-contract` 内，openapi 快照与 App 生成物无需刷新。

## 测试策略

- 更新 `test/scripts/check_yearbook_online.py` 的模式/入口断言与配置夹具；新增「残留 online 键被忽略」用例。
- 更新 `test/test_yearbook_online_fixture.py` 中对常量的断言；设计阶段评估的 `test/test_config_loader.py` 实际不含年报断言，无需改动。
- 全量回归对照上一版用例名，仅计划内差异。
