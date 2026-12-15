# 验收记录

环境：Windows / Python 3.14 / Node v24.20.0；`python -m pytest -q` 使用会话临时 DB，不触真实 `data.db`/`server_data`。

## AC 逐条

| 编号 | 命令 | 结果 | 证据 |
|---|---|---|---|
| AC01 | `node test/test_lightbox_motion.js` | 通过 | 12 项 ok：关闭加 `closing` 后节点保留、`img` 的 `transitionend` 不截断、灯箱自身 `transitionend` 才移除、reduced-motion 立即移除、关闭途中重开不误删、源码不再有 `setTimeout(...,200)` 且使用 `transitionend` |
| AC02 | `node test/test_motion_layer.js` | 通过 | 49 项 ok：`dialog`/`dialog[open]`/`@starting-style`/`allow-discrete` + backdrop 过渡；三档揭示变体 + `reveal-pop`；按压用独立 `scale:0.96` 且不在用 `transform: scale`；`.motion-loading`+`motion-pulse`；`theme-reveal`+`html.theme-vt`；`html:not(.theme-vt) .site-nav` 命名；新页过渡用 `--motion-base`；无 `.entering`/`motion-enter`；`Motion.enter`/`stagger` 已删、`loading` 已加；关键帧属性全在 {opacity,transform,clip-path}；reduced-motion 块覆盖 dialog/backdrop/.lightbox/.motion-loading/[data-reveal].revealed/theme-vt |
| AC03 | `node test/test_motion_layer.js` | 通过 | 「reveal 语义值全部合法（共 21 处）」ok：`webapp/static/*.js|*.html` 中所有 `dataset.reveal=` / `data-reveal` 取值 ∈ {card,row,section}，无空值残留（独立 grep 复核 21 处：card 10、row 5、section 6） |
| AC04 | `node test/test_theme.js` | 通过 | 22 项 ok：原 5 组断言保持通过；新增 VT 分支（`startViewTransition` 调用 1 次、过渡前已加 `theme-vt`、圆心变量 `--vt-x=30px`/`--vt-y=40px`/`--vt-r` 数值 px、微任务后主题写入 `data-theme` 与 localStorage、结束后类与变量清理）、reduced-motion 走同步路径且不调用 `startViewTransition` |
| AC05 | `node test/test_nav_render.js` | 通过 | 10 项 ok：nav 注入 DOM 且 `headTouched=false`、源码无 `createElement("style")`、`base.css` 含 `.site-nav {` 与 `.site-nav a.active`、nav 样式块内无 `#` 硬编码色值；`test/test_trpg_records_dom.js` 同步更新该断言后 118 项全 ok |
| AC06 | `grep -rnE "transition:[^;]*[0-9]" core/web/static/base.css core/web/static/profile.css webapp/static/timeline.css webapp/static/trpg.css webapp/static/guestbook.css webapp/static/schedule.css webapp/static/forum.css webapp/static/tools.css webapp/static/login.css` | 通过 | 无输出；`test_motion_layer.js` 同口径断言「样式文件无硬编码 transition 时长」ok |
| AC07 | `node test/test_motion_layer.js`；浏览器人工 | 静态通过 / 人工待核对 | 断言 ok：`load` 捕获监听、跳过 `.lightbox` 与 `img.complete`、WAAPI `img.animate`、时长/曲线读 `--motion-fast`/`--ease`、无字面量时长。浏览器观感项见下「人工核对待所有者」 |
| AC08 | 静态规则核对 + 浏览器人工 | 静态通过 / 人工待核对 | 14 个 `<dialog>` 无自定义 `transform`/`opacity`（grep 核实无冲突）；按压选择器含全部 9 个补齐组件；`.site-nav` 命名视图元素与 `.theme-vt` 停用规则存在；4 处 sentinel 已接 `Motion.loading`（timeline/forum/forum_detail/gallery，`window.Motion` 判空）。实际渲染观感需浏览器逐项看清单 |
| AC09 | `python -m pytest -q` | 通过 | `1068 passed, 18561 warnings in 364.41s (0:06:04)`（新增 `test_lightbox_motion.js`、`test_motion_layer.js` 已由 `test_dom_render_suites.py` 自动纳入） |
| AC10 | `openspec validate 2026-12-15-webapp-motion-upgrade --strict`（归档前）；归档后 `openspec validate webapp-motion --strict`；`grep -n "2.5.0" core/config.py CHANGELOG.md` | 通过 | validate strict 通过；`BOTERO_VERSION = "2.5.0"` 与 `CHANGELOG.md:12 ## [2.5.0]` 一致；`specs/web-gallery.md` 动效约束节已更新；归档与实现同一 commit |

## 人工核对待所有者（浏览器，Chrome 桌面；对应 AC07/AC08 的观感部分）

仓库无 headless 浏览器设施，以下需在真实浏览器里过一遍（`design.md`「人工验证清单」）：

1. 14 个 `<dialog>` 开关有 ≤250ms 淡入/位移与遮罩淡入，无瞬跳。
2. `.tools-btn`/`.cal-nav-btn`/`.weekday-btn`/`.trpg-tab`/`.forum-tag`/`.tools-tag`/`.weekly-pager-btn` 按下有轻微缩放。
3. 设置页切换三种配色：从点击位置圆形扩散；DevTools 关闭 View Transitions 或 Firefox 下瞬切。
4. 议事厅 → 工具箱跳转：顶栏静止、正文淡入。
5. 未缓存图片淡入、刷新缓存不闪、灯箱加载中半透明占位保留、关闭完整淡出后消失。
6. 时间线 / 议事厅 / 图库滚动加载：sentinel 呼吸脉动，到底停止。
7. DevTools → Rendering → Emulate `prefers-reduced-motion: reduce` 重跑 1–6：全部无动画且内容立即可见。
