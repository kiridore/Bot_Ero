# Spec: Web 应用体系（图库/个人中心/跑团/留言簿/闹钟/活动）

> 关联规范: [database.md](database.md) | [conventions.md](conventions.md) | [architecture.md](architecture.md)
> 父文档: [CLAUDE.md](../CLAUDE.md)
> 最后更新: 2026-08-21 (全站登录门控：新增 `/login` 独立登录页；`login_guard` 中间件对全部路由统一鉴权（Bearer 头或 `botero_key` cookie 双通道），未登录页面 302 / API 与媒体 401；auth.js 全局 401 拦截 + 退出按钮)

---

## Constraint: 应用拓扑

Web 端按功能域拆分为 **12 个模块（`gallery`/`guestbook`/`profile`/`trpg`/`alarms`/`activities`/`live`/`timeline`/`forum`/`tools`/`weekly`/`donate`）**，全部注册在 **1 个 FastAPI 进程（`webapp`，端口 8765）** 上：每个模块的 `app.py` 导出 `router = APIRouter()`，`webapp/app.py` 统一 include。**单一 origin（根域 `littlero.tech`）按路径分区**：API/静态/媒体在根路径（全局唯一），页面在 `/gallery` `/guestbook` `/profile` `/profile/schedule` `/trpg` `/activities` `/live` `/forum` `/tools` `/weekly` 等前缀路径；根域 `/` 为**时间线社区主页**（`webapp/static/timeline.html`，登录可见；侧边栏导航数据经 `GET /api/nav` 提供（数据文件 `webapp/timeline/entries.json`，唯一入口维护点））。

| 模块 | 包 | 路径分区 | 职责 |
|------|------|------|------|
| 图库 | `gallery` | `/gallery` | 打卡图库瀑布流 + /thumb /media + 打卡数据 API |
| 留言簿 | `guestbook` | `/guestbook` | 留言列表/发表/点赞 |
| 个人中心 | `profile` | `/profile`（`/profile/checkin` `/profile/shop` `/profile/settings`） | 个人主页/打卡/商店/称号/设置 5 域聚合 |
| 跑团 | `trpg` | `/trpg`（`/trpg/char/{user_id}/{char_id}` `/trpg/records` `/trpg/records/{group_id}/{start_dir}` `/trpg/media/...`） | 车卡创建/编辑/查看 + 跑团记录列表与聊天气泡回顾 |
| 日程/闹钟 | `alarms` | `/profile/schedule`（旧 `/alarms` 302） | 月历展开 + 闹钟 CRUD |
| 活动 | `activities` | `/activities`（`/activities/{activity_id}`） | 活动归档/详情（接龙/匹配/征集三类可并行，结束后可一键生成分享长图 PNG 下载） |
| 直播间 | `live` | `/live` | SRS HTTP-FLV 直播播放 + 在线状态探测 |
| 时间线 | `timeline` | `/`（主页） | Event Server（POST/DELETE `/api/timeline/events` + GET `/api/timeline`，读状态端点 `/api/timeline/poll` `/api/timeline/new` `/api/timeline/read`）；时间线主页（30s 轮询「查看 N 条新事件」pill + 逐卡未读高亮）+ 打卡隐私读侧过滤（见「时间线打卡隐私」约束）+ `/api/nav` 导航数据 |
| 议事厅 | `forum` | `/forum`（`/forum/new` 发帖/编辑（`?id=`）`/forum/tags` `/forum/{post_id}`） | 长文/公告/投票/评论 + tag 管理；作者可编辑/删除自己的帖子 |
| 工具箱 | `tools` | `/tools` | 网页链接收藏卡片（icon 解析自域名、关键字搜索、双维度排序、tag 徽标/筛选、点击统计、卡片/列表双视图） |
| 周报 | `weekly` | `/weekly`（`/weekly/{week_key}`） | 群周报归档：`GET /api/weekly` 列表、`GET /api/weekly/{week_key}` 详情；报纸排版页面 |
| 赞赏 | `donate` | `/donate` | 收款码展示：站长手动上传图片到 `paths.donate` 目录（默认 `server_data/donate/`，无管理后台），`GET /api/donate/images` 目录扫描列表（jpg/jpeg/png/webp/gif）+ `GET /donate/media/{filename}` 提供图片（含路径穿越防护），页面按目录内容自动展示 |

```
┌─────────────────────┐     ┌──────────────────────────────────────────┐
│  main.py (bot)       │     │  webapp (单进程, 127.0.0.1:8765)          │
│  ws://127.0.0.1:3001 │     │  /gallery /guestbook /profile /trpg /forum /tools /weekly │
│                      │     │  /profile/schedule /activities /live /timeline（11 个 APIRouter） │
└────────┬────────────┘     │        │  └─ Caddy 全量反代              │
         │                  │        └── / (时间线社区主页，登录可见)     │
         └──────────┬───────┘
                    │
              ┌─────▼─────┐
              │  data.db   │  (共享 SQLite，WAL；webapp 经 core 访问)
              └───────────┘
```

**启动:** `python -m webapp [--host HOST] [--port PORT]`（默认端口 8765；`--db`/`--images` 覆盖数据库/图片目录）。

**MUST NOT:** 旧子域 URL（`https://gallery.littlero.tech` 等）与旧单体路径不提供重定向，直接失效；模块之间不互相内链页面路径，同源引用一律用根相对路径（`/gallery` 等）。

**MUST NOT:** 给 uvicorn 加 `--workers` 多进程 worker（多 worker 重新引入多进程 SQLite 写竞争）。

---

## Constraint: 2026 年度回顾是浏览器专题，不是常驻导航模块

- 未启用时已登录访问年度路径返回 404。显式执行 R1 快捷部署后，所有社区登录账号都能通过 URL 阅读共同内容，不限制超级用户。全体登录可读的快捷版和专用回环预览通过版次响应头 `X-Yearbook-Entry: 1` 允许首页展示横幅，展示许可不参与鉴权。旧手工测试版仍可用单个合法 `yearbook.test_user` 限制单账号；快捷版不受此账号限制。配置不再有公开开关，残留 `online` 键一律忽略。正式模式只接受已明确启用、来源群与摘要相符的第 3 版整本包，拒绝第 2 版和仅预览包。首页只探测 `/api/yearbook/2026/edition`，在「时间线」标题下、动态列表外展示横幅，仅「年度总结」四字链接到 `/yearbook/2026`，点击时复核。单账号测试、停供或未获许可时不占位，报头和导航不增设入口。详见[部署手册](../docs/yearbook-deployment.md)。
- 仅显式 `python -m webapp --yearbook-preview --host 127.0.0.1` 接受本机验收；不允许通配、反代、外部来源或复用其他业务下载路径。只接受年报、登录和必要公共壳资源，受限素材不得放在 `/static` 或 `/shared`。独立配置及开关见[数据契约](yearbook-data.md)。
- 对页面、统计、片段、头像、缩略图、大图逐次核对社区登录和启用版，正式开放后所有已登录账号均可阅读共同内容。来源群仅用于核对包，禁止按名单、群籍、活跃度或负责人身份限制读者，不请求或缓存群名单。仅当前账号与入选作者匹配时对应消息为本人，不返回作者键。无发言记录者不出现本人气泡。读完再次确认控制记录与版次。未登录页面 302、API/媒体 401，请求来源被拒 403，停供、不可见或旧对象 404，分页非法 422，控制异常 503；年度响应 `private, no-store`。个人报告和个人挑战仍仅本人可见。
- 正式年报写入：`yearbook.public_origin` 可指定唯一 HTTPS 来源，缺省或空字符串沿用请求自身来源。显式错配记录配置错误，拒绝写入，不改登录、读取和专用回环预览。Origin 若存在须唯一且完全匹配；仅持 Cookie 不可省略，Bearer 不能覆盖错误来源。逐项核对 Referer 与 Sec-Fetch-Site，不按转发头增加允许来源。
- 年报封面只保留一句邀请语和「开始阅读」。目录用右侧加减号展开或收起章节，保留键盘操作和可访问名称；正文和尾声沿用原有版式。
- 本届只交付电脑和手机浏览器。[接口表](../docs/webapp-api.md)中 15 个具名 JSON 操作进入 OpenAPI。页面、图片与下载不入快照。浏览器使用服务端的 `is_me`、精彩点和片段内目标，不猜身份；无获准入口则不展示。只有历史缺图才显示缺图，网络失败与未获准不同。
- 电脑侧栏、手机全屏；关图后回片段，关片段后回原日期、指标与阅读锚点。后台先清理，回来重查，同版换号也不沿用旧锚点或图片，不拼接不同版次。401 退到登录，403/503 隐藏受限画面而不注销社区身份。

- 同组连续阅读，详情、回放和大图分层返回。个人主题和收藏由当前账号定位；封面可预选个人挑战但不自动开局。仅保存未完成答题进度，末答清除；成绩单留在当次会话。留言一人一条，提交即展示，修改不自动覆盖冲突；离线收录默认不勾选。手动封存与发行是独立操作。正式版切换、账号变化或停供后重查，禁止复用旧的私有内容。

## Constraint: 共享层（`core/`）

子应用与 bot 共用同一 `core/` 包，**MUST NOT** 在子应用内复制共享逻辑：

| 模块 | 职责 |
|------|------|
| `core/config.py` | 统一 `config.yaml` 读取（bot 与 Web 唯一来源，import 时 `yaml.safe_load`）；`webapp/gallery/config.py` 为兼容再导出层 |
| `core/auth.py` | `make_login_key` / `verify_login_key`（HMAC 登录密钥） |
| `core/web/auth_deps.py` | `get_current_user_id` / `get_optional_user_id`（登录依赖注入，唯一权威副本；feature 模块一律从本模块 import，**MUST NOT** 各自复制） |
| `core/onebot_client.py` | `resolve_display_name` / `resolve_avatar_url`（QQ 昵称/头像） |
| `core/title_defs.py` | `TITLE_DEFS` 加载 |
| `core/database_manager.py` + `core/db/` | `DbManager` 统一数据库访问（WAL + busy_timeout=5000；checkin/points/shop/lottery/titles/alarm/immortal/quest/activity/guestbook 各业务 manager） |
| `core/character_store.py` / `core/user_settings.py` | 角色卡/个人设置 JSON 存储（原子写 tmp + os.replace） |
| `core/trpg/` | 跑团规则与角色派生计算 |
| `core/web/static/` | 共享静态（auth.js / nav.js / theme.js / base.css / profile.css / motion.css / motion.js / lightbox.js / icons.js / richtext.js / richtext.css），各子应用以 `/shared` 挂载同一目录，**MUST NOT** 复制 |

- Constraint: 全部子应用样式必须经由 `core/web/static/base.css` 的 `:root` token（报纸风数值，全站唯一来源），禁止在子应用样式文件引入新的硬编码颜色。
- Constraint: D 版 27 页共享纸面与卡纸、松柏绿、细分隔，标题用 `--serif`，正文与操作用 `--sans`；保留键盘焦点与所有入口。320/390/768/1440px 禁止整页横溢，长表/热图局部滚动。装饰不得拦截点击，媒体、二维码、活动 9 号皮肤、离屏导出按各自用途保留。浏览器样本见 `test/browser/paper.py`。
- Constraint: 全站配色主题：`base.css` 内 `:root[data-theme="dark"]`（夜间，暖暗色）与 `:root[data-theme="mono"]`（上班摸鱼，低饱和灰白 + `img { filter: grayscale(0.85) }` 低饱和灰化图片（保留少量饱和度，避免全黑白观感突兀））覆盖 token；`theme.js` 由每个页面 `<head>` 在 `/shared/base.css` 之前以同步 `<script>` 引用，首帧前依 localStorage 键 `botero_theme`（取值 `""`/`mono`/`dark`，非法回退默认）设置 `<html data-theme>` 防闪白；设置页经 `window.BoteroTheme.get()/set(v)` 读写；`set(v)` 在支持 `document.startViewTransition` 且非 reduced-motion 时以圆形扩散（motion.css `theme-reveal`，`<html class="theme-vt">` + `--vt-x`/`--vt-y`/`--vt-r`，圆心取最后一次 `pointerdown` 位置、缺省视口中心）过渡，否则同步瞬切。主题为浏览器本地偏好，**MUST NOT** 写入服务端个人设置。
- Constraint: 派生淡染色（悬浮底、遮罩、红 tint、热力图色阶）MUST 经 `--tint`/`--tint-strong`/`--red-tint`/`--red-tint-strong`/`--heat-*` token 或模块内 `color-mix()` 套 `:root` token 表达（主题切换自动跟随）；模块 CSS **MUST NOT** 引入新的硬编码颜色或独立色阶。
- Constraint: 仅 `/activities/9` 使用「星芒雪夜」圣诞贺卡，标题来自活动数据，信封在新标签打开原企划 JPG。「活动信息」省略「详情」整行，不修改存储、列表和编辑页；普通详情保留标题与详情，不下载节日图片。状态、权限、投稿与作品导出不受皮肤影响。离线验证：`py -3.13 test/browser/paper.py christmas`。
- Constraint: 第三方前端库 vendored 在 `webapp/static/vendor/`（当前仅 `html-to-image.min.js`，MIT，供活动详情页生成分享长图：离屏克隆「作品」区块 720px 宽、内联样式钉死浅色报纸色值不随主题、`pixelRatio: 1` 规避 iOS canvas 面积上限）；新增前端依赖优先考虑能否用已有库/原生 API 替代。

## Constraint: 全站动效层（motion.css / motion.js）

- **MUST:** 动效统一经由 `core/web/static/motion.css`（样式层：View Transitions 页面过渡与 `.site-nav` 跨页命名元素、主题切换圆形扩散、`[data-reveal]` 滚动揭示三分档、`dialog` 声明式开关过渡、`.motion-pop`、`.motion-loading` 加载脉动、按压反馈）与 `core/web/static/motion.js`（`window.Motion`：`reveal`/`loading`/`animateNumber`/`zoom` + 图片加载淡入 + MutationObserver 批量交错接管），**MUST NOT** 在页面内自行硬编码动画 keyframes
- **MUST:** 每个页面 HTML `<head>` 在页面自身 CSS 之前引用 `/shared/motion.css`；`</body>` 前、页面自身脚本之前引用 `/shared/motion.js`
- **MUST:** 滚动揭示给元素加 `data-reveal` 属性，取值语义分档：`card`（位移+微缩放）、`row`（短位移）、`section`（纯淡入），缺省保持 12px 位移；可选 `data-reveal-delay` 毫秒；每批按首次出现去重，首项从 0 开始（`--reveal-step` 24ms/级、`--reveal-cap` 上限 72ms，显式延迟优先），观察器以视口下方 25% 为预揭示区（`rootMargin: 0 0 25% 0`），卡片提前进场、滚动到时须已完整可见，无需手动注册
- **MUST:** 动画只作用于 transform/opacity，单次 ≤ 450ms，曲线一律使用 `--ease`/`--spring` token；动效 token（`--motion-*`/`--reveal-dist`）唯一来源 base.css `:root`，模块样式禁止硬编码过渡时长或曲线
- **MUST:** `prefers-reduced-motion: reduce` 下全部动效禁用：motion.js 不注入 `js-motion`、不暴露 `window.Motion`（页面代码用 `window.Motion` 判空做渐进增强）；motion.css 媒体查询兜底关闭全部新增动画（dialog 过渡、灯箱过渡、加载脉动、主题扩散）；JS 失败/不支持时内容 MUST 保持可见
- **MUST:** `<dialog>` 开关过渡为声明式（`@starting-style` + `transition-behavior: allow-discrete` + opacity/transform，backdrop 同步淡入淡出，≤`--motion-base`），不支持该特性的浏览器退化为瞬时开关；模块样式 MAY NOT 给 `<dialog>` 设置 `opacity`/`transform` 定位
- View Transitions API（MPA 整页过渡）为渐进增强：Chrome/Edge/Safari 生效，Firefox 自动降级普通跳转，**MUST NOT** 为它加 polyfill
- 图片加载淡入：motion.js 捕获阶段监听 `load`，对接管时未完成（非 `complete`）且不在 `.lightbox` 内的图片成功后用 WAAPI 播一次 opacity 淡入（时长/曲线运行时读 `--motion-fast`/`--ease` token，无 fill 无残留状态）；缓存命中不播
- 按压反馈用独立属性 `scale: 0.96`（不与页面自有 `transform` 冲突），仅在 `hover: hover` 且非 reduced-motion 下生效；按钮状控件选择器清单在 motion.css 集中维护
- 图库和共享灯箱对可见缩略图按中心等比展开/收回；无来源、无 WAAPI、加载失败时保留原开关。关闭等遮罩自身 `transitionend`（过滤子元素事件，400ms 兜底）；无过渡或 reduced-motion 时立即关闭。重开不受旧回调影响。
- 加载脉动：`Motion.loading(el, on)` 切换 `.motion-loading`（sentinel 加载中呼吸，加载完成/到底停止）
- 跨页过渡：root 交叉淡入淡出用 `--motion-base`；`html:not(.theme-vt) .site-nav { view-transition-name: site-nav }` 使顶栏跨页保持静止（主题扩散期间停用命名，整页含顶栏一起被 `clip-path` 覆盖）
- View Transitions API（MPA 整页过渡、主题切换圆形扩散、顶栏命名元素）为渐进增强：Chrome/Edge/Safari 生效，Firefox／不支持时自动降级普通跳转或瞬时切换，**MUST NOT** 为它加 polyfill
- 装饰性氛围动效例外（均 MUST 在 reduced-motion 下关闭）：① 时间线报头金线流动（timeline.css `masthead-flow`，`background-position` 长循环）；② 主题切换圆形扩散（motion.css `theme-reveal`，`clip-path`，`--vt-x`/`--vt-y`/`--vt-r` 驱动，`--motion-slow` ≤450ms）；③ 加载脉动（motion.css `motion-pulse`，`opacity` 1.4s 循环）
- 页面 JS 调用 `Motion.animateNumber(el, to, {duration, from})` 做数字滚动时，静态文本 MUST 保持最终值（`from` 显式传 0），保证无 JS 时内容正确

---

## Constraint: 模块统一骨架

每个功能域模块目录（位于 `webapp/` 包内）：`app.py`（`router = APIRouter()`，业务/页面路由）、`__init__.py`；静态文件全部集中在 `webapp/static/`（文件名全局唯一）。单进程入口 `webapp/app.py` 负责认证路由、时间线主页（根路径 `/` 提供 `webapp/static/timeline.html`）、router include 与静态挂载：

```python
# webapp/app.py（唯一 FastAPI 入口）
app = FastAPI(title="BotEro Web", version="1.0.0")
# login_guard HTTP 中间件：全局登录门控（见「HMAC 认证」章的「全局登录门控」约束）
# POST /api/auth/login + GET /api/auth/me（唯一一份）
# GET / → webapp/static/timeline.html（时间线社区主页，登录可见）
# GET /login → webapp/static/login.html（独立登录页，门控白名单内）
app.include_router(gallery_router)       # from webapp.gallery.app import router as ...
app.include_router(guestbook_router)
app.include_router(profile_router)
app.include_router(trpg_router)
app.include_router(alarms_router)
app.include_router(activities_router)    # 最后：/activities/{activity_id:int} 不遮蔽任何已注册路由
app.include_router(live_router)
app.include_router(timeline_router)      # Event Server + /api/nav
app.include_router(forum_router)
app.include_router(tools_router)         # 最后：/tools 页面 + /api/tools（不遮蔽任何已注册路由）
app.include_router(weekly_router)       # /weekly 页面 + /api/weekly（不遮蔽任何已注册路由）
app.mount("/static", StaticFiles(directory=webapp/static))    # 全部模块静态
app.mount("/shared", StaticFiles(directory=core/web/static))  # 共享静态

# 认证助手（基于 core.auth.verify_login_key，唯一权威副本在 core/web/auth_deps.py）
user_id = Depends(get_current_user_id)     # 必须登录，否则 401
user_id = Depends(get_optional_user_id)    # 可选登录（公开+登录混合路由）
```

- **MUST:** 认证路由（`POST /api/auth/login`、`GET /api/auth/me`）只允许存在于 `webapp/app.py`，feature 模块**不得**再定义
- **MUST:** 每个模块的 `app.py` 导出 `router = APIRouter()`，不得创建 `FastAPI()` 实例、不得 mount 静态目录
- 页面路由用 `FileResponse` 返回 `webapp/static/*.html`；页面路径带分区前缀（`/gallery` 等），API 保持根路径
- `profile` 依赖 `webapp.gallery.repository`（2 处 import：`CheckinImage`、`fetch_user_settlement_day`）——图库数据层是个人中心的数据来源

---

## Constraint: 配置

所有配置读自项目根 `config.yaml`（`core/config.py` 单一来源；完整键表见 `kb/QUICK_REFERENCE.md`）：

| 配置键 | 默认值 | 说明 |
|----------|--------|------|
| `paths.db` | `data.db` | 数据库路径 |
| `paths.images` | `server_data/record_images` | 打卡图片目录 |
| `webapp.host` | `0.0.0.0` | 绑定地址（局域网可访问；仅本机用 `127.0.0.1`） |
| `webapp.port` | `8765` | webapp 监听端口（唯一端口） |
| `live.flv_url` | `https://live.littlero.tech/live/livestream.flv` | 直播间 FLV 流地址（状态探测用）。**webapp 与 SRS 同机部署时设为 `http://127.0.0.1:18080/live/livestream.flv`**（直连本机，避免公网 hairpin 回环探测超时误报「未开播」）；浏览器播放始终走公网地址（live.js 内置） |
| `onebot.http_url` | `http://192.168.0.103:3000` | OneBot HTTP API |
| `onebot.token` | `123456` | OneBot HTTP 令牌 |
| `bot.default_group` | `296470819` | 默认群号（昵称查询） |
| `thumbs.cache_dir` | `server_data/thumb_cache` | 缩略图缓存目录 |
| `thumbs.max_width` | `480` | 缩略图最大宽度 |
| `thumbs.max_height` | `720` | 缩略图最大高度 |
| `thumbs.jpeg_quality` | `82` | JPEG 缩略图质量 |
| `auth.salt` | （必填） | HMAC 盐值（**单一来源 `config.yaml`**，bot 与 webapp 共用；生产建议改随机值） |
| `uploads.checkin_max_images` | `9` | 单次打卡最大图片数 |
| `uploads.checkin_max_bytes` | `10485760` (10MB) | 单张图片最大字节 |
| `paths.trpg_chars` | `server_data/trpg_chars` | 跑团角色卡 JSON 存储根目录 |
| `paths.user_settings` | `server_data/user_settings` | 个人设置 JSON 存储根目录 |
| `paths.activity` | `server_data/activity_archive` | 活动归档根目录（`<活动id>/` 子目录） |
| `paths.donate` | `server_data/donate` | 赞赏收款码图片目录（手动上传，目录扫描即展示） |

---

## Constraint: 数据库共享

所有子应用与 bot 共用同一 SQLite（`config.yaml` 的 `paths.db`），**MUST** 通过 `core.database_manager.DbManager` 访问：

- 连接开启 WAL 模式，`busy_timeout=5000`（多进程并发安全）
- 子应用**只允许**经由 `core/db/*` 业务 manager 读写，不直接裸 SQL（`webapp/gallery/repository.py` 是图库只读查询的既有例外）
- `REMEDY_MARKER = "remedy_checkin"`：查询打卡数据时**必须**排除 `content = "remedy_checkin"` 的记录

---

## Constraint: HMAC 认证（密钥即 token）

```python
# 登录密钥生成（core.auth.make_login_key，QQ 插件 gallery_login_key 调用）:
key = make_login_key(user_id)  # HMAC-SHA256(user_id, AUTH_SALT)[:12] → Base64 载荷

# 验证（core.auth.verify_login_key，各子应用共享）:
user_id = verify_login_key(key)  # 返回 user_id 字符串或 None
```

**登录模型:**
- 密钥即 token：`Authorization: Bearer <key>` 或根域 cookie `botero_key`（`core/web/auth_deps.py::AUTH_COOKIE_NAME`）任一凭证；无服务端 session
- 全站共享同一登录密钥盐（`config.yaml` `auth.salt`），同一密钥在所有分区通用；**盐值单一来源为 `config.yaml`**（bot 生成密钥与 webapp 验证密钥共用，改盐只改该文件）
- 前端 token 存 localStorage（**单 origin 共享**——任一分区登录后其余分区免重复登录；`core/web/static/auth.js` 同时写根域 cookie，作为服务端页面门控凭据）
- **依赖注入:** `Depends(get_current_user_id)`（必须登录）/ `Depends(get_optional_user_id)`（可选登录），定义在 `core/web/auth_deps.py`，两依赖均双通道兜底（header 优先，缺失读 cookie）

### Constraint: 全局登录门控（`webapp/app.py` 的 `login_guard` HTTP 中间件）

- **MUST:** 白名单之外的**全部路由**（页面、API、媒体，含各模块 router 与页面 FileResponse）一律要求登录，任何新模块**不得**自行绕过或另建门控；凭证双通道：`Authorization: Bearer` 头或 `botero_key` cookie（页面导航带不了 header，cookie 是页面门控凭据）
- **白名单（唯一放行集）**：`/login`、`/api/auth/login`、`/static/*`、`/shared/*`、`/api/timeline/events*`（bot 事件上报，携带独立事件令牌，由路由 `_require_event_token` 校验，非用户登录）
- 未登录响应语义：页面路径 → `302 /login?next=<原路径+查询串>`（URL 编码）；`/api/*` 与媒体路径（`/thumb/`、`/media/`、`/forum/media/`、`/archive/`、`/donate/media/`）→ `401 JSON`（`<img>` 子资源不跟随重定向）
- `/login` 页面（`webapp/static/login.html` + `login.js`）：密钥表单登录（复用 `GalleryAuth.login`），`next` 仅接受单个 `/` 开头的站内相对路径（防开放重定向），默认 `/`；带有效会话进入登录页时自动跳回 `next`（会话自愈，覆盖「cookie 被清但 localStorage 仍有效」）
- 前端配套（`core/web/static/auth.js`，HTML 引用一律带 `?v=` 缓存版本号，当前 `?v=3`）：
  - 全局包装 `window.fetch`：同源响应 401 且非 `/api/auth/login`、非登录页自身 → 清会话并跳 `/login?next=当前路径`（页内会话失效的统一出口）
  - `renderAuth`：登录按钮跳转 `/login`（不再弹窗）；用户 chip 旁「退出」按钮（`clear()` 双清后回登录页）
  - 页面各自的 `requireAuth`/登录弹窗为休眠兜底（服务端门控保证未登录用户到不了页面），**MUST NOT** 新增依赖弹窗的登录入口

---

## Constraint: API 路由（按模块归属）

> 除登录相关外，所有 API 先经全局门控（白名单与语义见「全局登录门控」）；下表「认证」列描述路由处理器的身份使用方式——「可选/否」表示处理器本身可匿名，但未登录请求已在门控层被 401 拦截，实际到达处理器的请求必已登录。

### 认证（唯一一份，`webapp/app.py`）

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| `POST` | `/api/auth/login` | 否（门控白名单） | 登录，返回 token |
| `GET` | `/api/auth/me` | 必须 | 当前用户信息 |

### 图库（`gallery` 模块）

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| `GET` | `/api/checkins` | 可选 | 分页打卡图片列表 |
| `GET` | `/api/users` | 可选 | 所有有打卡记录的用户列表 |
| `GET` | `/thumb/{user_id}/{filename}` | 否 | 缩略图（缺失时生成，缓存到 `THUMB_CACHE`；filename 由 API 下发时 percent-encoded，服务端自动解码） |
| `GET` | `/media/{user_id}/{filename}` | 否 | 原图（filename 同上；QQ 原始文件名可含 $ [ ] % 等不安全字符，生成 URL 一律 `urllib.parse.quote` 编码，时间线存量事件在读侧幂等归一） |

### 个人中心（`profile` 模块）

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| `GET` | `/api/me/day` | 必须 | 某结算日的打卡详情 |
| `GET` | `/api/me/checkins` | 必须 | 我的打卡图分页（每页 24，仅含本地文件） |
| `GET` | `/api/me/avatar.png` | 必须 | 我的头像 PNG（同源代理 + 磁盘缓存，max-age=86400，无源 404） |
| `GET` | `/api/me/profile` | 必须 | 用户档案（热度图、称号；含 total_checkin_images 累计打卡图数） |
| `GET` | `/api/me/checkin/status` | 必须 | 本周打卡状态 |
| `POST` | `/api/me/checkin` | 必须 | 网页端打卡上传（multipart） |
| `GET` | `/api/me/shop` | 必须 | 商店货架 |
| `POST` | `/api/me/shop/redeem` | 必须 | 兑换商品 |
| `GET` | `/api/me/redeem/history` | 必须 | 本人兑换码历史（含迁移前旧记录） |
| `POST` | `/api/me/redeem` | 必须 | 提交兑换码（占位与奖励同事务） |
| `GET` | `/api/me/titles/settings` | 必须 | 称号设置 |
| `PUT` | `/api/me/titles/equipped` | 必须 | 批量设置装备 |
| `POST` | `/api/me/titles/equip` | 必须 | 装备单个称号 |
| `DELETE` | `/api/me/titles/equipped` | 必须 | 卸下全部 |
| `DELETE` | `/api/me/titles/equip/{id}` | 必须 | 卸下单个 |
| `GET` | `/api/me/settings` | 必须 | 我的个人设置（深合并，含绑定邮箱 `email`） |
| `PUT` | `/api/me/settings` | 必须 | 更新个人设置（深合并；email 仅经邮箱验证接口变更） |
| `POST` | `/api/me/email/code` | 必须 | 发送邮箱验证码（bind/unbind，60s 冷却；mail 未配置 503） |
| `POST` | `/api/me/email/bind` | 必须 | 绑定/换绑邮箱（验证码校验） |
| `POST` | `/api/me/email/unbind` | 必须 | 解绑邮箱（当前邮箱验证码确认） |

### 跑团（`trpg` 模块）

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| `GET` | `/api/me/characters` | 必须 | 我的角色列表（含 current_id） |
| `POST` | `/api/me/characters` | 必须 | 创建角色（服务端计算 hp/ac） |
| `GET` | `/api/me/characters/{char_id}` | 必须 | 我的角色详情 |
| `PUT` | `/api/me/characters/{char_id}` | 必须 | 更新角色 |
| `DELETE` | `/api/me/characters/{char_id}` | 必须 | 删除角色 |
| `POST` | `/api/me/characters/{char_id}/activate` | 必须 | 设为当前角色 |
| `GET` | `/api/characters/{user_id}/{char_id}` | 必须 | 查看他人角色（他人未公开 → 403） |
| `GET` | `/api/trpg/rules` | 否 | DND5E 规则数据（属性/技能/种族/职业/购点） |
| `GET` | `/api/trpg/records` | 必须 | 跑团记录列表（按开始时间倒序；`?mine=1` 只看自己参加的） |
| `GET` | `/api/trpg/records/{group_id}/{start_dir}` | 必须 | 记录详情（`?from=N` 增量、`?reveal=1` 包含暗骰消息） |
| `GET` | `/trpg/media/{group_id}/{start_dir}/{filename}` | 必须 | 记录图片（未登录 401；非图片文件名 400；不存在 404） |

### 留言簿（`guestbook` 模块）

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| `GET` | `/api/guestbook` | 可选 | 留言列表 |
| `POST` | `/api/guestbook` | 必须 | 发表留言 |
| `POST` | `/api/guestbook/{id}/like` | 必须 | 点赞 |

### 闹钟（`alarms` 模块）

页面为 `/profile/schedule`（日历 + 表单 + 列表；旧 `/alarms` 302 重定向至新页），`GET /api/me/calendar?month=YYYY-MM` 返回按日展开结果（自己的 + 全部群闹钟，循环只向前展开）。

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| `GET` | `/api/me/alarms` | 必须 | 闹钟列表 |
| `GET` | `/api/me/calendar?month=YYYY-MM` | 必须 | 月历展开（自己的 + 全部群闹钟；循环向前展开） |
| `POST` | `/api/me/alarms` | 必须 | 创建闹钟（`scope`: private/group，默认 private） |
| `PUT` | `/api/me/alarms/{id}` | 必须 | 编辑闹钟（仅创建者；重算规则，支持私聊/群互转） |
| `DELETE` | `/api/me/alarms/{id}` | 必须 | 取消闹钟 |

### 活动（`activities` 模块）

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| `GET` | `/api/activities` | 否 | 全部活动：进行中（open/running）在前且附成员列表（user_id/nickname/seq/status），归档（finished/cancelled）在后；含 created_by |
| `GET` | `/api/me/activities` | 必须 | 当前用户参加过的全部活动（含 my_status/my_seq/my_submitted_at/进度） |
| `GET` | `/api/activities/{id}` | 必须 | 活动详情（成员含 next_user_id/received_at、作品文字与图片 URL；进行中剥离他人作品字段但保留提交时间，本人与 finished 归档全量；接龙 running 时 pending 成员附 `eta_deadline` 预计截止 = 实际接棒/前棒预计时刻 + 每人限时，链式顺延且封顶全局截止），不存在返回 404 |
| `GET` | `/api/activities/{id}/me` | 必须 | 我的成员态与提交（can_submit/block_reason） |
| `POST` | `/api/activities/{id}/join` | 必须 | 加入报名中的活动（open 期；重复/非报名期 409；昵称经 OneBot 解析，与 QQ `/活动 加入` 同语义） |
| `POST` | `/api/activities/{id}/submit` | 必须 | 网页提交作品（multipart；增量语义：`content` 覆盖文本、`files` 追加到末尾（`{seq}-{n}` 续编号）、`removed` 列表删除对应已有图片；三者可任意组合，全部为空 400；文本编辑/删图不重置其他字段） |
| `POST` | `/api/activities` | 必须 | 创建活动（type/title/description/hours_per_user/signup_deadline/deadline；匹配必带截止、日期须未来、每群唯一进行中）→ {ok,id,announce=可复制群公告文案}。群固定 DEFAULT_GROUP_ID，created_by=登录用户 |
| `PATCH` | `/api/activities/{id}` | 必须 | 创建人/超管编辑：open 可改 标题/描述/每人限时/报名截止/截止，running 仅 标题/描述/截止；他字段 400，结束后 409 |
| `POST` | `/api/activities/{id}/start` | 必须 | 仅 open；人数预检（接龙≥1 匹配≥2）后写 signup_deadline=now，bot 心跳 ≤60s 自动开始并通知（B1 方案，幂等） |
| `POST` | `/api/activities/{id}/finish` | 必须 | 仅 running；写 deadline=now，bot 心跳 ≤60s 收尾（未交置 missed+归档+群公告） |
| `POST` | `/api/activities/{id}/cancel` | 必须 | 仅 open；直接置 cancelled（与群内取消一致，无通知） |
| `GET` | `/api/activities/{id}/announce` | 必须 | 创建人/超管获取群公告文案（单一来源生成） |
| `GET` | `/archive/{id}/media/{filename}` | 否 | 活动作品图片（限制在 `ACTIVITY_ROOT` 内，防路径遍历） |

### 直播间（`live` 模块）

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| `GET` | `/api/live/status` | 否 | 直播在线状态（方案 A 数据流探测：读 FLV 流 2s，收到任意字节=在线；未开播时 SRS 挂住连接→超时→离线） |
| `POST` | `/api/live/heartbeat` | 可选 | 观众心跳（body `{client_id}`；登录态经 Bearer 解析昵称，匿名单记 client_id；进程内存在场表，75s 无心跳过期，同 client 10s 节流） |
| `GET` | `/api/live/viewers` | 否 | 当前观众列表：已登录按 user_id 去重显示昵称（成员徽标），匿名单个显示（`匿名观众 #xxxx`）；`{"viewers": [...], "count": N}` |
| `GET` | `/api/live/streams` | 必须 | 流地址下发：`{"flv": <flv_url>, "hls": <hls_url>|null}`；`hls` 来自 `config.yaml` `live.hls_url`，未配置为 `null`（客户端隐藏 HLS 入口或回落 FLV）；其余 live API 不变 |

### API 契约（2.0.0 起，面向 web 前端与移动/PC 客户端）

- **OpenAPI 完整性**：全部 `/api/*` JSON 路由声明响应 schema（`GET /openapi.json` 登录态可取）；图片响应路由（`/api/me/avatar.png`、`/api/tools/icon`）豁免。
- **认证**：全局 HTTP Bearer security scheme（`/api/auth/login` 与 `/api/timeline/events*` 标注 `security: []` 豁免，后者用事件令牌）；生成客户端自动携带。
- **分页双形态**：全局无 `limit` 参数——偏移列表 `page`/`page_size` → `{items,total,page,page_size}`；游标流（timeline、forum posts/comments）`cursor`/`page_size` → `{items,next_cursor}`（timeline 为 `events` 形态）。
- **错误体**：`{"detail": ...}`；状态码属契约，`detail` 文案不属于。
- **媒体**：六个媒体前缀稳定；载荷内为相对路径，客户端以 base_url 拼接。
- **契约演进**：默认只允许 additive 变更；破坏性变更必须 minor bump + CHANGELOG 标注 + 旧形态保留一版。回归：`test/scripts/check_webapp_api_contract.py`。客户端向人类可读参考见 `docs/webapp-api.md`。

### 工具箱（`tools` 模块）

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| `GET` | `/api/tools` | 可选 | 链接列表（`q` 关键字搜索标题/简介/URL；`sort=time\|hot` × `order=asc\|desc` 双维度排序，默认 `time`+`desc`（最新在前，`id DESC`）；`tag=` 按 tag 名精确过滤，非法 sort/order → 422；每项含 `created_by`、`click_count`（点击次数）、`tags`（tag 名数组）及 OneBot 解析的提交者 `created_by_name`/`created_by_avatar`，解析失败降级回 QQ 号） |
| `GET` | `/api/tools/tags` | 可选 | 全部 tag 及使用数量（仅 count > 0，按数量降序、同名升序；`{"tags": [{"name": "...", "count": N}]}`，公开） |
| `GET` | `/api/tools/icon` | 可选 | 卡片图标兜底解析（`?domain=`，仅已收录链接的域名；客户端先直连 `https://<domain>/favicon.ico`（走用户网络、无超时），失败/10s 挂起才请求本端点——服务端抓首页 `<link rel="icon">` 发现，结果入库缓存，无图标 404 负缓存 7 天；内网/回环地址拒绝防 SSRF；上游超时 4-5s、体积 ≤512KB、重定向 ≤3 跳） |
| `POST` | `/api/tools` | 必须 | 添加链接（仅登录用户可提交；`title` 1-50、`description` ≤200、`url` 须 http/https；可选 `tags` 数组——每个 strip 后 ≤20 字、最多 10 个、同名去重，超限 → 400；非法 URL → 400；返回 `{"ok": true, "id": N}`；成功后推送时间线事件 `source=tools`，`{id:}` 占位符渲染提交者） |
| `PUT` | `/api/tools/{id}` | 必须 | 修改自己提交的链接（body 同 POST，tag 整体替换；非本人 → 403，不存在 → 404；成功后撤回旧时间线事件并以同 `tools_link:{id}` key 重发最新内容） |
| `POST` | `/api/tools/{id}/click` | 否 | 点击计数（公开自增，无需登录；不存在 → 404；返回 `{"ok": true, "clicks": N}`） |
| `DELETE` | `/api/tools/{id}` | 必须 | 删除自己提交的链接（非本人 → 403，不存在 → 404；成功后按 `tools_link:{id}` 撤回时间线事件） |

### 周报（`weekly` 模块）

| 方法 | 路径 | 登录 | 说明 |
|------|------|------|------|
| `GET` | `/api/weekly` | 必须 | 归档列表：每期 issue/start/end/total_messages/headline.title，按 week_key 倒序，仅返回 `core.config.GROUP_ID` 数据 |
| `GET` | `/api/weekly/{week_key}` | 必须 | 详情：整行 `data_json` 返回；不存在 → 404 |

### App 更新（`appversion` 模块）

| 方法 | 路径 | 登录 | 说明 |
|------|------|------|------|
| `GET` | `/api/app/version` | 必须 | Flutter 客户端应用内更新的**版本清单**（version/version_code/apk_url/sha256/size/notes/min_supported_version_code/published_at），数据源为 `config.yaml` 的 `app_update` 段；未配置或 `apk_url` 为空 → 404「未配置应用更新」；配置非法（version_code 非整数 / apk_url 非 http(s) / sha256 非 64 位 hex / size 负数）→ 500 且 detail 点名出错字段。**服务端不托管 APK**：`apk_url` 指向外部对象存储直链，客户端自行下载并校验 SHA-256 后拉起系统安装器。发布流程见 `docs/app-release.md` |

### 议事厅（`forum` 模块）

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| `GET` | `/api/forum/tags` | 必须 | 全部被引用 tag 及使用数量（`{"tags": [{"id","name","created_at","post_count"}]}`；仅返回至少被一个帖子引用的 tag，删帖/编辑移除引用后悬空 tag 自动清理，不再出现「引用(0)」） |
| `GET` | `/api/forum/posts` | 必须 | 帖子列表（`tag`/`type` 可选过滤，置顶优先 + `id` 倒序 keyset 分页），每项含 `view_count`（浏览量） |
| `GET` | `/api/forum/posts/{id}` | 必须 | 帖子详情（投票帖附子投票票数与当前用户已投）；每次 GET 浏览量 `view_count` +1（含编辑页预填加载，按请求次数计不按人去重），返回值含本次浏览后的最新计数；不存在/已删 → 404 |
| `POST` | `/api/forum/images` | 必须 | 正文图片上传（multipart，字段 `file`；仅 JPG/PNG/WebP/GIF，单张 ≤10MB（`uploads.forum_image_max_bytes`），否则 400；返回 `{"url": "/forum/media/<name>"}`，uuid 文件名不可枚举） |
| `PATCH` | `/api/forum/posts/{id}` | 必须 | 编辑自己的帖子（`title`/`body_json`/`tags` 可改，`tags` 整体替换；类型与投票结构不可改；非本人 → 403，不存在 → 404；成功后撤回旧时间线事件并按 `forum_post:{id}` 同 key 重发最新内容——重发行带新 rowid/新 received_at，重新入列并按新事件计算未读） |
| `DELETE` | `/api/forum/posts/{id}` | 必须 | 删除自己的帖子（级联删除评论/选项/投票/标签关联；非本人 → 403；成功后先按 `forum_comment:{id}` 逐条撤回该帖全部评论事件、再按 `forum_poll_close:{id}` 撤回投票结束事件（无则 `deleted=0`）、最后按 `forum_post:{id}` 撤回帖子事件——物理删帖后评论行已级联消失，评论 id 集合必须在删除前取） |
| `GET` | `/api/forum/posts/{id}/comments` | 必须 | 评论线程列表（两级：顶层 `id ASC` keyset 分页（时间正序，从旧到新，`cursor`/`limit≤100`），每条附 `replies[]`（`id ASC` 串内正序）；每项含 `parent_id`/`root_id`/`edited_at`/`status`，回复的回复附 `reply_to_user_id`/`reply_to_name`；仍有存活回复的软删项以 `status:'deleted'` 占位返回；响应含 `total`（open 状态总数）与 `next_cursor`（下一页顶层起点）） |
| `POST` | `/api/forum/posts/{id}/comments` | 必须 | 发评论/回复（`{"body_text": 1..2000, "parent_id": 评论id|null}`；`parent_id` 须为同帖存活评论否则 400（不存在/跨帖/软删占位均拒），两级封顶：回复的回复 `root_id` 仍指向顶层；成功按 `forum_comment:{id}` 发时间线事件） |
| `PATCH` | `/api/forum/comments/{comment_id}` | 必须 | 编辑自己的评论（`{"body_text": 1..2000}`；非本人 → 403，不存在/已软删 → 404；成功后撤回旧时间线事件并按 `forum_comment:{id}` 同 key 重发最新内容（语义同帖子编辑：重新入列计未读）；返回 `{"ok", "comment"}`，`comment.edited_at` 记录最后编辑时间） |
| `DELETE` | `/api/forum/comments/{comment_id}` | 必须 | 删除自己的评论（仍有存活回复 → 软删占位（`status='deleted'`、正文清空、回复链与子事件保留）；无存活回复 → 物理 DELETE；非本人 → 403；成功后按 `forum_comment:{id}` 撤回自身时间线事件） |

### 页面路由（FileResponse）

页面路由在各模块（前缀路径，根域 `/` 为时间线社区主页，登录可见）：

| 模块 | 路径 |
|--------|------|
| `webapp/app.py` | `/login` 独立登录页（门控白名单，密钥表单 + `next` 回跳 + 会话自愈） |
| `timeline` | `/` 时间线社区主页（登录可见；侧边栏导航 + 无限滚动 feed + 30s 新事件轮询 pill + 逐卡未读高亮（渲染即上报已读、被看到后渐变褪回）） |
| `gallery` | `/gallery` 图库主页 |
| `profile` | `/profile` 个人主页；`/profile/checkin` 网页打卡；`/profile/shop` 积分商店；`/profile/settings` 称号设置 |
| `trpg` | `/trpg` 车卡管理；`/trpg/char/{user_id}/{char_id}` 角色卡只读查看页 |
| `guestbook` | `/guestbook` 留言簿 |
| `alarms` | `/profile/schedule` 日程日历（旧 `/alarms` 302 重定向） |
| `activities` | `/activities` 活动归档（三区块：我参加的活动（登录可见）/ 进行中的活动（含成员列表）/ 活动归档）；`/activities/{activity_id}` 活动详情页（标题/发起时间/报名结束/截止/状态/详情/参加人员；接龙 running 显示当前轮到谁与剩余时间；匹配 running 显示每人下家；归档展示作品），不存在返回 404；创建人卡片/详情带管理入口，列表页带发起入口 |
| `activities` | `/activities/new` 活动发起页（类型/标题/描述/每人限时/报名截止/截止；匹配必填截止；成功后展示可复制群公告文案）；登录门控 |
| `activities` | `/activities/{activity_id}/manage` 活动管理页（仅创建人/超管，其余显示拒绝卡片）：open 编辑标题/描述/限时/报名截止/截止 + 开始/取消，running 编辑标题/描述/截止 + 提前结束，15s 轮询状态；open 常驻群公告文案复制；开始/结束借道心跳约 1 分钟生效 |
| `live` | `/live` 直播间（mpegts.js 播放 `live.littlero.tech/live/livestream.flv`，未开播遮罩 + 点击播放 + 10s 状态轮询；不支持 MSE 的浏览器提示降级；观众面板 25s 心跳 + 15s 列表刷新，登录显示昵称） |
| `forum` | `/forum` 帖子列表（tag 过滤）；`/forum/new` 发帖（`?id=` 编辑模式，类型/投票结构不可改）；`/forum/tags` tag 管理；`/forum/{post_id}` 帖子详情（投票/评论，作者可见编辑/删除按钮）；`/forum/media/{filename}` 正文图片读取（公开，uuid 文件名） |
| `tools` | `/tools` 工具箱（链接卡片网格 + tag 云（全部 tag 及使用数量，点击筛选）+ tag 徽标/筛选 + 双维度排序 + 点击统计 + 关键字搜索 + 卡片/列表双视图，卡片 icon 浏览器直连默认路径、失败/超时转服务端解析兜底（favicon.ico → 首页 link rel=icon，入库缓存），头部操作/删除为图标按钮（自托管 lucide SVG，眼睛图标示点击数），添加需登录，登录用户可编辑/删除自己提交的链接） |
| `weekly` | `/weekly` 最新一期重定向；`/weekly/{week_key}` 报纸详情页（报头 + 5 版渲染 + 归档导航） |

---

## Constraint: 跑团车卡

角色卡与个人设置**不存 SQLite**，改存 JSON 文件（bot 与各子应用共用 `core/character_store.py` / `core/user_settings.py`，写路径均为原子写 tmp + os.replace）：

```
server_data/trpg_chars/<user_id>/meta.json        # {"current_id": 3, "order": [1,2,3]}
server_data/trpg_chars/<user_id>/<char_id>.json   # 单个角色完整数据（任意嵌套 dict）
server_data/user_settings/<user_id>.json          # 个人设置（文件不存在 = 全默认值）
```

- 根目录可用 `config.yaml` 的 `paths.trpg_chars` / `paths.user_settings` 覆盖（默认见上文配置表）
- **隐私开关:** `privacy.char_public`（bool，缺省 `True`）。`GET /api/characters/{user_id}/{char_id}` 仅本人或对方已公开时可访问，否则返回 403
- 设置经 `GET/PUT /api/me/settings` 读写，`PUT` 深合并，不覆盖未传字段
- 角色创建/更新由 `core/trpg/character.py` 的 `finalize()` 计算派生值，非法数据返回 400
- `level` 不入盘编辑，由 `xp` 派生：`xp>0` 时按 `XP_THRESHOLDS`（`core/trpg/rules.py:72`，20 级阈值表，索引 0=1 级）反推，`xp<=0` 时回退原 `level` 字段
- **旧数据迁移**：提交（创建/更新）时若 `xp<=0 且 level>1`，自动回填 `xp = XP_THRESHOLDS[level-1]`（阈值下限）
- `race`/`class_name` 仅可选官方清单（`/api/trpg/rules` 的 `races`/`classes` 键，编辑器为 select）；旧数据自定义文本读侧兼容——编辑时追加「（自定义）」临时选项，服务端对未知种族/职业按无属性加值/HP 骰 8 处理（`race_bonuses()`/`class_info()` 返回空）
- 属性生成三方式（编辑器按钮，结果直接写入 `*_score`，服务端不区分来源）：**购点法**（属性值 8-15，总额 27 点，成本表 `POINT_BUY_COST`）、**4d6k3 掷骰**（掷 4 取 3）、**标准数组** `[15,14,13,12,10,8]`
- `/api/trpg/rules` 额外返回 `xp_thresholds`（经验阈值表）与 `alignments`（九宫格双轴：`{law:[守序,中立,混乱], moral:[善良,中立,邪恶]}`）

### 角色卡字段清单（5E 主卡面）

基础：`char_name` / `race` / `class_name` / `level` / `background` / 六维属性 `*_score` / `proficient_skills` / `hp` / `ac` / `notes`。5E 主卡面扩展：

| 分区 | 键（类型） |
|------|-----------|
| 身份 | `alignment` (str，九宫格组合：守序/中立/混乱 × 善良/中立/邪恶，中立×中立=`绝对中立`，存组合字符串如「守序善良」；非九宫格自定义文本仍可写入)、`xp` (int，等级派生源) |
| 属性豁免 | `saving_profs` (list[str]，6 属性名) |
| 战斗 | `current_hp` (int)、`temp_hp` (int)、`speed` (int，缺省 30)、`death_saves_success` (int)、`death_saves_fail` (int)、`inspiration` (bool) |
| 资源 | `equipment` (list[str]，每行一条)、`other_proficiencies` (str)、`attacks` (list[str]，格式 `名称|加值|伤害`，如 `长剑|+5|1d8 挥砍`)、`features` (str) |
| 背景四要素 | `personality_traits` / `ideals` / `bonds` / `flaws`（均 str） |

### 派生计算口径（不入盘，由 `finalize()` 计算）

以下字段**不写入角色卡 JSON**，每次读取时由 `core/trpg/character.py:finalize()` 计算：

- `scores` = 基础属性 + 种族加值（`str_score` 等六键覆盖写回）；`hp`/`ac` 例外：已有非零值则保留，否则按 `hp=职业骰+体质加值`、`ac=10+敏捷加值` 计算并**写回存储**
- `level` = `xp>0 ? level_from_xp(xp) : 原 level`（`level_from_xp` 按 `XP_THRESHOLDS` 反推，见 `core/trpg/character.py:13`）
- `prof_bonus` = `2 + (level-1)//4`
- `save_mods`（6 属性名→值）= 属性加值 +（该属性 ∈ `saving_profs` ? `prof_bonus` : 0）
- `skill_mods`（技能名→值）= 属性加值 +（技能 ∈ `proficient_skills` ? 2 : 0）
- `passive_perception` = `10 + 感知加值 + (察觉 ∈ proficient_skills ? 2 : 0)`
- `initiative` = 敏捷加值
- `hit_dice` = `{level}d{职业骰}`

---

## Constraint: 跑团记录（录制落盘与网页浏览）

跑团录制**录制即落盘**，结构化数据是唯一事实来源（bot 写、webapp 只读，路径常量集中在 `core/trpg/records.py`）：

```
server_data/trpg_records/<群号>/<YYYY-MM-DD_HH-MM-SS>/
├── meta.json        # {version:2, group_id, group_name, start, end, roles, participants}
├── messages.jsonl   # 每行一条：time/sender_type/user_id/nickname/char_name/role/segments[/secret]
├── imgs/img_NNNN.<ext>  # 录制中图片即时下载
└── record.md        # 导出时由 messages.jsonl 生成（不再由内存消息生成）
```

- **状态判定**（不存字段，按文件推断）：`meta.end` 为 null = 录制中；`end` 有值且无 `record.md` = 已结束·未导出；有 `record.md` = 已导出。崩溃残留按「录制中」展示，最新消息超 10 分钟时追加「（可能已中断）」，系统不自动改状态或删数据
- **写入唯一方是 bot 进程**：`messages.jsonl` 在 `runtime_context.recording_lock` 内整行追加；`meta.json` 重写用 tmp + `os.replace` 原子替换；webapp 逐行解析并跳过半写坏行
- **可见性**：所有登录用户可看全部记录，参与关系只用于「只看我参加的」筛选
- **暗骰**：`.rh` 结果以 `secret: true` 入档；详情 API 默认过滤但计入 `total`（客户端游标取 `total`，过滤不会造成增量错位），`reveal=1` 才返回；页面默认不显示，顶部「显示暗骰」开关控制
- **路径校验**：群号 `^\d+$`、目录名 `^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$`、媒体名 `^img_\d{4}\.(jpg|jpeg|png|gif|webp)$`，非法一律拒绝，禁止把请求参数直接拼进文件系统路径
- `/trpg/media/` 在登录门控的 `_UNAUTHORIZED_PREFIXES` 内（未登录 401 而非 302，否则 `<img>` 会把登录页 HTML 当图片）

---

## Constraint: 时间线打卡隐私（读侧动态可见性）
打卡事件在**读侧**按「事件标记 × 作者设置 × 查看者身份」动态过滤，写入侧不拦截、历史事件不回填：

- **事件标记**：`source=checkin` 事件 `data.private=true` 表示私聊/网页打卡（QQ 群聊打卡无此标记）。无 `data.private` 标记的事件（含全部历史事件）视为群聊类型，由 `checkin_display_group` 状态管辖。
- **作者设置**（`core/user_settings.py` JSON，每作者每页仅读一次）：按打卡类型四态独立设置，
  `privacy.checkin_display_private`（私聊/网页打卡）/ `privacy.checkin_display_group`（群聊打卡），
  值 ∈ `show|blur|text|hidden`，缺省 `show`：
  - `hidden`：该类型打卡事件**对他人完全隐藏**（`/api/timeline`、`/api/timeline/poll` 计数、
    `/api/timeline/new` 三端点同口径，pill 计数与实际卡片一致）；作者本人仍可见，事件 dict 附
    `self_only: true`（前端渲染「仅自己可见」角标）。
  - `blur`：该类型事件的图片 URL 对非作者查看者追加 `?blur=1`（已含 query 用 `&`）；作者本人始终原图。
  - `text`：该类型事件对非作者查看者剥离图片（`data.images` 置空）并附 `images_hidden: true`
    （前端渲染「图片仅作者可见」角注）；作者本人始终原图。
  - **旧键迁移**：旧布尔键 `private_checkin_public`（False→私聊=hidden）/ `checkin_image_public`
    （False→两类=blur）在首次读取时懒迁移回写并删除，此后旧键被完全忽略。
  - **状态标记**：`/api/timeline` 与 `/api/timeline/new` 的每条打卡事件另带与查看者无关的
    `checkin_state`（`show|blur|text|hidden`，作者设置原值）；hidden 事件仍只对作者下发。
    该字段是作者设置的权威值，`self_only`/`images_hidden`/`?blur=1` 则是查看者相关的展示变换结果。
- **实现约束**：过滤在 Python 侧（作者设置存 JSON 文件，无法下推 SQL）；态按事件粒度判定
  （类型 = data.private ? private : group，同作者两类可各自独立）；`feed` 逐页补取直到填满 limit
  或取尽（连续隐藏事件带的补页上限 5 页）；`new` 的 `next_after` 取自含隐藏行的已消费批次
  （被过滤事件对查看者永不返回，直接跨过）；`poll` 经 `TimelineManager.rows_unread_after`
  轻量行后同样过滤计数（上限 1000，仅驱动 pill）；**blur/text 事件可见，不影响 poll/new 计数**。
- **模糊图端点**：`GET /thumb/{user_id}/{filename}?blur=1` 返回该缩略图的高斯模糊版（`thumbnails.ensure_blurred`，独立 `blur-` 前缀缓存文件，不覆盖缩略图本身；模糊对象是缩略图而非原图）。
- **图库口径（与时间线同一设置、同一判定函数）**：`GET /api/checkins` 的类型由 `checkin_records.is_private` 决定（1 = 私聊/网页打卡，0 = 群聊），状态取自 `checkin_display()` 对应值：作者本人全部记录可见且两支 URL 原样；非作者 `show` 为 `/thumb/…` + `/media/…`、`blur` 的 `thumbnail_url` 与 `image_url` **都是** `/thumb/…?blur=1`（不下发任何 `/media/` 路径）、`text`/`hidden` 的条目**照常下发**但两支 URL 均为空字符串（图片不可见：前端渲染 `.card-placeholder` 占位并注明「图片仅作者可见」，不绑定灯箱）。`total`/`has_more` 统计全部下发条目（含占位卡）。
- **图库与时间线的差异（所有者裁决）**：时间线 `hidden` 事件对非作者完全不下发；图库是「打卡存在性」展示面——卡片（昵称 + 打卡时间）可见、图片位不可见。两者不要求一致，不得把一方改成另一方口径。
- **媒体直链不强制（已知边界）**：`/thumb`、`/media` 只校验登录与路径是否落在 `IMAGE_ROOT` 内，不看查看者与作者设置——非作者若已持有或构造直链仍可取原图，与「时间线 `blur` 仅改写 URL」同一强度；将来收紧时收口点就是这对媒体路由。
- 已知边界：对某查看者永久隐藏的未读事件不会产生已读回执，`/api/timeline/read` 的 `remaining` 可能不为 0、水印不推进——客户端 pill/翻页均以游标为准，不受影响。

## Constraint: 服务层模式

每个业务域的服务模块与路由分离，全部位于 `webapp/` 包内：

```
webapp/gallery/    repository.py    ← 数据库只读访问层（图库查询）
                   thumbnails.py    ← 缩略图生成/缓存
                   dates.py         ← 结算日计算
webapp/profile/    profile_service.py   ← 档案数据构建
                   checkin_service.py   ← 打卡业务逻辑
                   shop_service.py      ← 商店兑换
                   title_settings.py    ← 称号装备管理
webapp/alarms/     alarm_service.py     ← 闹钟 CRUD
webapp/guestbook/、webapp/trpg/、webapp/activities/   逻辑已在各自 app.py 或 core/db/ manager
```

---

## Constraint: 仓储层（`webapp/gallery/repository.py`）

独立于 Bot 端 `DbManager` 的只读数据库访问：

```python
# 上下文管理器模式
with _connect() as conn:
    conn.execute("SELECT ...", params)
    return conn.fetchall()

# row_factory = sqlite3.Row（返回字典式行）
```

**REMEMBER_MARKER:** 查询打卡数据时排除 `content = "remedy_checkin"` 的记录。`profile` 模块依赖本模块（`CheckinImage`、`fetch_user_settlement_day`）。

---

## Constraint: 安全

### 路径遍历防护

```python
# _assert_under_root(path) 验证文件在允许的目录内
# 用户提供的 user_id 和 filename 中禁止 ".." 和 "/"
```

### 上传限制

- 单次最多 `CHECKIN_MAX_IMAGES` 张（默认 9）
- 单张最大 `CHECKIN_MAX_BYTES` 字节（默认 10MB）

### 认证盐值

- `AUTH_SALT` 必填于 `config.yaml` `auth.salt`（缺失时启动即退出；模板提供占位值）
- **部署单一来源**：项目根 `config.yaml` 的 `auth.salt`（bot 与 webapp 两进程共读），改盐只改该文件

---

## Constraint: 静态前端

共享静态（`core/web/static/`，唯一挂载点 `/shared`，由 `webapp/app.py` mount）：

```
core/web/static/
  auth.js       ← 认证 token 管理（单 origin localStorage 共享 + 根域 cookie 作为页面门控凭据；全局 fetch 401 拦截跳 /login；goLogin/logout/renderAuth（登录按钮 + 用户 chip + 退出按钮）；HTML 引用带 ?v= 缓存版本号）
  nav.js        ← 站点导航条（全站共享，只注入 DOM、当前分区高亮；样式在 base.css `.site-nav`；部署时改 NAV_HOME_URL）
  base.css   ← 报纸风主题 token 全站唯一来源（含 .btn-logout）
  profile.css   ← 个人中心样式
  motion.css / motion.js ← 全站动效层（见下节）
  lightbox.js   ← 共享图片灯箱（时间线 .tl-images a 与议事厅 img.forum-img 点击放大；关闭等自身 transitionend 后移除）
  icons.js      ← 自托管 lucide SVG 图标（工具箱操作按钮、议事厅浏览量等）
```

全部模块静态合并为**单一目录 `webapp/static/`**（49 个文件，文件名全局唯一，以 `/static` 挂载，由 `webapp/app.py` mount）：

```
webapp/static/
  login.html + login.js + login.css        ← 独立登录页（密钥表单 + next 回跳 + 会话自愈）
  index.html + gallery.js                       ← 图库主页 /gallery（瀑布流 + 无限滚动）
  profile.html/js、checkin.html/js、shop.html/js、settings.html/js
  trpg.html/js（车卡管理）、char_view.html/js（只读查看）、trpg.css
  guestbook.html/js、guestbook.css
  schedule.html/js/css                        ← 日程页 /profile/schedule（旧 /alarms 302）
  activities.html/js、activities_detail.html/js
  live.html/live.js/mpegts.min.js             ← 直播间（mpegts.js 1.7.3 内置，与 SRS 官方播放器同款；flv.js 1.6.2 与该 SRS 实例不兼容已弃用）
  timeline.html + timeline.js + timeline.css  ← 时间线社区主页（根路径 /）
  forum.html/js/css、forum_detail.html/js、forum_new.html/js、forum_tags.html/js ← 议事厅（/forum）
  tools.html/js/css                            ← 工具箱（/tools）
  weekly.html/js/css                           ← 周报（/weekly）
```

时间线社区主页位于 `webapp/static/`（`timeline.html` + `timeline.js` + `timeline.css`），由 `webapp/app.py` 在根路径 `/` 提供，登录可见（数据 API `GET /api/timeline` 走 `get_current_user_id`，未登录 401）。侧边栏功能导航数据 `GET /api/nav`（数据文件 `webapp/timeline/entries.json`，**唯一入口维护点**）；登录态与全站统一（引入 `/shared/auth.js`，`GalleryAuth.renderAuth` 渲染登录按钮/用户卡片，样式走 `core/web/static/base.css` 的报纸风 token）。

- 原生 JavaScript，无框架
- 认证 token 通过 `Authorization: Bearer <token>` 头传递，服务端同时接受根域 cookie `botero_key`（页面门控/无 header 请求的凭据）
- 同源引用一律用根相对路径（如 profile 的媒体 URL 为 `/media/...`、分区间跳转 `/gallery` 等），不内链其他分区绝对路径

---

## Constraint: 部署

- 完整部署（systemd unit 示例、环境变量注入、Caddy 反代配置）见 [`docs/web-apps-deployment.md`](../docs/web-apps-deployment.md)
- 单进程 `python -m webapp`（默认 8765），`WorkingDirectory` 指向仓库根；全部部署可变值读自项目根 `config.yaml`（db/端口/盐等，`BOTERO_CONFIG` 可定位其他路径）；systemd 单 unit `botero-web.service`，Caddy 根域 `littlero.tech` 全部流量反代 8765（主页/分区/API 均由 webapp 路由）；无子域 DNS
- **直播间上游**：SRS 部署在局域网（如 `10.100.0.2:18080`），公网经子域 `live.littlero.tech`（Caddy 反代 + `Access-Control-Allow-Origin: *`，TLS）暴露 HTTP-FLV；webapp 仅经 `config.yaml` `live.flv_url` 探测/播放，不直连 SRS

