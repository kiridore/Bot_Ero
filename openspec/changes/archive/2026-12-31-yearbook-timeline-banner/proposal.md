# 时间线首页常驻年度总结横幅

## Why

> 我想在图片里红圈的位置放一个常驻横幅，内容是「🎉小埃年度总结出炉啦~来看看吧~」，年度总结四个字是前往https://littlero.tech/yearbook/2026 的超链接

此前全体登录可读的年报只能通过网址找到。本次让读者从首页时间线进入，不改变谁可以阅读。

## What Changes

- 在首页「时间线」标题双线下、查看新事件按钮和首条动态之前，展示一条通栏提示。只给「年度总结」四字加链接，移除旧报头入口，不增加导航项。
- 年报已向所有登录账号开放且版次核验通过时常驻，不自动消失、不可关闭，随页面滚动。仅单账号测试、未部署、停供或核验失败时整条隐藏，不留空位。
- 沿用已有版次响应头发出展示许可，替代快捷部署后「只可直达、不显示入口」的限制。保留原直链、登录与个人数据隔离。
- 不增删指令、数据文件、数据库表、配置项、页面路径或 API 路径。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `webapp-presentation`：横幅位置、准确文案、链接范围和窄屏排版。
- `yearbook-publishing`：已授权全体登录阅读的正式版提供首页展示许可，单账号测试仍不提供。
- `yearbook-replay`：允许登录用户从时间线进入，保留停供、身份变化和个人内容边界。

## Scope and Compatibility

社区版与私有版两者一致。已快捷启用的站点更新并重启 Web 后即可显示，无需重新安装 R1、迁移或修改配置。未启用的站点不会因升级开放年报。只做浏览器版，不改 Flutter、年报内容、时间线事件、排序、分页、轮询、已读或常驻导航，不操作线上站点。新增可见入口，版本按 minor 从 2.11.0 升至 2.12.0。

## Impact

涉及 `webapp/static/timeline.{html,css,js}`、`webapp/yearbook/chapters.py`、现有测试和配套文档。仅改变既有展示许可头的发送条件，JSON 与 OpenAPI 结构不变，不引入依赖。

## Acceptance Criteria

| 编号 | 独立验证 | 通过条件 |
|---|---|---|
| B1 | `node test/test_yearbook_online.js` | 唯一横幅位于标题之后、新事件按钮和列表之前，全文逐字为「🎉小埃年度总结出炉啦~来看看吧~」；只有「年度总结」为链接，正式站解析地址为 `https://littlero.tech/yearbook/2026`；报头与导航无重复入口。 |
| B2 | `python test/scripts/check_yearbook_online.py` | 合成快捷版对普通账号、无发言账号均发 `X-Yearbook-Entry: 1`；未启用、停供及仅单账号测试没有正式展示许可；专用回环预览可验收。匿名页面 302、接口 401，个人项不串号。 |
| B3 | `node test/test_yearbook_online.js && node test/test_timeline_render.js` | 有效许可可点击进入；无许可、停供、请求失败、换号后的过期响应不显示横幅或触发错误跳转。列表清空、追加新旧事件不移除或复制横幅，原未读与新事件处理通过。 |
| B4 | `py -3.13 test/browser/paper.py core --screenshots "$TEMP/BotEro-yearbook-banner"` | 离线实页核对 1440×900、390×844、320×640 截图：横幅完整不遮挡，无横向溢出，四字有下划线、可键盘聚焦，旁文不可点；未获许可无占位。390×844 默认字号、12 组导航、普通昵称、横幅可见时三轮首条动态 y ≤ 720px。 |
| B5 | `python -m pytest -q`、`openspec validate 2026-12-31-yearbook-timeline-banner --strict`、`git diff --check` | 回归与变更严格校验通过，差异无空白错误；版本、变更日志、首页说明和部署验收口径一致。 |

## 实施裁定

- B4 的 720px 上限也覆盖轮询后「查看新事件」按钮与横幅同时出现的情形。只调整小屏横幅及相邻间距，保留原按钮尺寸和操作。
- 快捷部署脚本原先明确提示「首页无入口」，同步修正提示及其断言，安装流程、授权和配置不变。
