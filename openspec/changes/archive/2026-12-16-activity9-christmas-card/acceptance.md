# 验收 · 活动 9「星芒雪夜」 · 2.6.1

2026-12-16，在 `master` 的 2.6.0 基线（8a99a91）上实施。使用正式 HTML、JS、CSS、原版企划及两幅本地插画。Chromium 离线拦截 API，样本数据不写入真实活动；非原型页面。

## 范围裁定

所有者确认方案时追加「把活动信息-详情那一行删掉」。仅 9 号详情不生成该行，而非置空或隐藏。普通活动继续显示详情；不删除后端数据，不变更列表、编辑页、API 或 Flutter。原企划入口保留原站新标签行为，不引入原型工具条或模拟弹窗。

## 验收结果

| 条目 | 执行 | 实测结果 |
|---|---|---|
| AC1 隔离 | `py -3.13 test/browser/paper.py christmas` | **通过**。同一份非空描述，9 号匹配活动仅有类型、发起时间、报名结束、截止时间、当前状态、参加人员六行，无详情文字和占位；10 号保留标题和描述，未请求节日图片。9 号加入后仅一份贺卡和信封。 |
| AC2 首屏与原图 | `py -3.13 test/browser/paper.py christmas --screenshots "$TEMP/BotEro-activity9-acceptance"` | **通过**。三主题的活动信息标题在 390×844 为 y=487.9px，在 1440×900 为 y=587.4px（上限 550/650）。标题、徽标和截止时间完整在首屏；截图无灯串、通栏长海报或渐变横条纹。信封可聚焦，Enter 打开原始 JPG 新标签，带 noopener。 |
| AC3 适配 | `py -3.13 test/browser/paper.py christmas` | **通过**。3 主题 × 8 宽度（320/390/560/561/760/761/768/1440）× 3 标题，无整页横溢或标题碰树顶，560/561 切换正确。减少动效下信封无动画；损坏图片样本保留可读标题与信息表。 |
| AC4 流程 | `node test/test_activities_detail_render.js && py -3.13 test/browser/paper.py christmas` | **通过**。34 条 DOM 断言及浏览器用例通过。报名、进行、结束、取消四态的管理、加入、投稿、下家、接龙倒计时、作品和分享符合原条件。含图片增删的投稿载荷及导出浅底保持不变，浏览器实际下载 activity-9.png，PNG 宽度为 720px。 |
| AC5 交付 | `python -m pytest -q`、`py -3.13 test/browser/paper.py layout`、`openspec validate 2026-12-16-activity9-christmas-card --strict` | **通过**。1069 passed（370.82s，18562 warnings），27 页 × 4 宽度 × 3 主题 = 324 组通过，变更严格校验通过。版本常量与更新日志均为 2.6.1，旧彩灯待发布说明已移除。 |

补充：`node test/test_motion_layer.js` 75 条通过；`git diff --check` 通过。正式页面截图和 pytest 日志保留在本机临时目录，不随代码入库。未在真实设备、Safari 或生产部署上验证。
