# 部署与运维

> 部署方式、API 速查、外部 API、版本历史

---

## 部署

### 2026 年报 R1

按[部署手册](../docs/yearbook-deployment.md)上传原内容包，运行 `python scripts/deploy_yearbook.py`。快捷部署后，所有社区登录用户可从首页「时间线」下的「年度总结」或原直链进入。已快捷启用 R1 的站点更新至 2.12.0 并重启 Web 即显示横幅，无需重装。仅上传文件或更新代码不会启用未开放的年报；单账号测试、停供时不显示横幅。若反代使年报能读却无法留言、答题，按[公开来源设置](../docs/yearbook-deployment.md#反向代理下的留言和挑战)配置 `yearbook.public_origin` 并重启 Web，不重复安装 R1。

### 裸机 Python 部署

```bash
python main.py
```

依赖清单见根目录 `requirements.txt`（`pip install -r requirements.txt`）：核心 `websocket-client` `requests` `Pillow` `PyYAML`（读 `config.yaml`），可选 `jieba`（周报热词）、`psutil`（系统监控）、`GitPython`（更新）、`openai`（LLM，已弃用）。

### Web 应用部署

```bash
python -m webapp
```

> 登录密钥盐在项目根 `config.yaml` 的 `auth.salt`（bot 与 webapp 共读同一文件，无需手动 export）。换盐：改 `auth.salt`，并把旧盐追加到 `auth.old_salts` 列表，旧密钥继续有效。

单进程承载时间线社区主页（`/`，timeline 模块页面，登录可见）与 10 个功能分区（`/gallery` `/guestbook` `/profile` `/trpg` `/profile/schedule` `/activities` `/live` `/forum` `/tools` `/weekly`）+ 独立登录页 `/login`，Caddy 全量反代 8765，单一根域按路径路由。直播间：播放 `live.littlero.tech/live/livestream.flv`（SRS，Caddy 反代 + CORS），`/api/live/status` 用数据流探测判在线（方案 A，URL 经 `config.yaml` `live.flv_url` 覆盖）。完整部署见 `docs/web-apps-deployment.md`。

### 全站登录门控（1.18.0 起）

`webapp/app.py` 的 `login_guard` 中间件对全部路由做登录检查：

- **白名单**（无需登录）：`/login`、`/api/auth/login`、`/static/*`、`/shared/*`、`/api/timeline/events*`（bot 事件上报走独立事件令牌自鉴权）
- **未登录访问**：页面（含 `/`）302 → `/login?next=…`（`next` 仅接受站内相对路径，防开放重定向，登录后跳回）；API 与图片媒体（`/api/` `/thumb/` `/media/` `/forum/media/` `/archive/` 前缀）返回 401
- **凭证双通道**：`Authorization: Bearer <key>` 头 或 根域 cookie `botero_key` 任一即可（页面导航带不了 header，cookie 是页面门控凭据；`core/web/auth_deps.py` 的依赖注入同样 cookie 兜底）
- **登录页**：`/login`（报纸风独立页，`login.html`/`login.js`）；cookie 丢失但会话仍有效时自动跳回（会话自愈）
- **退出**：各页用户卡片旁「退出」按钮，客户端清会话回登录页；`/shared/auth.js` 全局拦截同源 fetch 401，失效自动清会话跳 `/login`

周报相关配置在 `config.yaml`：`paths.message_log_db`（默认 `server_data/message_log.db`）、`weekly.web_base_url`（默认 `https://littlero.tech`，周报通知与活动公告等站内链接前缀）、`weekly.notify`（周报出版通知，默认开启，群消息 + 时间线事件同开同关；置 `false` 关闭）。

> **称号定义变更后需重启 webapp：** `plugins/title/defs.py` 由 `core/title_defs.py` 在**进程导入时快照加载**一次（`TITLE_DEFS: dict = _load()`），网页端个人主页的称号目录（含总数与进度条）读该快照。新增/修改/删除称号后必须 `sudo systemctl restart botero-web`（或 `./scripts/botero-services.sh restart`），否则页面停留在旧称号列表（新解锁的称号也不显示）。

### 监控面板（bot 内置）

bot 启动时自动在 `panel.host:panel.port`（默认 `0.0.0.0:8790`，局域网）开启管理面板：
浏览器访问 `http://<bot 机器 IP>:8790/`，粘贴超级用户的图库密钥（私聊机器人 `/图库密钥`）登录。
功能：按群/私聊查看与修改插件启停（即时生效）；编辑 `config.yaml`（校验/备份/原子写，保存后重启 bot 生效）。
面板端口被占用时仅记录告警，不影响 bot 运行。

## 备份机制

- 打卡时即时下载: `/打卡` 时图片即落盘 `server_data/record_images/<user_id>/`（时间线事件引用的 /thumb/ URL 立即可用）
- 每天 08:00 自动备份兜底: 扫描全部打卡记录，缺失图片补下载（已存在自动跳过）
- 手动备份: 群内发 `/数据备份`

## 更新流程

超级用户发 `/更新` → `git pull` → 有新 commit 则 `os.execv()` 重启进程

## 新闻订阅：微博访问检查

`news` 的2号源是「明日方舟官方微博」（6279793937），1号FF14保持不变。1.60.1起使用同步Playwright+Chromium正常打开手机主页，读取页面自然加载的首页微博；不再用requests直接访问API或翻页。安装与Ubuntu排查见 [微博浏览器部署说明](../docs/weibo-browser-deployment.md)。

以机器人服务账户、同一Python环境执行只读检查（不加载配置、不写数据库、不发送QQ）：

```bash
python plugins/news/weibo_browser.py
```

成功打印账号、条数和部分微博ID/时间。缺依赖、浏览器缺失、超时或登录限制均非零退出。正常访客脚本可使用本轮临时会话，但不导入或保存登录Cookie，不绕过验证码。

仅首页，容量不固定；消息发布过快或停机过久可能漏掉首页之外内容。48小时只是推送年龄过滤，不是抓取覆盖保证。首次成功抓取只记基线；摘要最多1000字、首图/封面及原文链接，不拉全文或视频。失败保留游标、FF14不受影响。本机Windows已实测，Ubuntu访问、图片及真实QQ群投递仍需部署验证。

## WebSocket 重连

断开后等 5 秒自动重连，`script_start_time` 更新。

---

## API 调用速查

### 发送消息

```python
self.api.send_msg(text("..."), at(uid), image(file))
self.api.send_group_msg(*segments)
self.api.send_private_msg(*segments)
self.api.send_forward_msg([segments_list])
```

**send_msg 自动路由:**
```python
self.api.send_msg(text("回复"))
# group_id != None → 发群聊
# 只有 user_id    → 发私聊
# 两者皆无        → fallback 到 DEFAULT_GROUP_ID
```

**标题自动注入:** `send_msg()` 内部自动在 `@` 段前注入用户装备称号，格式 `「称号1·称号2·称号3」@用户`。**插件严禁手动构造称号前缀。**

### 获取信息

```python
self.api.get_group_member_info(user_id)     # 群成员信息
self.api.get_image(file_id)                 # 图片本地路径
self.api.get_image_url(file_id)             # 图片 URL
self.api.get_qq_avatar(user_id)             # 头像 URL
self.api.get_msg(message_id)                # 消息详情
```

### 消息操作

```python
self.api.delete_msg(message_id)             # 撤回消息
self.api.set_essence_msg(message_id)        # 加精
self.api.delete_essence_msg(message_id)     # 取消加精
```

### 群管理

```python
self.api.set_group_special_title(gid, uid, title)  # 设群头衔
self.api.get_group_album_list(gid)                  # 群相册
```

### 好友

```python
self.api.set_friend_add_request(flag, approve=True)
```

### 底层

```python
self.api.call_api("action_name", {params})  # 原始 API，30s 超时
```

### CQ 消息段构造器 (`core/cq.py`)

```python
text("文本")          # {"type": "text", "data": {"text": "文本"}}
image("file:///...")  # {"type": "image", "data": {"file": "..."}}
at(qq_number)         # {"type": "at", "data": {"qq": qq_number}}
at_all()              # {"type": "at", "data": {"qq": "all"}}
reply(msg_id)         # {"type": "reply", "data": {"id": str(msg_id)}}
forward(messages)     # [{"type": "node", "data": {"content": [...]}}]
```

### API 返回值检查

失败哨兵值:
- 整数方法 → `0`
- 布尔方法 → `False`
- 字符串方法 → `""`
- 字典方法 → `{}`
- `call_api` 超时 → `{}`

---

## 外部 API 清单

| API | URL | 用途 |
|-----|-----|------|
| OneBot WS | `ws://127.0.0.1:3001` | QQ 消息收发 |
| cloud-mail | `<mail.url 配置>` | 自建邮箱系统发信（`core/mail_client.py`，可选 mail 节启用） |
| FF14 新闻 | `https://cqnews.web.sdo.com/api/news/newsList` | 新闻拉取 |
| picsum.photos | `https://picsum.photos/512` | 随机参考图 |
| DeepSeek (弃用) | `https://api.deepseek.com` | LLM 对话 |
| SiliconFlow (弃用) | `https://api.siliconflow.cn` | 嵌入向量 |

---

## 版本历史

> 当前版本与完整变更见 [`CHANGELOG.md`](../CHANGELOG.md)（版本号单一来源 `core/config.py::BOTERO_VERSION`）。

| 版本 | 内容 |
|------|------|
| 1.0 | 打卡、打卡查询、历史图查询、板油查询 |
| 1.1 | 撤回打卡、服务器状态、免 @ 打卡 |
| 1.2 | 年度/月度热力图、指令重启更新 |
| 1.3 | 周一到周一八点、自动同意好友 |
| 1.4 | 全量打卡图合并转发、数据迁移 |
| 1.5 | 补卡功能 |
| 1.6 | 积分兑换系统 |
| 1.7 | 定时插件系统、修复丢失图片 |
| 1.8 | 单日补卡、更多积分消费、称号系统 |
| 1.9 | 社区时间线、议事厅、兑换码、Web 单进程收敛 |
| 1.10 – 1.12 | 工具箱模块、议事厅正文图片、全站零依赖动效层、时间线报头动效 |
| 1.13 | 议事厅帖子编辑/删除、悬空 tag 清理、富文本渲染修复 |
| 1.14 | 小埃周报（message_logger + weekly 模块）、抽奖流水 |
| 1.15 | 议事厅投票单选/多选 + 多子投票 |
| 1.16 | 时间线实时轮询 + 逐卡未读已读（读状态 API） |
| 1.17 | 时间线/议事厅图片灯箱 |
| 1.18 | 全站登录门控、独立登录页、登录态双通道 |
| 1.19 – 1.20 | 未读高亮渐变褪回、称号文案调整、议事厅评论两级嵌套回复链/编辑/软删 |

> 后续方向见 `roadmap.md`（2.0 计划：时间线事件治理、外部系统绑定、议事厅/时间线/工具箱迭代、webapp 工程化）。
