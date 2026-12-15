# Design

## Context

现状见 proposal.md「Why」。补充约束（读 `specs/web-gallery.md` 第 71–79 行得到）：

- 动效统一经 `motion.css`/`motion.js`，页面内 MUST NOT 硬编码关键帧；动画只作用于 `transform`/`opacity`，单次 ≤ 450ms，曲线只用 `--ease`/`--spring`；`prefers-reduced-motion` 全关；装饰性氛围动效是显式例外（已有 `masthead-flow` 对 `background-position` 长循环）。
- `motion.css` 在所有页面 CSS 之前加载（`<head>` 顺序），`motion.js` 在页面脚本之前；这意味着第 1 层 token 化的模块样式里，后加载的模块 CSS 与 `motion.css` 的层叠顺序是确定的（模块 CSS 在后）。
- 前端没有浏览器自动化设施：现有前端回归是 `test/test_*.js`（node + 最小 DOM stub，自动纳入 `test_dom_render_suites.py`），无 headless 浏览器。因此 CSS 效果只能做**静态/结构断言 + 人工核对**，JS 行为（灯箱关闭、主题切换分支）用 stub 行为测试。

本改动**无数据落盘、无数据库表、无 API 路由、无跨进程读写**；唯一的持久化是既有的浏览器 `localStorage` 键 `botero_theme`（语义不变）。失败路径只有"现代特性不支持/JS 失败"，一律走渐进增强降级。

## Goals / Non-Goals

**Goals:**
- 消除现有的时长/曲线分叉与灯箱截断。
- 给"开关类"交互（14 个 `<dialog>`、图片出现、主题切换、加载中）补上过渡。
- 让揭示动效按组件角色分档，不再全站同一个动画。
- 所有新增动效可一键被 reduced-motion 关掉，且旧浏览器降级为瞬时。

**Non-Goals:**
- 不改任何 HTML 结构/布局/尺寸/配色 token。
- 不做列表删除的退出动画（需要动画 `height`，违反合成属性约束）。
- 不合并 `gallery.js` 自有灯箱（要改 `index.html`）。
- 不做方向感知的页面过渡（需要 `pageswap`/导航类型判定，收益低、复杂度高）。

## Decisions

### D1 弹窗过渡：声明式 CSS（`@starting-style` + `allow-discrete`）

在 `motion.css` 加全局规则：`dialog` 基础态 `opacity: 0; transform: translateY(8px) scale(0.98)`，`dialog[open]` 归位，`@starting-style { dialog[open] { … } }` 给出起始值，`transition` 列表含 `overlay`/`display` 的 `allow-discrete` 以便退出也过渡；`::backdrop` 同法只过渡 `opacity`。

- 为什么：零 JS、零 HTML 改动，一处覆盖 10 个页面 14 个弹窗。退出动画靠 `display`/`overlay` 离散过渡，不能用 JS 延迟 `close()`（要改 14 处调用点）。
- 备选：JS 包装 `showModal`/`close` 用 WAAPI（改 14 处调用点 + 拦截原生 close，拒绝）。
- 冲突核对：现有模块对 `<dialog>` 的样式只设 `border`/`background`/`padding`/`width`，**没有** `transform`/`opacity`；`dialog[open]`（0,1,1）高于 `.day-dialog`（0,1,0），所以我们的 `transform`/`opacity` 不会被覆盖，也不会覆盖模块的其它属性。`::backdrop` 的 `background` 由模块规则（0,1,1）设置，我们只声明 `opacity`/`transition`，互不冲突。
- 降级：不支持时 `transition` 列表里的 `overlay`/`display` 被忽略，`dialog` 仍是 `[open]` 显示/关闭即隐藏，瞬时开关，功能不变。

### D2 按压反馈：改用独立属性 `scale`

`motion.css` 的按压规则从 `transform: scale(0.96)` 改为 `scale: 0.96`，选择器补齐遗漏组件（清单见 spec）。

- 为什么：`transform` 会和页面自有的 hover 位移（`.card:hover`、`.tools-card:hover` 的 `translateY(-2px)`）抢同一属性；且 `motion.css` 加载在模块 CSS **之前**，同特定度下模块的 `:hover` 规则会赢，按压缩放失效。`scale` 是独立属性，与 `transform` 叠加而不冲突，且是合成属性。
- 备选：提高 `:active` 选择器特定度（脆弱、每次加组件都要算特定度，拒绝）；把按压规则散回各模块 CSS（违反集中约束，拒绝）。

### D3 图片加载淡入：`motion.js` 内 WAAPI，不加类名

`motion.js` 在 `document` 捕获阶段监听 `load`（`load` 不冒泡但捕获可拿到），页面加载时再扫一遍现存 `<img>`：对 `!img.complete` 且不在 `.lightbox` 内的图片，在加载完成后 `img.animate([{opacity:0},{opacity:1}], {duration, easing})`；`duration`/`easing` 从 `getComputedStyle(documentElement)` 读 `--motion-fast`/`--ease`（`parseFloat` 失败回退 150/默认曲线）。

- 为什么选 WAAPI 而不是加 CSS 类 + `animation`：类方案在动画未播放（元素 `display:none`、被克隆进 `html-to-image` 离屏节点）时会留下 `opacity: 0` 或影响导出快照；WAAPI 无 `fill`，动画结束自动回到自然样式，零残留状态、零 CSS 类。`html-to-image` 克隆 DOM 做活动分享长图，不会克隆正在运行的动画。
- 为什么跳过 `complete`：缓存命中时动画会让图片"闪一下"，应直接显示。
- 为什么跳过 `.lightbox`：灯箱有 `is-loading` 时 `opacity: .25` 的占位语义，不能被覆盖。
- 边界：`load` 只成功触发；404/坏图不淡入（`error` 不管）。懒加载图片在滚动到视口触发 `load` 时才淡入，正确。`Motion` 在 reduced-motion 下整体提前 return（沿用既有约定），不装监听。

### D4 揭示分档：CSS 属性选择器，不改 JS 机制

`motion.css` 用 `[data-reveal="card"|"row"|"section"]` 定义变体（`card`：`translateY(8px)` + `scale(0.985)`；`row`：`translateY(6px)`；`section`：只 `opacity`），缺省保持 `translateY(12px)`。`motion.js` 完全不变（`applyDelay` 与 MutationObserver 交错照常工作，因为选择器是 `[data-reveal]` 任意值都匹配）。

- 21 个调用点只改 `dataset.reveal = ""`/`data-reveal` 的属性值（映射见 tasks.md）。
- 备选：JS 按 class/tag 自动猜角色（会猜错，且每个页面有自己的组件语义，拒绝）。

### D5 主题切换圆形扩散

`theme.js`：

1. 顶层（`<head>` 同步执行时）挂 `pointerdown` 捕获监听记录最后坐标；`document.addEventListener` 存在才挂（测试 stub 没有它，必须判空）。
2. `set(v)`：
   - `run = () => { apply(v); v ? localStorage.setItem : removeItem; }`（与现状完全一致）。
   - `reduce = (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches)`。
   - 若不支持 `document.startViewTransition` 或 `reduce` → **同步** `run()`（保持 `test_theme.js` 原本的同步断言）。
   - 否则：把圆心/半径写入 `document.documentElement` 的 `--vt-x`/`--vt-y`/`--vt-r`（半径 = 到最远角距离），加类 `theme-vt`，`document.startViewTransition(run)`，`transition.finished`（带一次兜底 `setTimeout` 450ms）后移除 `theme-vt`。
3. `motion.css` 新增：
   - `html.theme-vt::view-transition-old(root) { animation: none }`
   - `html.theme-vt::view-transition-new(root) { animation: theme-reveal var(--motion-slow) var(--ease) both; mix-blend-mode: normal }`
   - `@keyframes theme-reveal { from { clip-path: circle(0 at var(--vt-x) var(--vt-y)) } to { clip-path: circle(var(--vt-r) at var(--vt-x) var(--vt-y)) } }`
   - 类名限定 `html.theme-vt` 是为了不影响跨页导航的 root 淡入淡出（同一对伪元素，不能被全局 `animation: none` 覆盖）。
- 为什么取全局 pointerdown 而不在 `settings.js` 传坐标：`change` 事件没有 `clientX`，键盘切换也没有坐标；全局记录还能自动覆盖将来任何调用 `BoteroTheme.set()` 的入口，零调用点改动。
- `clip-path` 属"非 transform/opacity"——在 `specs/web-gallery.md` 动效约束节登记为装饰性例外（与 `masthead-flow` 同类），且 reduced-motion 下不启动过渡。
- `--motion-slow` = 450ms，恰好满足"单次 ≤ 450ms"。

### D6 跨页过渡：缩短交叉淡入 + 顶栏命名视图元素

- `::view-transition-new(root)` 的 `animation` 由 `--motion-slow` 改 `--motion-base`（250ms），消除 450ms 拖沓。
- `html:not(.theme-vt) .site-nav { view-transition-name: site-nav }`：`nav.js` 注入于 24 个页面，这些页面之间跳转时顶栏保持静止，只正文过渡；不含 `nav.js` 的 3 个页面（`timeline.html`、`weekly.html`、`login.html`）没有该命名元素，View Transitions 规范对"只在一侧存在的名字"做普通进出场，不报错。
- `html:not(.theme-vt)` 限定：主题切换过渡时停用命名，否则顶栏会成为独立组，不被 `root` 的圆形 `clip-path` 覆盖，出现"正文圆形扩散、顶栏直接换色"的割裂。
- 名字唯一性：每页最多一个 `.site-nav`（`nav.js` 只注入一次）。

### D7 灯箱关闭时序

`lightbox.js::close()` 改为：`overlay = null` → 若 reduced-motion 或无 `transitionend` 支持，直接移除；否则加 `.closing`、监听 `transitionend`（**过滤 `e.target === el`**，避免 `.lightbox img` 的 `opacity` 过渡冒泡提前触发）、`{ once: true }` 后 `removeChild`，同时设 400ms 兜底定时器（防止元素不可见导致事件不触发）；重开时旧元素已脱离 `overlay` 引用，互不影响。

- `gallery.js` 同型缺陷（`lightbox.addEventListener("transitionend", finalize, { once: true })` 未过滤 target，图片加载完成可能触发提前移除）在本次一并加 `if (e.target !== lightbox) return;` 一行守卫（不改结构）。
- 备选：读 CSS 变量算时长（`getComputedStyle` 解析 ms）再 `setTimeout` —— 多一段解析、仍不如事件驱动准（拒绝）。

### D8 `nav.js` 样式归位 `base.css`

`nav.js` 内联 `<style>` 的规则原样迁到 `base.css`，删除 `#xxxxxx` fallback（token 一定存在，因为 `base.css` 总是先于任何页面加载）。`nav.js` 只保留 DOM 注入。`test_nav_render.js` 的"样式已注入"断言改为"未注入 `<style>`" + "base.css 含 `.site-nav` 规则且无 `#` 色值"。

### D9 加载脉动

`motion.css` 加 `.motion-loading { animation: motion-pulse 1.4s var(--ease) infinite }`（`opacity: 1 → .45 → 1`）。`motion.js` 暴露 `Motion.loading(el, on)`（切换类名）。4 处 sentinel 调用点（`timeline.js`、`forum.js`、`forum_detail.js`、`gallery.js`）在写 sentinel 文本时同步切类，`window.Motion` 判空。循环动画在 `specs/web-gallery.md` 登记为装饰性例外（与 `masthead-flow` 同类），reduced-motion 下 `animation: none`。

### D10 删除死 API

删除 `Motion.enter`、`Motion.stagger`、`motion.css` 的 `motion-enter` 关键帧与 `.entering`；`Motion.reveal`、`Motion.animateNumber` 保留（有真实调用）。删除前 grep 确认零引用（已确认：`entering`/`stagger` 无调用点；新事件卡片已由 `data-reveal` + MutationObserver 覆盖）。

## Risks / Trade-offs

- [dialog 全局规则可能撞上某个弹窗的自定义定位] → 已核实现有 dialog 样式无 `transform`/`opacity`；实现后按人工清单逐个打开 14 个弹窗核对。
- [`view-transition-name` 重名会导致该次过渡被跳过] → 每页只由 `nav.js` 注入一个 `.site-nav`，无重名来源。
- [旧浏览器不支持 `@starting-style`/`allow-discrete`/`startViewTransition`] → 一律退化为瞬时切换或原有交互，功能不损；`test_theme.js` 的同步断言靠"无 `startViewTransition` 时走同步路径"保持绿。
- [WAAPI 时长/曲线必须与 token 一致] → 运行时读 `:root` 计算值，非硬编码；测试断言 motion.js 不出现字面量时长。
- [加载脉动是无限循环动画，与"单次 ≤450ms"文字冲突] → 作为装饰性循环例外写入 `specs/web-gallery.md`（与 `masthead-flow` 并列），并纳入 reduced-motion 关闭。
- [浏览器缓存旧静态文件] → 无 `?v=` 变更的共享文件（`motion.css`、`theme.js`、`base.css`）用户可能短暂看到旧版；刷新后生效，无需版本号参数（`auth.js` 是唯一带 `?v=` 的，不在本次范围）。
- [`theme.js` 在测试 stub 中无 `document.addEventListener`/`window.matchMedia`] → 两处都做能力检测后再用。

## Migration Plan

- 无数据库、无配置、无路由改动；合并即生效。
- 回滚：`git revert` 本次 commit（纯静态资源 + 测试 + 文档，无残留状态）。
- 部署后浏览器强刷即可见新动效。

## 测试清单

- 新增 `test/test_motion_layer.js`（node 静态/结构断言）：
  - `motion.css` 含 `dialog[open]`、`@starting-style`、`allow-discrete`、三档 `[data-reveal="…"]` 变体、`scale:` 按压、`.motion-loading`、`html.theme-vt` 规则、`theme-reveal` 关键帧、reduced-motion 块含全部新增选择器；不含 `.entering` / `motion-enter`。
  - 新增关键帧只含 `opacity`/`transform`/`clip-path` 属性。
  - 指定 CSS 文件无 `transition` 硬编码时间值。
  - `motion.js` 含 `load` 捕获监听、跳过 `.lightbox` 与 `complete`、`Motion.loading` 存在、`enter`/`stagger` 已删除、无字面量时长。
  - 扫描 `webapp/static/*.js|*.html` 所有 `data-reveal`/`dataset.reveal` 赋值取值 ∈ `{card,row,section}`。
  - `base.css` 含 `.site-nav` 且该块无 `#` 色值；`nav.js` 不含 `createElement("style")`/`head.appendChild`。
- 新增 `test/test_lightbox_motion.js`（node 行为 stub）：关闭等自身 `transitionend`、`img` 事件不截断、reduced-motion 立即移除、关闭途中重开不误删。
- 更新 `test/test_theme.js`：`startViewTransition` 分支（回调执行、dataset 与 localStorage 更新、类名 `theme-vt`）；无 API / reduced-motion 走同步分支。
- 更新 `test/test_nav_render.js`：不注入样式 + `base.css` 有 `.site-nav`。
- 全量 `python -m pytest -q`。

## 人工验证清单（AC08，Chrome 桌面；逐项对照）

1. 打开 14 个 `<dialog>`（登录弹窗、profile 日期详情/分享、schedule 闹钟/日期详情、tools 新增、trpg 等）——开关均有 ≤250ms 淡入/轻微位移与遮罩淡入，无瞬跳。
2. 任意按钮状控件（`.tools-btn`、`.cal-nav-btn`、`.weekday-btn`、`.trpg-tab`、`.forum-tag`、`.tools-tag`、`.weekly-pager-btn`）按下——有轻微 `scale` 缩放，原有 hover 位移仍生效。
3. 设置页切换三种配色——从点击位置圆形扩散；DevTools 里禁用 JS API（或 Firefox）切换为瞬切。
4. 含 `.site-nav` 的页面之间跳转（议事厅 → 工具箱）——顶栏不动、正文淡入；进入时间线（无 nav）正常淡入。
5. 时间线/图库首屏未缓存图片加载——淡入；刷新（缓存命中）——不闪；灯箱打开加载中——仍呈半透明占位，关闭完整淡出后消失。
6. 时间线/议事厅/图库向下滚动加载——sentinel "加载中…" 呼吸脉动，到底后停止。
7. DevTools → Rendering → Emulate `prefers-reduced-motion: reduce` 重跑 1–6——全部无动画、内容立即可见、功能正常。

## Open Questions

无（所有决策已在提案阶段与所有者确认：Q1:A / Q2:要 / Q3:圆形扩散 / Q4:A / Q5:要 / Q6:A / Q7:按仓库规范）。
