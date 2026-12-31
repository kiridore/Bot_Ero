# 年报 2.9.3：反向代理后的写请求按公开站点校验

## Why

所有者原话：「留言墙
待刷新
暂时不能修改留言，请重新查看是否已封存。
你刚写的内容（可先复制再刷新） 显示这个，然后刷新之后也没有正常出现」
随后选择方案 B：「B. 我现在用的caddy进行反代」。

留言墙仍在征集，Web 日志两次记录 PUT 403。公网 HTTPS 请求的跳转响应却指向内网 HTTP 地址。在合成站点上，只改回域名或只改回协议都仍然拒绝。现有同源检查把反代后的地址当成浏览器地址，留言和挑战共用这项检查。目标是由部署者指定唯一的公开来源，不改 Caddy，不取消安全校验。

## What Changes

- 增加可选的 `yearbook.public_origin`。示例：`https://littlero.tech`。正式 Web 进程配置后，年报写入以它作为唯一的浏览器来源，不额外接受内网来源，也不从转发头推断。
- 没配置时保持现有行为；显式错配不得回退放行。专用本机预览仍只认实际回环来源。
- 修复留言发表、修改、删除，以及开始挑战、答题和放弃本局。保留登录、本人权限、题目进度、版次、封存和防跨站检查。没有新增或删除指令、页面路径、接口、业务数据文件或数据库表。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `yearbook-publishing`：补充「浏览器同源与失效」在公开站点与反代上游地址不一致时的写入规则。

## Scope and Compatibility

社区版与私有版两者一致。修复已有功能，patch 版本 2.9.2 → 2.9.3。既有部署缺省不变；受影响的部署更新代码后在原有配置中指定公开来源并重启 Web。无需重制、上传或重新启用 R1，无需迁移数据。被拒绝的留言未落库，不能自动恢复或代发。

不改站点页面、提示文字、访问入口、登录方式、Caddy、全站代理信任或跳转地址；不把周报通知链接当授权依据。年报仅做浏览器版，无 Flutter 改动。无推送、VPS 操作或真实留言写入。

## Impact

涉及 `core/config.py`、`webapp/yearbook/writes.py`、隔离接口测试、配置模板、部署与权限说明、知识库、更新日志。只改变正式站年报写请求判断站点地址的依据；不改请求体、响应模型和 OpenAPI 路由。

## Acceptance Criteria

| 编号 | 独立验证命令 | 通过条件 |
| --- | --- | --- |
| PO-01 | `python test/scripts/check_yearbook_wall.py` | 临时配置指定公开 HTTPS 域名，后端看到不同的 HTTP 主机和端口，无需转发头。原版本拒绝的同站 PUT、修改、DELETE 均 200；每次重新 GET 核对正文、配图和删除结果，未勾选离线授权也可发表。封存后仍 403。 |
| PO-02 | `python test/scripts/check_yearbook_challenges.py` | 同一反代条件下开始挑战、提交答案、读取本人进度、放弃本局成功；另一账号不可代答，过期请求不改变进度。 |
| PO-03 | `python test/scripts/check_yearbook_online.py` | 已授权直链、公开来源正确时写入成功。错协议、域名仿冒、错端口、内网来源、重复或 null Origin、错误 Referer、跨站标记、仅 Cookie 且缺 Origin 都被拒；修改转发头不能放行，失败前后留言和进度不变。未登录 401。 |
| PO-04 | `python test/scripts/check_yearbook_online.py` | 从隔离 YAML 加载验证缺省、空串、合法来源、非法类型及非法 URL；未配置保持原同源规则，合法非默认端口精确匹配，错配仅禁止正式年报写入并给出配置诊断。无 Origin 的既有 Bearer 调用按原约束校验。本机预览只接受回环，其他社区页面及直链入口权限不变。 |
| PO-05 | `python -m pytest -q --disable-warnings`；`openspec validate 2026-12-31-yearbook-public-origin --strict`；`openspec validate yearbook-publishing --strict`；`git diff --exit-code b2e0a46 -- webapp/static core/web/static scripts/Caddyfile` | 全量无失败，严格校验通过，页面和代理模板零差异；版本、更新记录和操作说明与配置一致。 |
