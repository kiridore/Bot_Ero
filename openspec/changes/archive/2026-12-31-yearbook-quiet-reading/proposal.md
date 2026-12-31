## Why

所有者要求：「按照「Avoid unnecessary secondary labels and descriptions. Let the layout do the explaining.」思路优化整个年度总结」。当前年报有重复篇名、先问再答的统计标题、解释普通操作的句子和反复标示年份的页脚。月度页的最大数字却是整个统计期的数值，容易与最高月混淆。

## What Changes

- 从封面到尾声和收藏，删去重复的篇章小标题、编号前缀和显而易见的操作提示。把数据与单位、选择与结果、风险与操作放在一起。
- 总览先呈现统计值；月度对比把月份和对应峰值放在同一视觉层级，区分全期数据。压缩挑战设置和留言、总结图面板，保留可访问名称和必要说明。
- 仅改年报浏览器表现、配套测试与说明，版本 2.9.1。无新指令、数据文件、表、路径或依赖。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `yearbook-edition`：全书浏览器阅读的标题层次、图表和控件说明。

## Scope and Compatibility

社区版与私有版共用。使用已发布格式的现有字段，不重打 R1。原话、信、昵称、选择、截止日、统计算法、数据接口、下载文件内容和隐私权限均不改。社区站其他页面、导航和登录直链方式不变，不增设网站入口。Flutter、离线文件重排与部署不在范围内。

## Acceptance Criteria

| 编号 | 命令或操作 | 通过条件 |
|---|---|---|
| QR-01 | `node test/test_yearbook_cover.js` 和 `node test/test_yearbook_online.js` | 封面去掉二次邀请，目录五主题及二级入口可用，尾声原句不变。总览不重复换算秒数；月度峰值、全期、并列和不可计算状态明确，原筛选与回放可用。 |
| QR-02 | 运行 `node test/test_yearbook_online.js`、`node test/test_yearbook_museum.js`、`node test/test_yearbook_bot.js` | 文化、颁奖、小埃页不复述所属篇名；词频、馆藏切换、个人主题和小埃统计仍可读，原话和口径保留。 |
| QR-03 | 运行 `node test/test_yearbook_quiz.js` 和 `node test/test_yearbook_wall.js` | 挑战操作组仍有可访问名称，首次选择、交卷和成绩单后果仍可知；留言授权与本人保存风险不缺失。 |
| QR-04 | 用 R1 临时站在 1360、390、320 像素逐卷阅读；对照改前的前两个宽度 | 无整页横向溢出；检查目录、图表、挑战、留言和收藏。桌面与手机主要操作可达，原有 14 主题和阅读顺序不变。 |
| QR-05 | `python -m pytest -q`、`openspec validate 2026-12-31-yearbook-quiet-reading --strict` 和 Git 差异核对 | 全量通过，年报规范/日志同步；无社区页面、API、制作程序、原包或私有材料改动。 |
