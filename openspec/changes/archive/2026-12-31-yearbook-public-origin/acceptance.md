# 验收：年报写入的公开来源（2.9.3）

基线 `b2e0a46`。均在本机临时配置、数据库、合成正式包和合成账号下验证。未访问 VPS、未在正式站留言、未改 Caddy 或站点页面。下列 Python 命令用 Python 3.14，浏览器驱动用 Python 3.13。

| AC | 验证 | 结果 |
| --- | --- | --- |
| PO-01 | `python test/scripts/check_yearbook_wall.py` | 通过。修复前有效 PUT 返回 403。修复后浏览器来源为 HTTPS，后端看到不同的 HTTP 主机及端口：不勾选离线授权也能发表，修改、替换配图、删除均成功，GET 重新核对正文及图像、旧图失效和删除结果。重复提交冲突、封存后拒写仍生效。 |
| PO-02 | `python test/scripts/check_yearbook_challenges.py` | 通过。修复前正常开局返回 403。修复后开局、回答、换浏览器读进度、放弃成功。错误来源答题 403 且仍在同一题；他人代答及过期请求失败，进度不被覆盖。 |
| PO-03 | `python test/scripts/check_yearbook_online.py` | 通过。快捷直链同源 Cookie 发表后能重读，无 Origin 的有效 Bearer 能删除。错协议、仿冒主机、错端口、内网上游、null 或重复 Origin、异常 Referer、跨站标记、伪造转发头、无 Origin 的 Cookie 均 403，拒绝前后留言与进度相同。空白 Bearer 加 Cookie 曾被当作有效令牌，已由 200 修正为 403。未登录 401。 |
| PO-04 | `python test/scripts/check_yearbook_online.py` | 通过。隔离 YAML 和重新初始化的中间件覆盖缺省、空串、主机大小写、末尾斜杠、443 与非默认端口、IP、错误类型和畸形地址。错配记录一次不含原值的配置错误，拒绝正式年报写入，不影响读留言与社区导航。专用预览只接受本机同源，不接受公开站点或转发头。快捷版仍不展示入口。 |
| PO-05 | `python -m pytest -q --disable-warnings`；`openspec validate 2026-12-31-yearbook-public-origin --strict`；`openspec validate yearbook-publishing --strict`；`git diff --exit-code b2e0a46 -- webapp/static core/web/static scripts/Caddyfile` | 通过。1,332 项通过（含年报 263），0 失败、0 错误、0 跳过；用例名与基线一致，537 个输入摘要运行前后不变。两项严格校验通过；页面与代理模板零差异。已核对版本、更新日志、配置模板、手册里的 YAML 和升级、回滚步骤。 |

## 浏览器复查

本机 Chromium 1360 × 850 和 390 × 850（触摸）各用一个临时账号。浏览器通过 HTTPS 登录，测试入口将协议与 Host 改写为不同的 HTTP 上游地址，不提供转发头。每次写入都核对真实 Origin、Referer 与改写后的 Host。

- 从封面进入留言墙，不勾选离线授权发表，重新打开核对；修改后重读，删除后再打开确认无留言。
- 从目录进入综合挑战，开局、答第一题、重新打开后确认已答一题，继续进入第二题，再放弃并重读确认无剩余进度。
- 两个宽度共 12 次写入均返回 200。测试服务和临时目录均已清理。不是线上验证或真机验收。

## 校验边界

- 6 个变更 Python 文件的 Pyright 为 0 错误、0 警告。全量 pytest 用时约 7 分 48 秒，记录 76,504 条警告。按项目约定未运行真实计费的 LLM 脚本。
- pytest 退出码为 0。外层脚本额外要求临时目录没有任何链接，导致收尾检查报错。单跑 `test/test_yearbook_bot.py::test_menu_sender_count_is_not_success_or_verified_usage` 确认 pytest 创建的 `…current` 指向同轮临时目录内部。已独立复核 XML、用例列表、输入摘要及两次临时目录清理。
- 部署后以发起操作、刷新重读为准。此修复不更改反代生成的绝对跳转地址、原 403 提示或正式站内容。历史上被拒绝的留言没有写入，不能自动恢复。
