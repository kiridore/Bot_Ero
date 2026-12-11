# trpg-session-recording Specification

## Purpose
跑团录制在录制开始即把过程写入磁盘，成为网页可读的结构化数据：每次录制在 `<python_data_path>/trpg_records/<群号>/<开始时间>/` 下落 `meta.json`、`messages.jsonl` 与 `imgs/`；录制结束写入结束时间；导出时由同一份结构化数据生成 `record.md`。机器人自己在录制期间的发言（骰子结果、DM/观察者设置提示）一并入档。进程中途退出的残留录制不自动清理，也不谎报为已结束。

## Requirements

### Requirement: 录制即落盘
开始录制时 SHALL 立即创建记录目录并写入 `meta.json`，此后每收到一条群消息 SHALL 追加一行到 `messages.jsonl`。`meta.json` SHALL 含 `version`（值为 2）、`group_id`、`group_name`、`start`、`end`、`rules`、`roles`、`participants`；`rules` SHALL 取开录时本群生效的规则 id（`/跑团 规则` 的选择，未选择时为 `dnd5e`），录制期间不变。录制期间 `end` SHALL 为 `null`。`messages.jsonl` 每行 SHALL 为带 `time`、`sender_type`、`user_id`、`nickname`、`char_name`、`role`、`segments` 的 JSON 对象。开始录制 MUST 由当前 DM（或超级用户代行）经准入校验后触发，校验细则见 `trpg-party-setup`；校验通过时 `participants` SHALL 由准备名单预置（含 `user_id`、`nickname`、`char_name`、`role`，DM 在首位），`roles` SHALL 取当时的 DM/观察者标记；此后发言只补充名单之外的参与者。

#### Scenario: 开始录制
- **WHEN** DM 在校验通过后发送 `/跑团 记录 开始`
- **THEN** 记录目录被创建，`meta.json` 的 `version` 为 2、`start` 为当前时间、`end` 为 null、`participants` 含准备名单全员

#### Scenario: 名单外的人发言
- **WHEN** 录制进行中，一名未在准备名单内的群成员发言
- **THEN** `messages.jsonl` 追加该消息，`participants` 补充该用户

#### Scenario: 录制中发言
- **WHEN** 录制进行中群成员发送一条文本消息
- **THEN** `messages.jsonl` 追加一行，`sender_type` 为 `user`，`segments` 含该文本

#### Scenario: 规则写入记录
- **WHEN** DM 先把本群规则设为 `coc7th` 再开始录制
- **THEN** `meta.json.rules` 为 `coc7th`，且录制期间骰子按 COC 规则校验

### Requirement: 机器人消息入档
录制期间机器人向群内发送的消息 SHALL 以 `sender_type` 为 `bot` 写入 `messages.jsonl`，包括骰子结果与 `.dm`/`.ob` 角色设置提示。暗骰（`.rh`）的掷骰结果 SHALL 同样入档，并在该行标记 `secret: true`；该结果 MUST NOT 作为普通消息发送到群内（仍按现有行为仅在私聊返回给使用者）。机器人的 QQ 与昵称 SHALL 在首次入档时加入 `participants`。

#### Scenario: 骰子结果入档
- **WHEN** 录制中群成员使用 `.rc 力量` 触发骰子结果
- **THEN** 该骰子结果以 `sender_type: "bot"` 出现在 `messages.jsonl`

#### Scenario: 暗骰入档并标记
- **WHEN** 录制中群成员使用 `.rh d20`
- **THEN** `messages.jsonl` 新增一行带 `secret: true` 的机器人消息，内容为暗骰结果；同步写入的普通机器人消息只有群内可见的「悄悄掷出骰子」提示

### Requirement: 图片即时入档
录制期间收到的图片消息 SHALL 在写入 `messages.jsonl` 前下载到该记录的 `imgs/` 目录，分段 SHALL 记录相对路径 `imgs/img_NNNN.<扩展名>`。下载失败时该分段 SHALL 标记不可用（`unavailable: true`）且不阻断录制，后续消息 SHALL 正常入档。

#### Scenario: 图片下载成功
- **WHEN** 录制中有人发送一张图片
- **THEN** `imgs/` 下出现对应文件，`messages.jsonl` 该分段含其相对路径

#### Scenario: 图片下载失败
- **WHEN** 图片地址解析失败或下载异常
- **THEN** 该分段标记不可用，录制继续，后续文本消息照常入档

### Requirement: 群名记录
录制开始时 SHALL 调用一次 `get_group_info` 取群名写入 `meta.json.group_name`。调用失败或超时时 `group_name` SHALL 写为空串且录制 SHALL 正常开始。

#### Scenario: 取群名失败
- **WHEN** `get_group_info` 返回失败或超时
- **THEN** 录制照常开始，`group_name` 为空串

### Requirement: 结束与归档
结束录制时 SHALL 在 `meta.json` 写入 `end`，并 SHALL 由 `messages.jsonl` 自动生成 `record.md`（标题、开始/结束时间、参与人、逐条消息，保留 DM/观察者前缀、图片引用与 @ 提及），群内回执 SHALL 包含可访问的网页地址 `<web_base_url>/trpg/records/<群号>/<开始时间目录>`。结束录制 SHALL 仅允许当前 DM 或超级用户执行，其他人 MUST 被拒绝且录制继续。本能力 MUST NOT 提供导出指令，MUST NOT 在结束时发送合并转发。`record.md` 生成失败 SHALL NOT 阻断结束流程，但 SHALL 在回执中说明。

#### Scenario: 导出记录
- **WHEN** 一条记录结束后查看记录目录
- **THEN** `record.md` 已由结束流程自动生成，无需任何导出指令

#### Scenario: DM 结束录制
- **WHEN** DM 发送 `/跑团 记录 结束`
- **THEN** `meta.end` 写入当前时间、`record.md` 生成、回执包含网页链接，且不发送合并转发

#### Scenario: 非 DM 结束录制
- **WHEN** 非 DM 且非超级用户发送 `/跑团 记录 结束`
- **THEN** 机器人拒绝并提示只有 DM 才能结束，录制状态保持不变

#### Scenario: 导出指令已移除
- **WHEN** 发送 `/跑团 记录 导出`
- **THEN** 机器人列出记录列表（按未知子命令处理），不会生成任何文件

### Requirement: 记录目录与校验集中管理
记录根路径、开始时间目录名格式与媒体文件名校验 SHALL 由一个共享模块提供（`core/trpg/records.py`），插件与 webapp MUST 共用同一实现，MUST NOT 各自硬编码相对路径；非法群号、非法目录名与非法媒体文件名 SHALL 被拒绝而不是拼进文件系统路径。

#### Scenario: 非法目录名被拒
- **WHEN** 以含 `../` 的字符串作为记录目录名调用记录模块
- **THEN** 抛出 `ValueError`，不产生任何文件访问

### Requirement: 记录保存参团角色卡快照
每条记录 SHALL 在 `meta.participants` 中保存参与者的 `char_id` 与两份角色卡快照：开录时的 `sheet_start` 与结束时的 `sheet_end`。快照 MUST 按卡片规则压缩（不含笔记、装备清单、特性长文本），至少包含属性、HP/AC 或 SAN/MP 等核心数值与技能（COC 为成功率）。录制中途才发言的参与者 SHALL 以首次发言时的卡作为 `sheet_start`。结束时若角色卡已被删除，SHALL 保留 `sheet_start` 并跳过 `sheet_end`；快照失败 MUST NOT 阻断结束流程。

#### Scenario: 开录写入起始快照
- **WHEN** DM 用 `/跑团 记录 开始` 成功开录
- **THEN** `meta.participants` 每个参与者含 `char_id` 与 `sheet_start`（含等级/HP 或 SAN/技能）

#### Scenario: 结束写入终态快照
- **WHEN** 群内发送 `/跑团 记录 结束`
- **THEN** 同一记录每个参与者补上 `sheet_end`，可与 `sheet_start` 对比

#### Scenario: 角色卡被删除
- **WHEN** 结束前玩家删除了角色卡
- **THEN** 该参与者保留 `sheet_start`，`sheet_end` 缺失，结束流程照常完成

#### Scenario: 网页查看
- **WHEN** 打开该记录详情
- **THEN** 可展开「参团角色卡（开始 / 结束）」查看两份数值与本场变化

### Requirement: 群名落盘与展示
准备状态文件 SHALL 记录群名（`group_name`），用于网页准备名单展示——webapp 是独立进程，MUST NOT 依赖 OneBot 调用取群名。群名缺失时 MUST 回落显示 `群 <群号>`，且 MUST NOT 影响任何流程。记录 `meta.json` 的群名在结束录制与启动恢复时 SHALL 尝试补写一次（当且仅当当前为空且能取到）。

#### Scenario: 准备中卡片显示群名
- **WHEN** 群主设置 DM 后刷新 `/trpg/records`
- **THEN** 准备中卡片标题显示群名，而不是「群 296470819」

#### Scenario: 取不到群名
- **WHEN** OneBot 接口不可用、群名解析为空
- **THEN** 卡片回落显示「群 <群号>」，准备状态与录制流程照常

#### Scenario: 结束录制补名
- **WHEN** 开录时群名解析失败导致 `meta.group_name` 为空，结束录制时接口恢复可用
- **THEN** 结束时补写群名，记录卡片显示群名

### Requirement: 同一条消息内的入档次序
录制期间，处理单条消息的插件执行顺序 SHALL 保证 `trpg_session` 先于其它跑团插件运行，使**用户消息的入档先于**该消息触发的机器人回复（骰子、数值变动）。非录制状态 MUST 保持注册表原顺序。

#### Scenario: 骰子指令
- **WHEN** 录制中玩家发送 `.r 1d6`
- **THEN** `messages.jsonl` 先写入该用户消息，再写入骰子结果

#### Scenario: 数值指令
- **WHEN** 录制中玩家发送 `.hp -5`
- **THEN** `messages.jsonl` 先写入该用户消息，再写入 HP 变动回报

#### Scenario: 非录制
- **WHEN** 群内没有进行中的录制
- **THEN** 插件按注册表原顺序执行，行为与之前一致

### Requirement: 暂停与续录
录制中 SHALL 支持 `/跑团 记录 暂停`（DM 或超级用户）：暂停后用户消息与机器人回复 MUST NOT 写入 `messages.jsonl`，会话本身保留（群仍是录制静默模式）。`meta.json` SHALL 记录 `paused` 与 `paused_at`。暂停态下 `/跑团 记录 开始` MUST 直接续录且 MUST NOT 校验准备状态；暂停与恢复各写一条机器人消息（含暂停时长）。结束录制 MUST 清除暂停标记。

#### Scenario: 暂停
- **WHEN** DM 在录制中发送 `/跑团 记录 暂停`
- **THEN** 记录里出现「录制于 HH:MM 暂停」，`meta.paused` 为 true

#### Scenario: 暂停期间发言
- **WHEN** 暂停期间有人聊天或发送 `.r 1d6`
- **THEN** 两者都不写入 `messages.jsonl`

#### Scenario: 续录
- **WHEN** 暂停后 DM 发送 `/跑团 记录 开始`
- **THEN** 立即恢复录制（不检查准备名单），写入「录制于 HH:MM 恢复（暂停 N 分钟）」，后续消息照常入档

#### Scenario: 重复暂停
- **WHEN** 已暂停时再次发送 `/跑团 记录 暂停`
- **THEN** 提示已处于暂停状态并给出继续指令

#### Scenario: 权限
- **WHEN** 非 DM 发送 `/跑团 记录 暂停`
- **THEN** 提示只有 DM 才能暂停

### Requirement: 暂停状态的重启恢复
重启时暂停中的记录 SHALL 恢复为暂停态，MUST NOT 写入中断/恢复消息，群公告 SHALL 说明当前处于暂停状态并提示用 `/跑团 记录 开始` 继续。

#### Scenario: 暂停中重启
- **WHEN** 录制处于暂停态时机器人重启
- **THEN** 会话恢复后仍为暂停态，记录里没有「中断」消息，公告提示「暂停状态」

### Requirement: 群解散时清理准备中的记录
心跳 SHALL 检查存在 `pending.json` 的群；当 `get_group_list` 调用成功且返回列表不含该群时，MUST 删除该群的 `pending.json`。接口调用失败时 MUST 保持原状。即使没有任何进行中的录制，只要存在准备中的记录，心跳 SHALL 拉取群列表。

#### Scenario: 群解散
- **WHEN** 某群只做了准备（有 pending.json）就解散，心跳拿到群列表且其中没有该群
- **THEN** 该群 `pending.json` 被删除，网页不再显示「准备中」

#### Scenario: 接口失败
- **WHEN** 心跳拿不到群列表（接口失败）
- **THEN** 不做任何清理

#### Scenario: 群仍在
- **WHEN** 群列表里仍有该群
- **THEN** 准备状态保留

### Requirement: 录制中无文字的消息同样入档
录制中的群消息 SHALL 全部入档，不因其没有文字段而被跳过：纯图片、纯 @、贴纸等消息 MUST 与普通文本消息一样写入 `messages.jsonl`。插件匹配 MUST 在「无文字」时回落到「本群是否正在录制」的判断，而不是直接判定不匹配。非录制状态与未知的 `/跑团` 子命令行为 MUST 保持不变。

#### Scenario: 只发图片
- **WHEN** 录制中玩家只发一张图片、不配文字
- **THEN** 图片保存进 `imgs/` 并写入记录，网页按图片气泡显示

#### Scenario: 只发 @
- **WHEN** 录制中玩家只 @ 某人
- **THEN** 该消息带 @ 段写入记录

#### Scenario: 未在录制
- **WHEN** 群里没有录制时有人只发图片
- **THEN** 插件不匹配、不产生任何记录文件

#### Scenario: 未知子命令
- **WHEN** 录制中有人发送 `/跑团 乱打`
- **THEN** 插件仍不匹配（保持原有行为）

### Requirement: 插件匹配必须覆盖全部已路由的子命令
`TrpgSessionPlugin.match()` SHALL 放行所有由 `_route()` 处理的 `/跑团` 子命令（`准备`、`取消准备`、`名单`、`规则`、`成长`、`记录`）以及裸 `/跑团`。新增子命令时 MUST 同步匹配范围，否则指令会在框架层被丢弃。未知子命令 MUST 保持不匹配。

#### Scenario: 幕间成长
- **WHEN** 玩家发送 `/跑团 成长`
- **THEN** 插件匹配并执行结算（录制中与录制外一致）

#### Scenario: 未知子命令
- **WHEN** 玩家发送 `/跑团 乱打`
- **THEN** 插件不匹配，不产生任何回复

### Requirement: 群名随群设置同步到进行中的记录与准备卡片
机器人 MUST 在心跳中获取带名字的群列表，并把当前的群名同步到「正在录制」的 `meta.group_name` 与「正在准备」的 `pending.json`；群改名与改回原名都 MUST 生效。已经结束（`end` 非空）的记录 MUST 保持结束时的群名不变。

#### Scenario: 录制中改名
- **WHEN** 录制中的群从「旧团名」改为「新团名」，下一次心跳执行
- **THEN** 该记录的 `meta.group_name` 变为「新团名」，网页记录列表显示新名字

#### Scenario: 改回原名
- **WHEN** 群名再改回「旧团名」，下一次心跳执行
- **THEN** `meta.group_name` 回到「旧团名」

#### Scenario: 已结束的记录
- **WHEN** 记录已结束，群随后改名
- **THEN** 该记录的 `meta.group_name` 不变
