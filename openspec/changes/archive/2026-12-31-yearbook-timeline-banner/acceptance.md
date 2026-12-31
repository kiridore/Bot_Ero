# 首页时间线年度总结横幅验收（2.12.0）

2026-12-31，基线 `981368a`。仅使用临时配置、数据库和合成内容。下表命令与 [提案](proposal.md) 对应，均在仓库根目录执行。

| 编号 | 结果 | 复核证据 |
|---|---|---|
| B1 | 通过 | `node test/test_yearbook_online.js`：标题双线下、新事件按钮和列表前只有一条「🎉小埃年度总结出炉啦~来看看吧~」，仅「年度总结」链接至正式站 `https://littlero.tech/yearbook/2026`。报头和常驻导航无重复入口。 |
| B2 | 通过 | `python test/scripts/check_yearbook_online.py`：合成快捷版的两位同名作者及无发言读者均收到 `X-Yearbook-Entry: 1`，同版复验不重写启用记录。未部署、仅单账号、停供、配置无效和来源错误无展示许可。匿名页面 302、API 和媒体 401；个人内容隔离、专用回环预览通过。 |
| B3 | 通过 | `node test/test_yearbook_online.js && node test/test_timeline_render.js`：缺许可、无效版次、404/503、换号和迟到响应均不误跳转，重新登录、轮询、去重、未读处理正常。另在 Chromium 三种宽度下验证触底追加旧事件、轮询、点击插入新事件，10 → 11 → 12 张卡片，横幅始终是同一节点。 |
| B4 | 通过 | `py -3.13 test/browser/paper.py core --screenshots "$TEMP/BotEro-yearbook-banner"`：报纸、夜间、上班摸鱼三主题，1440×900、390×844、320×640，实页均无横向溢出、遮挡或截字。旁文不跳转，四字有下划线，Tab 焦点可辨，Enter 可进入，无许可时不占位。390×844 默认字号、12 组导航、普通昵称下，三轮首条动态顶部 **684.8 / 684.8 / 684.8 px**；显示新事件按钮时 **718.75 px**，均 ≤ 720 px。 |
| B5 | 通过 | 最终 `python -m pytest -q --disable-warnings --junitxml <仓外报告>`：1,268 通过，0 失败、错误、跳过，160.11 秒。两轮 JUnit 用例名均与干净基线 `--collect-only` 逐名一致。复核 536 个源码、测试及依赖清单文件摘要一致。变更及 `webapp-presentation`、`yearbook-publishing`、`yearbook-replay` 的 `openspec validate <名称> --strict` 均通过，`git diff --check` 通过。版本、日志、部署命令文案及手册已同步。 |

## 补充验证与裁定

- 本机 `test/scripts/yearbook_online_fixture.py` 合成站点：1440×900 鼠标、390×844 模拟触控分别用合成作者和无发言账号登录，从空时间线点击横幅，复核版次后均到达年报封面「开始阅读」。返回首页后停供，点击复核 404，横幅和间距消失，未跳转或退出登录。恢复供读后刷新可见。无外部访问、页面脚本错误；测试服务已关闭。
- 初版在 390px 新事件按钮出现时首条 y=744.75px。新增轮询回归复现后，只收紧手机横幅及相邻按钮间距，不压缩按钮、导航或动态。以修正后重跑结果为准。
- 系统 Python 3.14 首次收集缺少已声明依赖 jieba；比对本机虚拟环境与缓存中 jieba 0.42.1 的 54 个文件一致后，仅通过测试进程的 `PYTHONPATH` 加载该库。未修改系统环境或跳过测试。浏览器使用 Python 3.13 + Chromium。
- 本地临时截图和报告：`$TEMP/BotEro-yearbook-banner/` 下的 `banner-{1440,390,320}-{paper,dark,mono}.png`、`banner-poll-*.png`、`e2e-*-{home,cover}.png`、`final.xml`，不入库。前后导出的 132 条路径 OpenAPI 快照逐字节相同；未改 Flutter 或年报内容。
- 主规范同步后，全库常规校验 40/40、本次三份规范及变更严格校验 4/4。额外的全库严格检查与导出的 `981368a` 基线同为 34/40：`app-update`、`checkin-gallery`、`forum-timeline-events`、`timeline-feed`、`trpg-record-web`、`trpg-session-recording` 的首条要求均已有超过 500 字符的警告。位置、文案一致，六份文件及校验配置无改动。
- 不涉及生产站点、实包和真实手机签认。已快捷启用 R1 的站点更新并重启 Web 后显示横幅，无需重装；代码更新不会自行开放年报。
