# trpg-session-recording — 变更（群名同步）

## ADDED Requirements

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
