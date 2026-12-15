# Tasks

## 1. 共享动效层（`core/web/static/`）

- [x] 1.1 `base.css`：接收 `nav.js` 内联的 `.site-nav` 全部样式（删除 `#xxxxxx` fallback）；`.card`（`base.css:377`）与 `.lightbox img`（`base.css:456`）的硬编码过渡改 `var(--motion-fast) var(--ease)`。验证：`node test/test_nav_render.js`、AC06 grep。对应 AC05、AC06。
- [x] 1.2 `nav.js`：删除内联 `<style>` 注入，只保留 DOM 注入。验证：`node test/test_nav_render.js`。对应 AC05。
- [x] 1.3 `motion.css`：新增 `dialog` / `dialog[open]` / `::backdrop` + `@starting-style` + `allow-discrete` 开关过渡；reduced-motion 块覆盖。验证：`node test/test_motion_layer.js`、人工清单第 1 项。对应 AC02、AC08。
- [x] 1.4 `motion.css`：揭示三档变体 `[data-reveal="card"|"row"|"section"]`（缺省保持 12px 位移）。验证：`node test/test_motion_layer.js`、人工清单。对应 AC02、AC03。
- [x] 1.5 `motion.css`：按压反馈改独立属性 `scale: 0.96` 并补齐遗漏按钮状组件（`.tools-btn`/`.tools-icon-btn`/`.tools-icon-btn-sm`/`.cal-nav-btn`/`.weekday-btn`/`.trpg-tab`/`.forum-tag`/`.tools-tag`/`.weekly-pager-btn`）；保留触屏与 reduced-motion 跳过。验证：`node test/test_motion_layer.js`、人工清单第 2 项。对应 AC02、AC08。
- [x] 1.6 `motion.css`：View Transition 提速（`::view-transition-new(root)` 用 `--motion-base`）；新增 `html:not(.theme-vt) .site-nav { view-transition-name: site-nav }`；新增 `html.theme-vt` 下的圆形扩散规则与 `theme-reveal` 关键帧（`clip-path`，驱动变量 `--vt-x`/`--vt-y`/`--vt-r`）；reduced-motion 块覆盖。验证：`node test/test_motion_layer.js`、人工清单第 3、4 项。对应 AC02、AC08。
- [x] 1.7 `motion.css`：新增 `.motion-loading` 脉动（`opacity` 1.4s 循环）+ reduced-motion 关闭；删除 `motion-enter` 关键帧与 `.entering`。验证：`node test/test_motion_layer.js`。对应 AC02、AC08。
- [x] 1.8 `motion.js`：删除 `Motion.enter`/`Motion.stagger`；新增图片加载淡入（捕获 `load` + 首屏扫描；跳过 `complete` 与 `.lightbox` 内图片；WAAPI 时长/曲线读 `:root` token）；新增 `Motion.loading(el, on)`。验证：`node test/test_motion_layer.js`、人工清单第 5、6 项。对应 AC02、AC07、AC08。
- [x] 1.9 `theme.js`：`set()` 接入 `document.startViewTransition` 圆形扩散（顶层 pointerdown 捕获坐标 → `--vt-x`/`--vt-y`/`--vt-r`，加/移除 `theme-vt`，半径到最远角；无 API 或 reduced-motion 走原同步路径；`document.addEventListener`/`window.matchMedia` 判空）。验证：`node test/test_theme.js`。对应 AC04。
- [x] 1.10 `lightbox.js`：关闭改等自身 `transitionend`（过滤子元素冒泡）+ 400ms 兜底；reduced-motion 立即移除；重开互不影响。`gallery.js` 的 `transitionend` 监听补 `e.target !== lightbox` 守卫。验证：`node test/test_lightbox_motion.js`。对应 AC01。

## 2. 模块层接入（不改 HTML 模板结构）

- [x] 2.1 硬编码过渡 token 化：`profile.css:508`、`guestbook.css:89`、`schedule.css:114`、`timeline.css:452`、`trpg.css:269`、`trpg.css:373` 改 `var(--motion-fast) var(--ease)`。验证：AC06 grep 无输出。对应 AC06。
- [x] 2.2 hover/focus 过渡补齐：`tools.css`（`.tools-card:hover`、`.tools-del:hover`、`.tools-edit:hover`、`.tools-btn:hover`、`.tools-tag:hover`、`.tools-dialog-actions button.primary:hover`）、`forum.css`（`.forum-tag:hover`、`.forum-btn:hover`、`.forum-btn-secondary:hover`、`.forum-btn-danger:hover`、`.forum-link:hover`、`.forum-comment-actions button:hover`）、`login.css`（`.login-card input:focus`）；`weekly.css` 无 hover 规则不改。验证：AC06 grep 无输出 + 人工核对 hover 有过渡。对应 AC06、AC08。
- [x] 2.3 `data-reveal` 语义值（卡片）：`activities.js`×3 → `card`；`gallery.js`、`tools.js`、`shop.js`、`profile.js`×2、`schedule.js`、`guestbook.js` → `card`。验证：`node test/test_motion_layer.js`。对应 AC03。
- [x] 2.4 `data-reveal` 语义值（行）：`timeline.js`、`forum.js`、`forum_detail.js:192`、`trpg.js`、`trpg_records.js` → `row`。验证：`node test/test_motion_layer.js`。对应 AC03。
- [x] 2.5 `data-reveal` 语义值（区块）：`char_view.js`×3、`forum_detail.js:277`、`login.html`、`weekly.html` → `section`。验证：`node test/test_motion_layer.js`。对应 AC03。
- [x] 2.6 加载脉动接入 4 处 sentinel：`timeline.js`、`forum.js`、`forum_detail.js`、`gallery.js` 在加载中调 `Motion.loading(el, true)`，结束/到底调 `false`（`window.Motion` 判空不报错）。验证：人工清单第 6 项 + 既有 DOM 回归。对应 AC08、AC09。

## 3. 测试

- [x] 3.1 新增 `test/test_motion_layer.js`：motion.css/motion.js/base.css/nav.js 结构断言、新增关键帧属性白名单、指定 CSS 文件无硬编码过渡时长、全部 `data-reveal` 赋值取值 ∈ `{card,row,section}`、图片淡入判空与跳过规则。验证：`node test/test_motion_layer.js` 全 ok。对应 AC02、AC03、AC05、AC06、AC07。
- [x] 3.2 新增 `test/test_lightbox_motion.js`：灯箱关闭等自身 `transitionend`、`img` 事件不截断、reduced-motion 立即移除、关闭途中重开不误删。验证：`node test/test_lightbox_motion.js` 全 ok。对应 AC01。
- [x] 3.3 更新 `test/test_theme.js`：新增 `startViewTransition` 分支用例（回调执行、写 `dataset`/localStorage、`theme-vt` 类加/移除）、reduced-motion 走同步分支；原 5 条断言保持通过。验证：`node test/test_theme.js` 全 ok。对应 AC04。
- [x] 3.4 更新 `test/test_nav_render.js`：「样式已注入」断言改为不注入 `<style>` + `base.css` 含 `.site-nav` 规则且无 `#` 色值。验证：`node test/test_nav_render.js` 全 ok。对应 AC05。
- [x] 3.5 全量回归：`python -m pytest -q`。验证：全绿（新 node 用例由 `test_dom_render_suites.py` 自动纳入）。对应 AC09。

## 4. 文档与交付

- [x] 4.1 `specs/web-gallery.md`：更新「全站动效层」约束节（共享层清单、`Motion` API 变化——删 `enter`/`stagger`、增 `loading`；揭示语义值 `card`/`row`/`section`；新增装饰性例外：主题扩散 `clip-path` 与加载脉动循环；弹窗/图片淡入/按压 `scale`/跨页顶栏命名）；更新 `nav.js` 描述（样式在 `base.css`）。验证：人工核对与实现一致。对应 AC10。
- [x] 4.2 `CHANGELOG.md` 顶部新增 `[2.5.0]` 节；`core/config.py::BOTERO_VERSION` 2.4.3 → 2.5.0。验证：`grep -n "2.5.0" core/config.py CHANGELOG.md`。对应 AC10。
- [x] 4.3 逐条执行 AC01–AC10，把命令与结果记入 `acceptance.md`；归档前 `openspec validate 2026-12-15-webapp-motion-upgrade --strict` 通过，归档后 `openspec validate webapp-motion --strict` 通过。验证：`acceptance.md` 完整、两次 validate 均通过。对应 AC10。

## Workflow follow-up

- 归档变更（`openspec archive 2026-12-15-webapp-motion-upgrade`）与实现同一 commit，提交消息用中文 Conventional Commits（如 `feat(webapp): 全站动效层升级`）。
- 归档后确认主规范 `openspec/specs/webapp-motion/spec.md` 已生成且 Purpose 正确。
