# Webapp 动效层升级（2.5.0）

## Why

所有者原始指令（不得改写）：

> 我想要对Webapp进行全面视觉升级，再不修改目前网页结构的前提下，对各项动效进行改进优化。先看一下整个webapp相关代码，提出一套改进方案

方案评审后所有者拍板：Q1:A（做满三层）、Q2:要（图片加载淡入）、Q3:圆形扩散（主题切换）、Q4:A（保留 hover 颜色过渡、只统一 token）、Q5:要（揭示语义分档）、Q6:A（`nav.js` 样式归位 `base.css`）、Q7:按仓库规范。

现状盘点（读代码得到的证据）：

- 全站 27 个页面已统一引入 `core/web/static/motion.css` + `motion.js`，token 在 `base.css :root`（`--motion-fast 150ms` / `--motion-base 250ms` / `--motion-slow 450ms` / `--ease` / `--spring` / `--reveal-dist`）。
- **灯箱关闭被截断**：`lightbox.js` 用 `setTimeout(..., 200)` 移除节点，而 `.lightbox` 的过渡是 `--motion-base` = 250ms，每次关闭都提前 50ms 删元素。
- **时长/曲线各写各的**：8 处硬编码 `0.15s ease` / `0.2s ease`（`base.css:377`、`base.css:456`、`profile.css:508`、`guestbook.css:89`、`schedule.css:114`、`timeline.css:452`、`trpg.css:269`、`trpg.css:373`），与 token 分叉。
- **`nav.js` 内联 `<style>` 硬编码颜色**（`#fbf7ec`、`#b8ad8e`、`#2c2a24` 等 token fallback），违反 `specs/web-gallery.md` 第 68 行"禁止硬编码颜色"约束。
- **14 个 `<dialog>`（10 个页面）开关零动画**：`showModal()`/`close()` 与 `::backdrop` 全瞬变。
- **图片无入场**：`.card img` / `.tl-images img` / `.forum-img` 加载完直接出现。
- **按压反馈白名单只枚举了 11 个选择器**，`.tools-btn`/`.cal-nav-btn`/`.weekday-btn`/`.trpg-tab`/`.forum-tag`/`.tools-tag`/`.weekly-pager-btn` 等新组件全漏。
- **主题切换瞬切换色**（`theme.js::set()` 直接改 `data-theme`）。
- **滚动揭示语义单一**：21 个 `data-reveal` 调用点全走同一个 `translateY(12px)+fade`。
- **`weekly.css` / `tools.css` / `forum.css` / `login.css` 四处 hover 基本都是瞬变**（`weekly.css` 无 hover 规则）。
- **死 API**：`Motion.enter` / `Motion.stagger` / `.entering` 定义了却零调用。
- **View Transition 全套同一段淡入淡出**，新页交叉淡入用 `--motion-slow`（450ms）偏拖沓；无跨页连续元素。

## What Changes

**共享动效层（`core/web/static/`）**

- `motion.css`：
  - 新增 `dialog` / `dialog::backdrop` 声明式开关过渡（`[open]` + `@starting-style` + `opacity`/`transform` + `transition-behavior: allow-discrete`）。
  - 新增揭示语义分档样式：`[data-reveal="card"]`（位移+微缩放）、`[data-reveal="row"]`（短位移）、`[data-reveal="section"]`（纯淡入）；缺省 `data-reveal` 保持原 12px 位移不变。
  - 按压反馈选择器改用独立属性 `scale: 0.96`（不再与页面自有 `transform` 抢属性），并补齐现有按钮状组件；保留原有触屏/reduced-motion 跳过。
  - View Transition：`::view-transition-new(root)` 时长由 `--motion-slow` 收到 `--motion-base`；新增 `html:not(.theme-vt) .site-nav { view-transition-name: site-nav }` 让顶栏跨页保持不动；新增主题切换圆形扩散关键帧（`clip-path`，由 `--vt-x`/`--vt-y`/`--vt-r` 驱动）。
  - 新增加载脉动样式（`.motion-loading` 呼吸，1.4s 循环）。
  - 删除 `motion-enter` 关键帧与 `.entering`；`prefers-reduced-motion` 块补齐所有新增选择器。
- `motion.js`：
  - 新增图片加载淡入：捕获阶段监听 `load` + 首屏扫描，对未缓存图片用 WAAPI 播一次 150ms opacity 淡入（时长/曲线读 `:root` token）；跳过已缓存（`complete`）与灯箱内图片；不写类名、不留残留状态。
  - 删除从未被调用的 `Motion.enter` / `Motion.stagger`。
  - 新增 `Motion.loading(el, on)` 切换 `.motion-loading`。
- `theme.js`：`set()` 在支持 `document.startViewTransition` 且非 reduced-motion 时经其应用主题（记录最后指针坐标作扩散圆心，缺省视口中心），否则走原同步路径；持久化键 `botero_theme` 与取值规则不变。
- `base.css`：接收 `nav.js` 内联的 `.site-nav` 全部样式（去掉 `#xxxxxx` 硬编码 fallback）；`.card`/`.lightbox img` 的硬编码过渡改为 token。
- `lightbox.js`：关闭改为等待自身 `transitionend`（过滤子元素冒泡的事件）+ 兜底定时器；reduced-motion 立即移除；关闭途中重开不误删。
- `nav.js`：只注入 DOM，不再注入 `<style>`。

**模块层（不改 HTML 模板结构，只改样式与 JS 属性值）**

- 硬编码过渡 token 化：`profile.css`、`guestbook.css`、`schedule.css`、`timeline.css`、`trpg.css`（与 `base.css` 同批）。
- hover/focus 过渡补齐：`tools.css`、`forum.css`、`login.css`（`weekly.css` 无 hover 规则，不改）。
- 21 处 `data-reveal` 调用点按角色改成语义值（`card` / `row` / `section`）：`activities.js`×3、`gallery.js`、`tools.js`、`shop.js`、`profile.js`×2、`schedule.js`、`guestbook.js`（card）；`timeline.js`、`forum.js`、`forum_detail.js`、`trpg.js`、`trpg_records.js`（row）；`char_view.js`×3、`forum_detail.js` 投票块、`login.html`、`weekly.html`（section）。
- 加载脉动接入 4 处 sentinel：`timeline.js`、`forum.js`、`forum_detail.js`、`gallery.js`（加载中调用 `Motion.loading(el, true)`，结束 `false`；`Motion` 不存在时跳过）。

**测试与文档**

- 新增 `test/test_lightbox_motion.js`（灯箱关闭时序行为）、`test/test_motion_layer.js`（动效层结构/约束断言）。
- 更新 `test/test_nav_render.js`（nav 不再注入样式 + `base.css` 含 `.site-nav`）、`test/test_theme.js`（新增 View Transitions 分支用例）。
- `specs/web-gallery.md` 更新动效约束节（共享层清单、`clip-path` 与加载脉动两个装饰性例外、揭示语义值、`Motion` API 变化）与 `nav.js` 描述。
- `CHANGELOG.md` 顶部新增 `[2.5.0]` 节；`core/config.py::BOTERO_VERSION` 2.4.3 → **2.5.0**。
- 新增指令：无。删除指令：无。新增/删除页面路径：无。数据文件/数据库表：无。

**明确不做什么**

- 不改任何 HTML 模板的元素结构、顺序、栅格与尺寸（仅 `data-reveal` 属性值）。
- 不合并 `gallery.js` 自有灯箱到共享 `lightbox.js`（需要改 `index.html` 结构，超出本次范围）。
- 不改颜色、字体、间距等静态视觉 token；不动主题取色；不修 `forum.css` 既有硬编码色（如 `.forum-btn-danger:hover` 的 `#f3d7cf`）。
- 不做列表条目退出动画（需要动画 `height`，违反"只动 transform/opacity"约束）。
- 不引入任何第三方依赖或 polyfill。

## Capabilities

### New Capabilities

- `webapp-motion`：全站共享动效层（`motion.css` / `motion.js` / `theme.js` / `lightbox.js` / `nav.js` 样式归属）的行为契约——弹窗开关、图片淡入、按压与 hover 反馈、揭示语义分档、主题切换圆形扩散、跨页过渡、加载脉动、灯箱关闭时序与 reduced-motion 关闭。

### Modified Capabilities

无。`web-navigation` 只约束导航入口与数据来源，样式所在文件属实现细节，本次不改其要求。

## Scope and Compatibility

- **社区版与私有版完全一致**：同一份共享静态文件与模块静态文件，无 edition 分支、无配置项。
- **既有部署与旧数据**：无数据库、无数据文件、无 API 路由改动，旧数据零影响。私有部署经 `/更新` 拉取主干即生效（静态文件由 webapp 进程直接提供，需刷新浏览器缓存；`auth.js` 之外的新静态引用无 `?v=` 变更，浏览器可能缓存旧 `motion.css`/`theme.js`，上线后用户强刷即最新）。
- **渐进增强与降级**：`dialog` 开关动画依赖 `@starting-style` + `transition-behavior: allow-discrete`（Chrome 117+ / Safari 17.4+ / Firefox 129+），旧浏览器退化为瞬时开关；主题圆形扩散依赖 View Transitions，不支持则瞬时切换；`prefers-reduced-motion: reduce` 下全部新增动效关闭，内容始终可见；`motion.js` 失败时揭示元素保持可见（沿用既有 `js-motion` 机制）。
- **契约面**：无 API/OpenAPI 变更，`app/openapi/openapi.json` 不受影响，手机 App 无需改动。
- 版本 2.4.3 → **2.5.0**（新功能 minor）。

## Acceptance Criteria

| 编号 | 可执行验证 | 通过条件 |
|---|---|---|
| AC01 灯箱关闭时序 | `node test/test_lightbox_motion.js` | 通过：关闭等待灯箱自身 `transitionend` 才移除（不再用 200ms 硬编码定时器）；子元素（`img`）的 `transitionend` 不触发移除；`prefers-reduced-motion` 下立即移除；关闭途中重开不误删 |
| AC02 共享动效层结构 | `node test/test_motion_layer.js` | 通过：含 `dialog[open]` + `@starting-style` + `allow-discrete` 与 reduced-motion 关闭规则；按压用 `scale` 而非 `transform`；三档揭示变体存在；新增关键帧只动 `opacity`/`transform`/`clip-path`；reduced-motion 块覆盖全部新增选择器；`Motion.enter`/`stagger` 已删除、`Motion.loading` 存在 |
| AC03 揭示语义值 | `node test/test_motion_layer.js` | 通过：扫 `webapp/static/*.js` + `*.html`，所有 `data-reveal`/`dataset.reveal` 赋值取值均 ∈ `{card,row,section}`，无空字符串赋值 |
| AC04 主题圆形扩散 | `node test/test_theme.js` | 通过：新增用例——存在 `startViewTransition` 且非 reduced-motion 时经其应用主题（回调内仍写 `dataset.theme` 与 localStorage，`set` 传 `(v)` 语义不变；设置类 `theme-vt` 并移除）；无 `startViewTransition` 或 reduced-motion 时同步应用；原 5 条断言全部保持通过 |
| AC05 导航样式归位 | `node test/test_nav_render.js` | 通过：`nav.js` 不创建 `<style>`、不写 `document.head`；`core/web/static/base.css` 含 `.site-nav` 规则且该规则块内无 `#` 硬编码色值 |
| AC06 时长/曲线统一 | `grep -rnE "transition:[^;]*[0-9]" core/web/static/base.css core/web/static/profile.css webapp/static/timeline.css webapp/static/trpg.css webapp/static/guestbook.css webapp/static/schedule.css webapp/static/forum.css webapp/static/tools.css webapp/static/login.css` | 无输出（全部改用 `--motion-*` / `--ease` token） |
| AC07 图片淡入 | `node test/test_motion_layer.js`；浏览器人工 | 断言通过：`motion.js` 监听 `load`（捕获阶段）且跳过 `.lightbox` 内图片与 `complete` 图片；人工：未缓存图片加载完成后淡入、刷新缓存图不闪、灯箱加载中的半透明占位效果不变 |
| AC08 弹窗/按压/跨页/加载脉动人工核对 | 浏览器（Chrome）按 design.md「人工验证清单」逐项 | 14 个 `<dialog>` 开关有 ≤250ms opacity+transform 过渡；按钮状控件按下有 `scale` 反馈；`.site-nav` 跨页保持静止；加载中 sentinel 呼吸、结束停止；DevTools 模拟 reduced-motion 后以上全部无动画且内容可见 |
| AC09 全量回归 | `python -m pytest -q` | 全绿（新增 `test/test_lightbox_motion.js` 与 `test/test_motion_layer.js` 经 `test_dom_render_suites.py` 自动纳入） |
| AC10 文档与归档 | 归档前 `openspec validate 2026-12-15-webapp-motion-upgrade --strict`，归档后 `openspec validate webapp-motion --strict`；`grep -n "2.5.0" core/config.py CHANGELOG.md` | 两次校验均通过；`BOTERO_VERSION = "2.5.0"` 与 `CHANGELOG [2.5.0]` 一致；`specs/web-gallery.md` 动效约束节已同步；归档与实现同一 commit |
