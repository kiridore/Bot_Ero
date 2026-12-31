# BotEro 快速参考

> 配置文件、代码内常量、路径、完整指令表

---

## 项目身份

- **Bot QQ / 昵称 / 超管 / 默认群 / WS 地址等全部部署值**：项目根 `config.yaml`（gitignore；模板 `config.example.yaml`），代码零硬编码
- **语言：** Python 3（纯同步、多线程）
- **数据库：** SQLite 3 (`data.db`)
- **入口：** `python main.py`

## 配置文件 `config.yaml`

`core/config.py` 在 import 时经 `yaml.safe_load` 加载（文件不存在或必填项缺失 → 启动即退出并提示 `cp config.example.yaml config.yaml`）；必填集按 `bot.edition` 分侧（community 仅 bot 基础项 + `auth.salt`）；环境变量 `BOTERO_CONFIG` 仅用于定位配置文件本身（测试/多环境用）。修改后需重启对应进程生效。

| 节 | 键 | 必填 | 默认/说明 |
|----|----|------|----------|
| `bot` | `edition` | ❌ | 部署形态 `private`（缺省）/`community`；差异约束见 `specs/conventions.md` §双形态接缝 |
| | `qq` | ✅ | Bot QQ（**必须加引号保持 str**） |
| | `nickname` | ✅ | 机器人昵称 |
| | `super_users` | ✅ | 超管 QQ 列表（list[int]） |
| | `default_group` | 私有✅ | 默认群号（同时供 webapp 昵称查询用）；社区形态可省（None）；无群上下文的群发丢弃（社区形态） |
| | `ws_url` / `ws_token` | ✅ | OneBot v11 WS 地址与鉴权 |
| | `llonebot_data_path` / `python_data_path` | ✅ | 双数据路径（API 侧 / Python I/O 侧） |
| | `download_proxy` | ❌ | 图片下载代理，空 = 直连 |
| | `onebot_qq_volume` | ❌ | docker 卷路径，仅容器部署用 |
| | `system_plugins` | ❌ | 系统插件白名单（缺省 = 内置 8 件套）；社区形态裁掉 message_logger/startup_changelog 等 |
| `onebot` | `http_url` / `token` | 私有✅ | OneBot HTTP（拉 QQ 昵称）；社区形态可省 |
| `paths` | `db` 等 | ❌ | 缺省即默认布局（`data.db`、`server_data/*`）；相对路径按项目根解析 |
| `paths` | `yearbook` | ❌ | 默认 `<bot.python_data_path>/yearbook/live`。年报独立私有根（版次、受控资源、留言附件、封存快照、收藏文件），不得指向制作库、输入或公开挂载 |
| `yearbook` | `public_origin` | ❌ | 反代改写主机或协议时填一个 HTTPS 站点根地址；缺省或空串按请求地址校验，错配仅拒绝正式年报写入。[部署与回滚](../docs/yearbook-deployment.md#反向代理下的留言和挑战) |
| `yearbook` | `group_id` | ❌ | 快捷安装从独立核验的 R1 读取，显式填写须与包相符。不查读者群籍。`python -m webapp --yearbook-preview --host 127.0.0.1` 仅供本机验收；正式开放后社区登录即读共同内容；[操作与权限](../specs/yearbook-data.md) |
| `yearbook` | `online` | ❌ | 默认 `false`。快捷部署后所有已登录用户可从 URL 直达，无页面入口。旧手工正式版才使用 `true` 开关显示入口；[部署与停供](../docs/yearbook-deployment.md) |
| `yearbook` | `test_user` | ❌ | 仅旧手工测试版配合显式 `online: false` 指定一个登录账号；执行快捷部署后此键不限制读者。 |
| `webapp` | `host` / `port` | ❌ | `0.0.0.0` / `8765` |
| `auth` | `salt` | ✅ | 登录密钥盐（HMAC；bot 生成与 webapp 验证共用） |
| | `old_salts` | ❌ | 换盐后旧盐列表，旧密钥无感迁移 |
| `timeline` | `url` / `token` | 私有✅ | Event Server 基地址与系统间事件令牌；社区形态可省（留空 = 上报关闭） |
| `weekly` | `web_base_url` / `notify` | ❌ | 站内链接前缀（周报/活动公告） / 出版通知开关 |
| `uploads` | `checkin_max_images` / `checkin_max_bytes` / `forum_image_max_bytes` | ❌ | 上传限制 |
| `thumbs` | `cache_dir` / `max_width` / `max_height` / `jpeg_quality` | ❌ | 缩略图参数 |
| `live` | `flv_url` | ❌ | 直播 FLV 流地址 |
| | `hls_url` | ❌ | 直播 HLS 流地址（2.0.0；空 = 未部署，`/api/live/streams` 返回 `hls: null`；移动端客户端用） |
| `panel` | `host` / `port` | ❌ | bot 内置监控面板（`0.0.0.0` / `8790`，局域网访问，图库密钥超管鉴权） |
| `tools` | `icon_proxy` | ❌ | 图标抓取代理，空 = 直连 |
| `community` | `max_groups` / `cmd_cooldown_seconds` | ❌ | 仅 community 形态生效；缺省 `50` / `3`（private 缺省 `0`=关闭频控） |

## 代码内常量（非配置）

| 常量 | 位置 | 值 |
|------|------|-----|
| 当前版本 | `core/config.py:17` | `BOTERO_VERSION`（单一来源，随 CHANGELOG 同步） |
| API 超时 | `core/api.py:44` | 30 秒 |
| 周边界偏移 | `core/utils.py:14-24` | 8 小时 (08:00) |
| 重连延迟 | `main.py:79` | 5 秒 |
| 系统插件（不可禁用） | `core/context.py:21-30` | `menu`, `group_manager`, `startup_changelog`, `backup`, `update`, `auto_friend`, `welcome`, `message_logger` |
| 插件命名 | `core/context.py:63` | `plugin_key(cls)` = 模块路径二级名（如 `checkin`） |
| 群插件配置表 | `core/db/_base.py:366` | `group_plugin_config(group_id, plugin_name)` — 有行=启用 |
| 私聊配置 group_id | `core/context.py:70` | `0` |
| 最大装备称号数 | `plugins/title/__init__.py:106` | 3 |
| 群头衔最大长度 | `plugins/set_group_title/__init__.py:20` | 10 字符 |
| 年补卡上限 | `plugins/remedy_checkin/__init__.py:14` | 4 次 |
| 周补卡费用 | `plugins/remedy_checkin/__init__.py:47` | 4 积分 |
| 单日补卡费用 | `plugins/remedy_checkin/__init__.py:98` | 2 积分 |

## 常用路径

```
./server_data/                              ← Python 文件 I/O 根目录（默认值，config.yaml 可覆盖）
  record_images/<user_id>/                  ← 打卡图片缓存（按用户分目录）
  personal_records/                         ← 生成档案图片
  thumb_cache/                              ← Web 端缩略图
  trpg_chars/<user_id>/                     ← 角色卡 JSON：meta.json（current_id/order）+ <char_id>.json
  user_settings/<user_id>.json              ← 个人设置 JSON（文件不存在 = 全默认）
  activity_archive/<活动id>/                ← 活动归档：meta.json + 接龙/匹配 markdown + imgs/
  message_log.db                            ← 群消息日志独立库（周报数据源，永久保留）

/app/llonebot/server_data/                  ← OneBot API 调用中使用的路径（config.yaml bot.llonebot_data_path 默认值）
/var/lib/docker/volumes/onebot_qq_volume/   ← Docker 卷（裸机部署时不用）
```

> 全部数据路径可经 `config.yaml` 的 `paths` / `thumbs` 节覆盖。

## 跑团角色卡与个人设置（JSON 存储）

- 角色卡**不再存 SQLite**，改存 `server_data/trpg_chars/<user_id>/`（`meta.json` 记录 `current_id`/`order`，`<char_id>.json` 为单个角色数据）；根目录可用 `config.yaml` `paths.trpg_chars` 覆盖
- 个人设置存 `server_data/user_settings/<user_id>.json`；根目录可用 `config.yaml` `paths.user_settings` 覆盖
- 已约定设置键：`privacy.char_public`（bool，缺省 True）= 是否允许他人查看我的角色卡（网页端 `/profile/settings` 开关，QQ 查看他人卡需已公开）
- 存储层：`core/character_store.py`、`core/user_settings.py`（原子写 tmp+os.replace，每用户进程内锁；bot 与 web 双进程共用）
- 网页车卡：`/trpg`（管理/编辑）、`/trpg/char/{user_id}/{char_id}`（只读查看）

### 角色卡 JSON 键（5E 主卡面）

- 基础：`char_name`/`race`/`class_name`/`background`/`*_score` 六属性/`proficient_skills`/`hp`/`ac`/`notes`；`race`/`class_name` 限官方清单（`/api/trpg/rules` 的 `races`/`classes`），旧自定义文本仅编辑时追加「（自定义）」选项读侧兼容
- 身份：`alignment`（九宫格组合字符串：守序/中立/混乱 × 善良/中立/邪恶，中立×中立=`绝对中立`，非九宫格可写自定义文本）/`xp`（等级派生源，`level` 由 xp 反推、不入盘编辑）；豁免：`saving_profs`（list[str] 属性名）；战斗：`current_hp`/`temp_hp`/`speed`/`death_saves_success`/`death_saves_fail`/`inspiration`（bool）；资源：`equipment`（list[str]）/`other_proficiencies`/`attacks`（list[str]，`名称|加值|伤害`）/`features`；背景：`personality_traits`/`ideals`/`bonds`/`flaws`
- **派生不入盘**，由 `core/trpg/character.py:finalize()` 计算：`level`（`xp>0` 按 `XP_THRESHOLDS` 20 级阈值表反推，`xp<=0` 回退原 level）、`scores`（基础+种族）、`prof_bonus=2+(level-1)//4`、`save_mods`=属性加值+（豁免熟练?熟练加值:0）、`skill_mods`=属性加值+（技能熟练?2:0）、`passive_perception=10+感知加值+(察觉熟练?2:0)`、`initiative`=敏捷加值、`hit_dice={level}d{职业骰}`；仅 `hp`/`ac` 非零时保留否则计算并写回
- 规则接口 `/api/trpg/rules` 另返回 `xp_thresholds`（经验阈值表）与 `alignments`（九宫格双轴）；旧数据提交（创建/更新）时 `xp<=0 且 level>1` 自动迁移 `xp=阈值下限`；属性生成三方式：购点法（27 点、属性 8-15）、4d6k3 掷骰、标准数组 `[15,14,13,12,10,8]`

## 完整指令表

| 指令 | 作用 | 权限 |
|------|------|------|
| `/菜单` | 显示指令菜单 | 任何人 |
| `/打卡 + 图片` | 打卡 | 任何人 |
| `/ALL` | 全量打卡图 | 任何人 |
| `/本周打卡图` | 本周打卡图（私发） | 任何人 |
| `/本周板油` | 本周打卡成员列表 | 任何人 |
| `/档案 [年份]` | 年度热力图档案 | 任何人 |
| `/排名` / `/rank` | 积分排行榜 TOP10 | 任何人 |
| `/抽奖` / `/抽卡` | 消耗积分抽奖 | 任何人 |
| `/一键抽奖` | 连续抽完今日剩余抽奖次数（合并转发结果） | 任何人 |
| `/抽卡消费 [@]` | 查询累计抽卡消费 | 任何人 |
| `/占卜` | 塔罗牌占卜 | 任何人 |
| `.rAdB` | 掷骰子（基础，旧版） | 任何人 |
| `.r [表达式] [原因]` | 万能骰点（空=D100，支持 +-*/() #多轮 d优势/劣势） | 任何人 |
| `.rc [优势|劣势] <属性/表达式> [豁免]` | DND d20 检定（需 DND 规则） | 任何人 |
| `.ra <技能值>` | COC 7th 技能检定（需 COC 规则） | 任何人 |
| `.r b2` / `.r p1` | COC 奖励骰 / 惩罚骰（需 COC 规则） | 任何人 |
| `/trpg/levelup/<编号>` | 网页 DND 升级向导：HP（均值/掷骰）、属性提升（4/8/12/16/19 级）、特性追加 | 本人 |
| `/跑团 成长 [@人]` | COC 幕间成长：结算已标记技能（D100 > 技能值或 >95 → +1D10，可超 100%），清空标记；有技能 ≥90% 时 SAN +2D6 | 本人；DM 可替他人 |
| `.hp <±值\|满> [@人]` | 扣/加当前 HP（未带符号会拒绝；DM 可 @ 他人） | 本人；DM 可改他人 |
| `.san <±值\|满> [@人]` | 扣/加当前 SAN（COC 卡） | 本人；DM 可改他人 |
| `.sc <成功损失>/<失败损失>` | 理智检定，例：`.sc 1/1d6`（COC 卡） | 本人；DM 可改他人 |
| `.rh [表达式] [原因]` | 暗骰（群聊提示，私聊结果） | 任何人 |
| `/跑团` | 查看开团前准备情况（同 `/跑团 名单`） | 任何人 |
| `/跑团 准备` | 登记你的当前角色卡（开团前必做） | 任何人 |
| `/跑团 取消准备` | 撤销准备 | 任何人 |
| `/跑团 名单` | 重新打印准备情况 | 任何人 |
| `/跑团 规则 [规则名]` | 查看当前规则；带参数切换（dnd5e / coc7th） | 仅 DM（超管可代） |
| `/跑团 记录 开始` | 校验通过后开始录制 | 仅 DM（超管可代） |
| `/跑团 记录 强制开始` | 跳过校验直接开始（丢弃未导出的记录） | 任何人 |
| `/跑团 记录 暂停` | 暂停录制（期间对话不入档，网页显示「已暂停」；再发送「记录 开始」继续，不校验准备） | 仅 DM（超管可代） |
| `/跑团 记录 结束` | 结束录制并归档 `record.md` | 仅 DM（超管可代） |
| `/跑团 记录 列表` | 查看已保存的记录列表 | 任何人 |
| `/跑团 记录 #N` | 查看某次记录的概要信息 | 任何人 |
| `.dm` / `.ob` | 把自己标记为本团 DM / 观察者 | 任何人 |
| `/跑团 角色 创建` `/跑团 角色 编辑 …` `/跑团 角色 放弃` | 回复引导至网页端创建/编辑（https://littlero.tech/trpg） | 任何人 |
| `/跑团 角色 查看` | 查看自己的当前角色卡（忽略 @） | 任何人 |
| `/跑团 角色 切换 <编号>` | 切换当前角色 | 任何人 |
| `/跑团 角色 列表` | 列出我的所有角色 | 任何人 |
| `/跑团 角色 删除 <编号>` | 删除角色 | 任何人 |
| `.r 力量` `.r 侦查+10` | 骰子表达式引用角色属性/技能 | 任何人 |
| `/随机参考` | 随机 512x512 图片 | 任何人 |
| `/订阅 [编号]` | 查看消息源及订阅状态；带编号订阅（1号 FF14 国服官网；2号明日方舟官方微博，账号6279793937，浏览器仅取首页） | 群聊任何人 |
| `/退订 编号` | 退订消息源；订阅按账号全局共享，推送仅到默认群 | 群聊任何人 |
| `/商店 [商品id]` | 浏览/兑换商品 | 任何人 |
| `/兑换码 <兑换码>` | 撤回该消息并提示已迁移至网页个人主页「兑换码」页签 | 任何人 |
| `/称号 [子命令]` | 称号管理 | 任何人 |
| `/称号一览` | 查看已解锁称号 | 任何人 |
| `/创建游戏 <类型> [人数]` | 群聊创建游戏房间，类型：卧底（默认6人） | 任何人 |
| `/开始 <房间号>` | 群聊开始游戏 | 任何人 |
| `/加入 <房间号>` | 私聊加入游戏房间 | 任何人 |
| `/离开` | 私聊退出房间（仅等待阶段） | 任何人 |
| `/退出` | 私聊退出房间（游戏中弃权出局） | 任何人 |
| `/状态 [房间号]` | 查看房间信息 | 任何人 |
| `/放弃 <房间号>` | 群聊解散房间 | 房主/超管 |
| `/房间列表` | 群聊查看本群所有活跃房间 | 任何人 |
| `/游戏记录`、`/游戏记录 列表 [页码]` | 私聊查本人参与、群聊查本群，每页10条，只含新系统记录 | 对应范围用户 |
| `/游戏记录 查看 <记录编号>` | 查看有权访问的新记录；正常结束才揭晓，旧房间号查询不兼容 | 对应范围用户 |
| `/活动 创建 接龙 <标题> [描述] [参数]` | 发布接龙（参数：限时/报名截止/截止，如 `限时 2天`、`报名截止 2026-08-10 20:00`） | 任何人 |
| `/活动 创建 匹配 <标题> [描述] [参数]` | 发布匹配（必填 `截止 <时间>`，可选 `报名截止`） | 任何人 |
| `/活动 创建 征集 <标题> [描述] 截止 <时间>` | 发布征集（必填 `截止 <时间>`，可选 `报名截止`；成员各自在截止前提交一次作品，可更新） | 任何人 |
| `/活动 加入 [编号]` / `/活动 退出 [编号]` | 报名 / 退出活动（单群可并行多个活动；省略编号且唯一候选时直选，多个需带编号，编号见 `/活动 状态`） | 任何人 |
| `/活动 开始 [编号]` | 开始活动 | 创建人/超管 |
| `/活动 状态 [编号]` | 查看活动进度（无编号：唯一活动显详情，多个活动列总览） | 任何人 |
| `/活动 结束 [编号]` | 结束活动 | 创建人/超管 |
| `/提交 [活动id]` | （私聊）提交作品（重复提交覆盖前一版） | 活动成员 |
| `/闹钟 ...` | 闹钟管理 | 任何人 |
| `/图库密钥` | Web 图库登录密钥 | 任何人（私聊） |
| `小埃同学` | 召唤 bot | 任何人 |
| `/补卡 YYYY-MM-DD` | 周补卡（4 积分） | 任何人 |
| `/单日补卡 YYYY-MM-DD` | 单日补卡（2 积分） | 任何人 |
| `/周常` | 查看本周任务进度 | 任何人 |
| `/撤回打卡` | 撤回本周打卡 | 任何人 |
| `/群头衔 [文本]` | 设置群头衔 | 任何人 |
| 回复 + `/加精` | 设精华消息 | 群管理员 |
| 回复 + `/删除精华` | 取消精华 | 群管理员 |
| 回复 + `/全体成员` | @全体转发 | 群管理员 |
| 回复 + `/撤回` | 代撤 bot 消息 | 任何人 |
| `/超级补卡 YYYY-MM-DD [uid]` | 免积分补整周 | 群管理员 |
| `/超级单日补卡 YYYY-MM-DD [uid]` | 免积分补单日 | 群管理员 |
| `/发金币 <数量>` | 全员发积分 | 群管理员 |
| `/刷新商店` | 手动刷新商店 | 群管理员 |
| `/数据备份` | 手动备份 | 任何人 |
| `/系统状态` | 服务器状态 | 超级用户 |
| `/更新` | git pull + 重启 | 超级用户 |
| `/插件 <name\|列表> [off] [群号]` | 管理插件：列表/启用/禁用 | 超级用户 |
| `/功能包 <name\|列表> [off] [群号]` | 管理功能包：列表/开启/关闭；群主可自助开启「基础包」「跑团」（仅本群，不能关） | 超级用户；群主受限 |
