# Proposal · 活动 9「星芒雪夜」圣诞详情页

## Why

> 我觉得之前做的activity 9的特殊外观不是很好看，帮我重置一版新的圣诞风格的活动详情页

> 把活动信息-详情那一行删掉

旧版的灯串、平铺渐变和整张企划海报挤占了首屏。以 2.6.0 离线样本测量，390px 宽的「活动信息」从 y≈834px 才开始，1440px 宽时从 y≈1699px 才开始。

## What Changes

- 仅重排 `/activities/9`：用雪夜村庄、暖窗、红邮筒、礼物和圣诞树构成贺卡，活动标题仍是真实可选中文字。取消独立彩灯串、整页渐变条纹和全宽长海报。
- 原企划作为封面下沿带雪花邮戳的信封条，整条可点，继续在新标签打开原始 JPG；状态和原有管理入口放在「活动信息」旁。
- 仅在 9 号详情页去掉「活动信息 → 详情」整行，不渲染内容、图片或占位；服务端数据、编辑与其他活动的详情不变。
- 信息、名单、投稿及归档作品延续暖纸与松绿分节；适配夜间、上班摸鱼、减少动效和窄屏。新增手机和宽屏两幅本地 WebP 插画，不增删页面路径、指令、业务数据文件、表或字段。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `webapp-presentation`：补充活动 9 的节日贺卡、原企划入口及详情页隔离要求。

## Scope and Compatibility

- 社区版与私有版：两者一致。仍按现有路径编号启用，不依据本机日期、标题或活动状态判断。旧部署无配置、数据迁移或运行依赖变更。
- 不改活动内容、登录、报名、下家、投稿、权限、参与人员、隐私、作品可见性或分享长图；不改其他活动、列表、管理页、共享导航及全站主题。无 API 或业务语义变化，Flutter 和 OpenAPI 快照不适用。
- 不引入运营皮肤配置、音效、循环飘雪、全屏特效；预览工具条、虚构数据和预览弹窗不进入正式站。

## Impact

范围为 `webapp/static/activities_detail.html`、`activities_detail.js` 的展示标记、局部样式与 `img/xmas/` 静态图、相关测试和文档。按既有节日皮肤的排版与可读性修正发布补丁版 **2.6.1**；实现时同步 `BOTERO_VERSION` 和更新日志，替换未发布的旧外观说明。

## Acceptance Criteria

下列命令从仓库根目录运行。浏览器用例用正式静态文件和拦截的离线响应；`christmas` 为本次拟在 `test/browser/paper.py` 补充的独立套件，不以原型结果代替验收。

| 编号 | 验证命令 | 通过条件 |
|---|---|---|
| AC1 隔离 | `py -3.13 test/browser/paper.py christmas` | 对照 9 和 10 号详情；只有 9 号出现贺卡并请求节日图片，9 号不含详情行或其内容，普通活动保留标题及非空详情行，9 号重新渲染后封面与原图入口各一份。 |
| AC2 首屏与原图 | `py -3.13 test/browser/paper.py christmas --screenshots "$TEMP/BotEro-activity9-acceptance"` | 默认字号、普通昵称、标题「2026 板油星芒节之夜」：390×844、1440×900 下「活动信息」起点分别 ≤550、≤650px，首屏可见标题、状态和截止时间；企划链接可聚焦，指向原 JPG 且保留新标签与 noopener。对照截图确认无独立灯串、通栏大海报或横条纹。 |
| AC3 适配 | `py -3.13 test/browser/paper.py christmas` | 报纸、夜间、摸鱼在 320/390/560/561/760/761/768/1440px 下无整页横溢；长标题完整且避开树顶，封面图失败仍可读标题和正文，减少动效下无装饰动画。 |
| AC4 流程 | `node test/test_activities_detail_render.js && py -3.13 test/browser/paper.py christmas` | 报名中、进行中、已结束、已取消的状态与管理、加入、投稿、作品和分享入口符合原条件；下家和接龙信息保留，提交载荷、导出文件名及 720px 浅底作品图不变，贺卡不进入导出。 |
| AC5 交付 | `python -m pytest -q && py -3.13 test/browser/paper.py layout && openspec validate 2026-12-16-activity9-christmas-card --strict` | 全量测试、全站布局与变更严格校验均通过；核对版本常量与更新日志同为 2.6.1，无旧皮肤待发布说明。 |
