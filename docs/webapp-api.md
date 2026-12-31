# BotEro Webapp API 参考

适用版本 **2.0.0+**。本文是面向客户端（web 前端、Flutter 移动/PC 端）的人类可读参考；**机器权威契约是 `GET /openapi.json`**（登录态可取，含全部参数与响应 schema，可配 openapi_generator 生成类型化客户端）。

- 生产 Base URL：`https://littlero.tech`（本地联调 `http://127.0.0.1:8765`）
- 除二进制媒体外，API 为 JSON over HTTP；未携带凭证访问非豁免端点 → `401 {"detail": "未登录"}`
- 获取 openapi 快照（提交进客户端仓库，契约变化在 PR diff 可见）：

```bash
curl -H "Authorization: Bearer <图库密钥>" https://littlero.tech/openapi.json > openapi.json
```

## 认证

凭证是**图库密钥**：用户向机器人 QQ 私聊发送 `/图库密钥` 领取（按 QQ 号签发的 HMAC 密钥）。

| 端点 | 说明 |
|---|---|
| `POST /api/auth/login` | body `{"key": "<图库密钥>"}` → `{user_id, display_name, avatar_url, token}`；**token 即图库密钥本身**，无过期 |
| `GET /api/auth/me` | 携带凭证 → 当前会话信息（同上，token 为空） |

- 其后所有请求带 `Authorization: Bearer <token>`（web 端也可用根域 cookie `botero_key`）。
- **豁免**（不需要用户凭证）：`POST /api/auth/login`、`/api/timeline/events*`（bot 上报，用独立事件令牌）。
- 密钥为确定性签名：重发 `/图库密钥` 得到同一把钥匙；**单用户不可吊销**，全局吊销手段 = 服务端轮换盐（全体重领）。客户端应允许用户随时替换密钥。

## 通用约定

- **错误体**：`{"detail": <string | 校验错误数组>}`（FastAPI 默认）。**HTTP 状态码属于契约；`detail` 文案不属于**——只展示、不解析、不做逻辑分支。
- **分页双形态**（全局无 `limit` 参数）：
  - 偏移列表：`?page=1&page_size=20` → `{"items": [...], "total": int, "page": int, "page_size": int, "has_more": bool?}`；`page_size` 上限逐端点在 openapi 声明；页码超界返回空 `items` 不报错；`page=0`/`page_size=0` → 422。
  - 游标信息流（时间线、论坛帖子/评论）：`?cursor=...&page_size=20` → `{"items": [...], "next_cursor": ...}`（时间线为 `events` 形态）；首页不传 cursor，续读传上次响应的 `next_cursor`，`next_cursor: null` 即取尽。
- **媒体**：载荷内的图片引用一律为相对路径或文件名，客户端以 Base URL 拼接；`/thumb/`、`/media/`、`/forum/media/`、`/archive/`、`/trpg/media/`、`/donate/media/`、`/api/yearbook/2026/media/`、`/api/yearbook/2026/exports/` 均要求凭证。年度媒体与下载必须由同源鉴权请求获取，不跟随重定向。
- **时间格式**：`YYYY-MM-DD HH:MM:SS`（部分展示场景截断到 `YYYY-MM-DD HH:MM`）。
- **契约演进**：默认只做 additive 变更（加字段/加端点）；破坏性变更会 minor bump 并在 CHANGELOG 显著标注，旧形态至少保留一个版本。

## 端点目录

认证列：必须 = 需 Bearer；可选 = 匿名可访问但登录后有个性化数据；机器 = 独立事件令牌。

### 认证与导航

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| POST | `/api/auth/login` | 无 | 密钥换取会话信息 |
| GET | `/api/auth/me` | 必须 | 当前用户昵称/头像 |
| GET | `/api/nav` | 必须 | 导航卡片数组 `[{name, desc, url?, badge?, span?, links?[{label, url?, copy?}]}]`（主页网格 + 侧边栏数据源） |

### 年度回顾（`yearbook`，2026 届仅电脑和手机浏览器）

`GET /yearbook/2026` 返回页面结构，无内嵌年度数据。普通站默认关闭、不扫描年报目录；`yearbook.online: true` 且 `paths.yearbook` 下明确启用已核验的格式 3 整本包时才开放。`yearbook.group_id` 只校验来源群。正式开放后所有已登录社区用户均可阅读共同内容，不查名单、群籍或活跃度。另有部署前直链测试：`online: false` 时仅 `yearbook.test_user` 对应的已登录账号可访问已启用的整本包，其他登录账号 404。个人报告、个人挑战、本人纪念品及改删操作只按当前会话定位，昵称相同不共享身份。导航分区不变，首页仅在 `/edition` 有有效版次且响应头 `X-Yearbook-Entry: 1` 时显示专题入口。单账号测试不下发该头；它不参与授权。

下表路径相对 **`/api/yearbook/2026`**。普通启动导出全部 15 个具名 JSON 操作；页面、图片及下载不进入 OpenAPI。时间戳为 UTC 毫秒，统计日为北京时间 `YYYY-MM-DD`。成功响应均含 `revision`，是整本发布版次，切号不换版。版次、片段、详情和资源标识均为 32 位小写十六进制串。

| 方法与相对路径 | operationId → 模型 | 请求与结果 |
|---|---|---|
| `GET /edition` | `yearbookEdition` → `Edition` | `name, cutoff_ms, chapters, notice`；仅轻量目录、官方及收藏版修订通知，不预取正文。 |
| `GET /chapters/{chapter}` | `yearbookChapter` → `Chapter` | 按目录键取标题、结论和内容块。00 封面直接翻到 02 目录；旧版 01 不再列出，请求返回 404。00、02、A01–04、A07、A08、A10、A11、C01–05、E01 为共同正文，C02 追加本人的使用记录；B01–14 从本人报告取。D00、E02、T07 为功能入口，使用对应接口。 |
| `GET /entries/{entry}` | `yearbookEntry` → `Chapter` | 仅当前可见词条（T04）或藏品（T05）的详情、趋势与获准动作。 |
| `GET /museum` | `yearbookMuseum` → `MuseumPage` | `hall` 匹配完整馆名标签，`q` 包含于藏品标题；`sort=uses`（默认）、`people`、`days`、`span` 分别按发送次数、人数、使用天数、首末跨度降序，同分保持原序。筛选后分页，`page_size` 默认 24。 |
| `GET /me` | `yearbookMe` → `Personal` | `nickname, avatar, titles, templates, pages`；`titles` 为当前登录人实际佩戴的称号名（按槽位顺序，未佩戴为 `[]`），B10 的 `moments` 现场按时间排序、`key` 为两位月份；固定 B01–14 顺序，每页为同版 `Chapter`。无个人记录使用明确标注的群体视角；未入选回放者仍可有报告。`?user_id=…` 等指定账号参数 → 422。 |
| `GET /stats` | `yearbookStats` → `YearbookStats` | `cutoff_ms` 与按日期升序的日统计分页，保留 `page_size` 默认 31、范围 1–100。`YearbookDay {day, partial, has_gap, messages, speakers, clips}`，仅获准片段有 `YearbookLink {id, label}`。 |
| `GET /replays/{clip}` | `yearbookReplay` → `YearbookReplay` | `id, highlights, messages`，无向外分页。`YearbookMessage {id, ms, nickname, avatar, is_me, break_before, parts}`，服务端按会话计算 `is_me`；无匹配者全为假。 |
| `POST /challenges` | `yearbookChallenge` → `ChallengeTurn` | `revision, kind, mode, size, difficulty`；`kind` 为 D00（综合）或 D01–05，`mode` 为 `fixed` 或 `random`，`size` 为 5/10/20，`difficulty` 为 `normal` 或 `hard`（仅 D00/D03 可选困难，作用于猜月份）。D05 仅用本人依据。 |
| `GET /challenges/current` | `yearbookCurrent` → `ChallengeCurrent` | `available` 为可用题量；`current` 仅本人未完成局，无进度时为 null。`reviews` 仅当局已答复盘，不取历史成绩。 |
| `DELETE /challenges/current` | `yearbookDiscard` → `ChallengeDiscarded` | `revision, game`；确认后放弃预期对局。 |
| `POST /challenges/answer` | `yearbookAnswer` → `ChallengeResult` | `revision, game, step, choice`；`step` 从 0 开始，`choice` 传当步选项键。逐题揭晓；有未答题会被该片段或重叠片段揭示时，暂不返回该回放。末答清进度，随响应交付 `score_png_base64` 和按题序的 `review_clips`（无许可的题为 `""`；非末答整列为 `[]`）。断线先查进度，不盲重发；不保留历史成绩单。 |
| `GET /wall` | `yearbookWall` → `WallPage` | 留言按发表顺序分页，`page_size` 默认 12。另含署名预览 `signature`、本人项 `mine`（可为 null）、`sealed`。公开项不含账号、修改版本或他人的离线选择。 |
| `PUT /wall/me` | `yearbookPutWall` → `WallResult` | `revision, expected, text, image_action, image_base64, offline_consent`；每人一条。新建 `expected` 为空串，修改传 `mine.version`。正文 1–1,000 字；`keep/remove/replace` 仅替换时传一张静态 JPEG/PNG/WebP 的 Base64（≤5 MiB、≤1,600 万像素）。离线收录默认 false，改正文或图后须重新选择。 |
| `DELETE /wall/me` | `yearbookDeleteWall` → `WallResult` | `revision, expected`；仅删除本人当前版本。封存后禁止新增、修改和删除。 |
| `GET /souvenirs` | `yearbookSouvenirs` → `Souvenirs` | `notice, items`；仅可取作品、本人名片选项与受保护下载地址。名片 `titles` 与 `/me` 同义，不是候选项。群体收藏版在另行封存、制作并发布后才可取。 |

**正文与链接**：`Chapter {revision, key, title, lead, note, blocks}`，`Block {key, title, note, items}`，`Item {label, key, value, note, values, tags, image, thumb, clip, entry, export_url}`。`value` 为字符串，`values` 为数字或 null 的数组，馆藏前四项对应上述四种排序。缺省文本和链接为 `""`，数组为 `[]`。`clip` 与 `entry` 仅供打开同版片段、详情；只在 `export_url` 非空时提供单张保存。回放沿用 `YearbookPart {kind, text, target, thumb, media, animated}`，`kind` 限 `text/at/face/reply/image/missing`；回复与精彩点只指向本段可见消息。回放头像、文本、目标和图址可为 null；`missing` 仅表示历史缺图，不带地址。

- **分页与版次**：偏移分页含 `items, total, page, page_size`，`page` 从 1 开始，越界为空页，除 `/stats` 外 `page_size` 范围 1–50。目录、章节、详情、博物馆、本人报告和纪念品支持可选查询参数 `revision`，不匹配返回 409；写入用 JSON 对象传预期版次，含 DELETE。仅接受同源请求，浏览器 cookie 写入核对 Origin，`Content-Type: application/json`，请求体 ≤8 MiB，拒绝重复字段。冲突后重新拉取，由本人决定，不自动覆盖。
- **媒体与下载**：`GET /media/{asset}` 逐次核对当前版、可读内容关联与文件摘要，返回完整图片（PNG、JPEG、GIF、WebP、BMP）。`GET /exports/{asset}` 只使用服务端给出的地址；名片只接受 `template, fields`，字段键逗号分隔，隐藏全部传 `fields=`。服务端按会话重读本人佩戴称号，不可提交 `title`、数字或账号。站内可见不代表可保存。群体 PDF/HTML 仅提供当前发布版，停供不追回已保存的文件。
- **失效**：页面、JSON、媒体及下载都校验社区登录，显式 Bearer 优先于根域 cookie。`Cache-Control: private, no-store`，条件请求或 Range 不跳过授权。未登录页面 302 去登录，接口/媒体/下载 401；拒绝操作 403，未启用、停供、不可见或旧对象 404，状态冲突 409，过大 413，参数非法 422，核验故障 503。错误只含安全字符串 `detail`，不可用不等于注销。重新进入、后台恢复或切号先隐藏旧内容，再按当前会话取数；换版丢弃旧页和旧链接。
- **合成验收**：`python test/scripts/yearbook_online_fixture.py` 启动独立回环演练，按打印提示用临时密钥切号、切版和停供。格式 2 旧包仅在显式本机实例验收页面、日统计、回放和图片：运行 `python test/scripts/yearbook_fixture.py`，另一终端设置输出的临时 `BOTERO_CONFIG` 后运行 `python -m webapp --yearbook-preview --host 127.0.0.1`。该实例不反代，拒绝非回环、异常 Host、代理头及非同源请求；除年度路径外仅接受登录页、登录及会话 API、站点图标、`/static/`、`/shared/`、`/api/nav`、`/openapi.json`。分别用 `login.key`、`other.key`、`reader.key` 核对同名作者和无发言者的本人方向。向临时 `control.txt` 每次写一条命令：`a`/`b` 切版，`suspend`/`restore` 停供与恢复，`fault`/`recover` 模拟控制错误与恢复，`stop` 结束。单独验证仅原图 401 时关闭回环实例，保留夹具和临时配置，改用 `python test/scripts/yearbook_fixture.py serve`。

### 时间线（`timeline`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/timeline` | 必须 | 信息流（游标式）：`?cursor&page_size` → `{events, users, next_cursor}`；服务端已解析昵称/头像与 `{id:QQ}` 占位符；打卡事件按作者隐私设置做 hidden/blur/text 处理（`data.images` 改写/清空，附 `images_hidden`；本人可见附 `self_only`），每条打卡事件另带与查看者无关的 `checkin_state`（`show|blur|text|hidden`，作者设置原值；非打卡事件无此键） |
| GET | `/api/timeline/poll` | 必须 | 轻量轮询：`?after=<seq>` → `{count}`（比 after 新且未读的可见事件数） |
| GET | `/api/timeline/new` | 必须 | 拉新：`?after&page_size` → `{events, users, next_after}`（最老一批在前转成新→旧；循环用 next_after） |
| POST | `/api/timeline/read` | 必须 | 逐卡已读回执 body `{event_ids: [...]}` → `{ok, remaining}` |
| POST | `/api/timeline/events` | 机器 | 事件上报（bot 专用；幂等，协议见 specs/timeline-protocol.md） |
| DELETE | `/api/timeline/events/{event_id}` / `.../by-key?source&key` | 机器 | 事件撤回 |

事件对象：`{seq, id, source, received_at, actor{id,qq,display_name,avatar_url}, target{type,url}?, title, description?, data?, unread}`。

### 打卡画廊（`gallery`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/users` | 必须 | 有打卡记录的用户列表（含昵称） |
| GET | `/api/checkins` | 必须 | 打卡图片墙（偏移分页）；过滤 `user_id`/`year`/`only_with_file`；条目含 `thumbnail_url`/`image_url`（相对路径）与 `has_file`。按查看者应用作者打卡显示设置（每条记录都下发）：作者本人与 `show` 态给原图、`blur` 态两支 URL 均为 `/thumb/…?blur=1`、`text`/`hidden` 态两支 URL 为空字符串（客户端渲染占位卡，`total` 计入） |
| GET | `/thumb/{user_id}/{filename}`、`/media/{user_id}/{filename}` | 必须 | 缩略图 / 原图（二进制） |

### 个人中心（`profile`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/me/profile` | 必须 | 年度聚合：积分、连续打卡（`streaks{longest_daily,current_daily,longest_weekly,current_weekly}`）、热力图 `heatmap[{date,count,level,is_remedy}]`、称号列表（含解锁进度） |
| GET | `/api/me/day?date=` | 必须 | 某日结算记录 |
| GET | `/api/me/checkins` | 必须 | 本人打卡历史（偏移分页，`page_size` 固定 24） |
| GET | `/api/me/checkin/status` | 必须 | 本周打卡状态（张数/首图标记/连续/上限） |
| POST | `/api/me/checkin` | 必须 | 网页打卡（multipart `files`，与 QQ 打卡同账本同结算）→ 含加成明细、解锁称号、汇总文案 |
| GET | `/api/me/avatar.png` | 必须 | 头像 PNG（二进制） |
| GET | `/api/me/shop` | 必须 | 积分商店货架（含库存/已拥有/可购标记） |
| POST | `/api/me/shop/redeem` | 必须 | 兑换商品 body `{product_id}` |
| GET | `/api/me/redeem/history` | 必须 | 兑换码历史 |
| POST | `/api/me/redeem` | 必须 | 使用兑换码 body `{code}`（大小写不敏感） |
| GET | `/api/me/titles/settings` | 必须 | 称号佩戴设置（equipped/unlocked/display_prefix） |
| PUT | `/api/me/titles/equipped` | 必须 | 整体设置佩戴 body `{title_ids}`（上限见 max_equipped） |
| POST | `/api/me/titles/equip`、DELETE `/api/me/titles/equip/{title_id}`、DELETE `/api/me/titles/equipped` | 必须 | 佩戴/卸下/清空 |
| GET/PUT | `/api/me/settings` | 必须 | 个人设置（privacy、email 绑定态） |
| POST | `/api/me/email/code` / `bind` / `unbind` | 必须 | 邮箱验证码流程（purpose=bind/unbind；服务未配置 503） |

### 议事厅（`forum`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/forum/posts` | 必须 | 帖子列表（游标式）；过滤 `tag`/`type=post|announce|poll` |
| POST | `/api/forum/posts` | 必须 | 发帖（长文/公告/投票帖；公告每人每日 1 条 429；正文为 Tiptap JSON 字符串） |
| GET | `/api/forum/posts/{id}` | 必须 | 帖子详情（投票帖附 `polls[].options[].count` 与本人 `my_vote`；每次 GET 浏览数 +1） |
| PATCH | `/api/forum/posts/{id}` | 必须 | 编辑自己的帖子（tags：null=不动 []=清空） |
| DELETE | `/api/forum/posts/{id}` | 必须 | 删自己的帖子 |
| GET | `/api/forum/posts/{id}/comments` | 必须 | 评论两级线程（游标式，含 total；回复条目附 reply_to_*） |
| POST | `/api/forum/posts/{id}/comments` | 必须 | 评论/回复 body `{body_text, parent_id?}` |
| PATCH | `/api/forum/comments/{id}`、DELETE 同路径 | 必须 | 编辑/删除自己的评论 |
| POST | `/api/forum/posts/{id}/vote` | 必须 | 投票 body `{poll_id, option_ids}`（重复 409、截止 422） |
| POST | `/api/forum/posts/{id}/close` | 必须 | 作者提前关闭投票 |
| GET | `/api/forum/tags`、POST 同路径 | 必须/必须 | tag 云（含帖子数）/ 新建 tag |
| POST | `/api/forum/images` | 必须 | 正文图片上传（multipart）→ `{url: "/forum/media/<uuid>"}` |
| GET | `/forum/media/{filename}` | 必须 | 帖子图片（二进制） |

### 留言簿（`guestbook`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/guestbook` | 可选 | 留言列表（偏移分页，按赞数排；登录后附 `liked`） |
| POST | `/api/guestbook` | 必须 | 留言 body `{content}` |
| POST | `/api/guestbook/{entry_id}/like` | 必须 | 点赞（不能赞自己） |

### 工具箱（`tools`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/tools` | 可选 | 全量链接卡片（无分页）；每项含 `tags`（tag 名数组）；过滤 `q`/`tag`，排序 `sort=time|hot`、`order=asc|desc` |
| GET | `/api/tools/icon?domain=` | 可选 | 站点图标（二进制；无图标 404，负缓存 7 天） |
| GET | `/api/tools/tags` | 可选 | tag 及计数 |
| POST | `/api/tools` | 必须 | 提交链接 body `{title, description, url, tags}` |
| POST | `/api/tools/{id}/click` | 可选 | 点击计数 → `{clicks}` |
| PUT | `/api/tools/{id}`、DELETE 同路径 | 必须 | 修改/删除自己提交的链接 |

### 活动（`activities`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/activities` | 必须 | 全部活动（进行中在前，附成员概要；归档项只有计数） |
| POST | `/api/activities` | 必须 | 创建（relay 接龙 / match 匹配 / collect 征集；match/collect 必带截止；每群唯一进行中）→ 含 `announce` 群公告文案 |
| GET | `/api/activities/{id}` | 必须 | 详情（成员链序、`eta_deadline` 接龙预计截止；**进行中他人 content/images 剥离**，归档后公开） |
| PATCH | `/api/activities/{id}` | 必须 | 创建人/超管编辑（状态限可编辑字段） |
| GET | `/api/activities/{id}/announce` | 必须 | 群公告文案（创建人/超管） |
| POST | `/api/activities/{id}/join` | 必须 | 报名（open 期；重复 409） |
| POST | `/api/activities/{id}/start` | 必须 | 请求开始（写报名截止=now，bot 心跳 ≤60s 内生效并通知） |
| POST | `/api/activities/{id}/finish` | 必须 | 请求提前结束（同上，未交者记 missed） |
| POST | `/api/activities/{id}/cancel` | 必须 | 取消（仅 open） |
| GET | `/api/activities/{id}/me` | 必须 | 我的参团状态与可提交判定（`can_submit`/`block_reason`/`block_text`） |
| POST | `/api/activities/{id}/submit` | 必须 | 增量提交作品（multipart：`content` 覆盖文本、`files` 追加、`removed` 删图） |
| GET | `/api/me/activities` | 必须 | 我参加过的活动 |
| GET | `/archive/{id}/media/{filename}` | 必须 | 活动作品（二进制） |

### 日程（`alarms`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/me/alarms` | 必须 | 本人闹钟列表（私聊 + 本群群闹钟） |
| POST | `/api/me/alarms` | 必须 | 创建 body `{content, schedule_type(once_date|once_relative|once_today|daily|interval_days|weekly|monthly|yearly), date?, time?, 年/月/日/时/分?, interval_days?, weekday?, month?, day?, scope(private|group)}` |
| PUT | `/api/me/alarms/{id}` | 必须 | 修改（同 body） |
| DELETE | `/api/me/alarms/{id}` | 必须 | 取消 |
| GET | `/api/me/calendar?month=YYYY-MM` | 必须 | 按月展开 `days{日期: [{time, content, is_mine, scope, is_recurring, recur_desc, creator_name}]}`（服务端权威展开） |

### 跑团（`trpg`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/me/characters` | 必须 | 我的角色卡列表 + current_id |
| POST | `/api/me/characters` | 必须 | 建卡（COC/DND 整卡数据，rules=dnd5e|coc7th） |
| GET/PUT/DELETE | `/api/me/characters/{id}` | 必须 | 查看/整卡保存/删除 |
| POST/DELETE | `/api/me/characters/{id}/age-adjust` | 必须 | COC 年龄调整（写前校验并同步派生值） |
| POST | `/api/me/characters/{id}/levelup` | 必须 | DND 升级向导结算 |
| POST | `/api/me/characters/{id}/activate` | 必须 | 设为当前卡 |
| GET | `/api/characters/{user_id}/{char_id}` | 必须 | 他人角色卡（对方未公开 403） |
| GET | `/api/trpg/coc/options` | 必须 | 建卡数据源：技能基础值/职业模板/武器库/币种/资产项/年龄段等 |
| GET | `/api/trpg/coc/skill-notes` | 必须 | 技能说明索引 |
| GET | `/api/trpg/coc/asset-reference?currency&credit&level` | 必须 | 资产参考值 |
| GET | `/api/trpg/rules` | 必须 | DND 5E 规则数据（属性/技能/购点表/升级阈值等） |
| GET | `/api/trpg/records?mine=` | 必须 | 跑团记录列表（附 is_mine/my_role） |
| GET | `/api/trpg/records/{group_id}/{start_dir}?from=&reveal=` | 必须 | 记录回放（增量 `from` 索引不漂移；`reveal` 揭示暗骰需 DM/超管语义由前端控制传参） |
| GET | `/api/trpg/parties` | 必须 | 准备中的团（名单/DM/角色卡入口，附 is_dm/can_audit） |
| GET | `/api/trpg/party/{group_id}/card/{user_id}` | 必须 | 准备名单角色卡（本人/本群 DM 可看，他人按隐私设置） |
| DELETE | `/api/trpg/party/{group_id}` | 必须 | 清除残留准备数据（DM/超管） |
| GET | `/trpg/media/{group_id}/{start_dir}/{filename}` | 必须 | 记录图片（二进制） |

### 直播（`live`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/live/streams` | 必须 | `{"flv": url, "hls": url|null}`（桌面可播 FLV；移动端建议 HLS，null 时回落/隐藏） |
| GET | `/api/live/status` | 否 | 在线状态（服务端探测流） |
| POST | `/api/live/heartbeat` | 可选 | 观众在场心跳 body `{client_id}`（≥10s 间隔，75s 过期） |
| GET | `/api/live/viewers` | 否 | 当前观众列表 |

### 周报与赞赏

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/weekly` | 必须 | 周报期目列表 |
| GET | `/api/weekly/{week_key}` | 必须 | 周报正文（数据结构随内容演进，客户端宽松解析） |
| GET | `/api/donate/images` | 必须 | 赞赏码图片名列表 |
| GET | `/donate/media/{filename}` | 必须 | 赞赏码图片（二进制） |

### App 更新（`appversion`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/api/app/version` | 必须 | App 内更新清单：`{version, version_code, apk_url, sha256, size, notes, min_supported_version_code, published_at}`。`version_code` 为单调递增整数（客户端据此比较）；`version_code < min_supported_version_code` 时客户端强制更新；`sha256` 为 64 位小写 hex。APK 托管在外部对象存储，`apk_url` 是外部直链，本服务不托管、不代理二进制。**未配置**（`config.yaml` 无 `app_update` 段或 `apk_url` 为空）返回 **404**，客户端静默跳过；配置非法返回 500 且 `detail` 指明字段。发布流程见 `docs/app-release.md` |

## 客户端接入清单（Flutter）

1. 登录页：用户粘贴图库密钥 → `POST /api/auth/login` → 持久化 token（secure storage）。
2. openapi_generator + dio 按 openapi.json 快照生成客户端；全局给 dio 加 Bearer 拦截器（豁免路径除外）。
3. 媒体加载统一走「Base URL + 相对路径 + Authorization 头」。
4. 错误处理只看状态码；`detail` 原样展示。
