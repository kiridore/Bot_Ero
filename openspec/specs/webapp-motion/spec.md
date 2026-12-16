# webapp-motion Specification

## Purpose

定义社区站 webapp 全站共享动效层（`core/web/static/motion.css`、`motion.js`、`theme.js`、`lightbox.js`、`nav.js` 的样式归属）的用户可见行为：哪些交互必须有过渡、时长与曲线的唯一来源、无障碍关闭规则，以及在不支持新特性时的降级表现。

## Requirements

### Requirement: 动效统一经共享动效层与 token

全站动效 SHALL 由共享动效层（`motion.css` 样式、`motion.js` 脚本）提供；动画时长与曲线 MUST 取自 `base.css :root` 的 `--motion-fast` / `--motion-base` / `--motion-slow` / `--ease` / `--spring` token，模块样式 MUST NOT 硬编码过渡时长或曲线，MUST NOT 在页面样式中新增动画关键帧（`timeline.css` 报头金线、`profile.css` toast 为既有例外）。

#### Scenario: 模块样式无硬编码时长

- **WHEN** 在共享样式与各模块样式中检索 `transition` 的硬编码时间值
- **THEN** 无任何命中，所有过渡均引用 `--motion-*` token

### Requirement: 弹窗开关过渡

`<dialog>` 元素打开与关闭 SHALL 带 `opacity` 与 `transform` 过渡，`::backdrop` SHALL 同步淡入淡出，单次时长不超过 `--motion-base`（250ms）；不支持 `@starting-style` 与 `transition-behavior: allow-discrete` 的浏览器 SHALL 退化为瞬时开关且功能不受影响。

#### Scenario: 打开弹窗

- **WHEN** 用户触发任意页面的 `<dialog>` 打开（登录、日期详情、分享、闹钟、工具箱新增等）
- **THEN** 弹窗以不超过 250ms 的淡入 + 轻微位移/缩放出现，遮罩同步淡入

#### Scenario: 关闭弹窗

- **WHEN** 用户关闭已打开的 `<dialog>`
- **THEN** 弹窗与遮罩在不超过 250ms 内淡出后消失，旧浏览器瞬时消失

### Requirement: 图片加载淡入

首次接管时尚未完成的图片在加载成功后 SHALL 以约 150ms 的 opacity 淡入一次；接管时已经完成的图片、失败图片和灯箱内图片 MUST NOT 参与淡入。不得因成功事件到达时图片已完成而漏播；淡入不改变布局与尺寸，且不残留元素状态。

#### Scenario: 首屏未缓存图片

- **WHEN** 页面加载一张尚未缓存的图片并解码完成
- **THEN** 该图片以约 150ms 淡入显示，页面无位移

#### Scenario: 缓存图片与灯箱图片

- **WHEN** 图片命中缓存，或图片位于灯箱弹层内
- **THEN** 不播放加载淡入

### Requirement: 揭示动效按角色分档

滚动揭示属性 `data-reveal` SHALL 接受语义取值 `card`（位移 + 微缩放）、`row`（短位移）、`section`（纯淡入）；缺省（空值或 `true`）保持既有 12px 位移 + 淡入。视口下方 25% 仍为预揭示区。自动批次 SHALL 按首次出现顺序去重，每批从 0 开始，24ms/级、上限 72ms；显式延迟优先。首屏、筛选与追加 MUST NOT 因重复发现或上一批延迟等待。

#### Scenario: 卡片与行区分

- **WHEN** 时间线滚动加载卡片（`card`）与列表行（`row`）
- **THEN** 卡片带微缩放进场，行只做短位移进场，两者不互相等待

#### Scenario: 同批插入日期组与图片

- **WHEN** 页面先追加日期容器再追加 12 张带揭示标记的卡片
- **THEN** 每张只参加一次揭示，默认首张 0ms、第二张 24ms、第四张及之后 72ms；下一批首张重新从 0ms 开始

### Requirement: 按压反馈与 hover 过渡

按钮状控件（`button`、`.btn-sm`、`.toolbar-link`、`.btn-login`、`.user-chip`、`.tl-nav-link`、`.tl-nav-sublink`、`.tl-detail`、`.forum-btn`、`.forum-link`、`.activity-link`、`.tools-btn`、`.tools-icon-btn`、`.tools-icon-btn-sm`、`.cal-nav-btn`、`.weekday-btn`、`.trpg-tab`、`.forum-tag`、`.tools-tag`、`.weekly-pager-btn`）按下时 SHALL 以独立属性 `scale` 缩到 0.96，不覆盖元素自有 `transform`；hover/focus 颜色过渡 SHALL 统一为 `--motion-fast` + `--ease`；触屏（`hover: none`）与 reduced-motion 下不缩放。

#### Scenario: 按下按钮

- **WHEN** 鼠标或触控板按下上述任意控件
- **THEN** 控件以 `scale` 轻微缩小，原有 hover 位移不受影响

### Requirement: 主题切换圆形扩散

设置页切换网页配色时，支持 View Transitions 的浏览器 SHALL 以最后一次指针位置为圆心（缺省视口中心）做不超过 450ms 的圆形 `clip-path` 扩散揭示新主题；不支持或 `prefers-reduced-motion: reduce` 时 SHALL 同步瞬切；主题键 `botero_theme` 取值规则与 localStorage 持久化语义 MUST 保持不变。

#### Scenario: 点击圆形扩散

- **WHEN** 用户在设置页点击「夜间模式」单选
- **THEN** 新配色以点击点为圆心圆形扩散覆盖整页，主题写入 localStorage

#### Scenario: 无 View Transitions 或减少动效

- **WHEN** 浏览器不支持 `document.startViewTransition` 或用户开启减少动效
- **THEN** 主题同步切换，无动画，持久化结果一致

### Requirement: 跨页过渡与顶栏连续

多页导航 SHALL 使用 root 交叉淡入淡出，时长不超过 `--motion-base`（250ms）；含顶部导航 `.site-nav` 的页面之间 SHALL 让 `.site-nav` 作为命名视图元素保持静止（仅正文过渡）；主题切换过渡期间该命名 MUST 停用，使整页（含顶栏）被圆形扩散统一覆盖。

#### Scenario: 从议事厅进入工具箱

- **WHEN** 用户从含 `.site-nav` 的页面跳转到另一个含 `.site-nav` 的页面
- **THEN** 顶栏保持静止不参与淡入淡出，正文以不超过 250ms 过渡

### Requirement: 灯箱关闭时序

灯箱关闭 SHALL 等待灯箱自身 `opacity` 过渡结束后再移除节点，MUST NOT 用短于过渡时长的定时器提前删除；子元素（图片）的 `transitionend` MUST NOT 截断关闭；`prefers-reduced-motion: reduce` 下 SHALL 立即移除；关闭途中重新打开 MUST NOT 误删新灯箱。

#### Scenario: 关闭大图预览

- **WHEN** 用户点击遮罩或关闭按钮关闭灯箱
- **THEN** 灯箱在完整淡出后从 DOM 移除，过程中不出现跳变

### Requirement: 加载态脉动

处于加载中的 sentinel/占位文本（时间线、议事厅列表、帖子详情评论、图库）SHALL 以 `opacity` 呼吸循环提示加载中，加载结束或到底时 SHALL 停止；`Motion` 不可用时 MUST 不报错且文本照常显示。

#### Scenario: 时间线向下滚动加载

- **WHEN** 时间线 sentinel 显示加载中
- **THEN** 该文本呼吸脉动；加载完成显示到底提示后停止脉动

### Requirement: 无障碍与渐进增强

`prefers-reduced-motion: reduce` 下，前述全部新增动效（弹窗过渡、图片淡入、揭示、按压缩放、主题扩散、跨页过渡、加载脉动、灯箱过渡）MUST 全部禁用；`motion.js` 加载失败或未执行时内容 MUST 保持可见（揭示元素不隐藏）；`theme.js` 的首帧防闪白行为保持不变。

#### Scenario: 开启减少动效

- **WHEN** 用户在操作系统或 DevTools 中开启 reduce motion 后访问任意页面
- **THEN** 无任何进场/弹窗/按压/扩散动画，所有内容立即可见，功能照常

### Requirement: 缩略图原位预览

图库及共享灯箱从可见缩略图打开时 SHALL 从其位置展开，关闭时回到仍可用的来源。若来源不可用、加载失败或不支持动画，MUST 保留原开关与错误处理；减少动效时立即显示或关闭，不得等待动画。切换或快速重开 MUST NOT 让旧图回调影响新图。

#### Scenario: 查看与关闭图片
- **WHEN** 用户点击图片并在加载成功后按 Esc
- **THEN** 可见图片从缩略图处展开并向缩略图收回，不改变 URL、权限、原图比例或退出方式

#### Scenario: 关闭途中打开另一张
- **WHEN** 旧预览未完成关闭就打开新图
- **THEN** 旧图迟到的加载、失败或关闭回调不移除或覆盖新图
