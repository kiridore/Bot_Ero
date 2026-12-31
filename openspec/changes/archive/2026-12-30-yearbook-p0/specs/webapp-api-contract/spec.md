# Spec Delta

## MODIFIED Requirements

### Requirement: 统一认证与凭证传递
全部 `/api/*` 路由 SHALL 要求 HTTP Bearer 凭证，凭证值为图库密钥（bot 侧私聊 `/图库密钥` 指令按 QQ 号签发）。密钥为确定性签名：同一 QQ 号重发得到同一把钥匙，单用户吊销不支持，唯一吊销手段是全局盐轮换（换 `AUTH_SALT` 且不再保留旧盐）。`POST /api/auth/login` SHALL 接受图库密钥并返回 `user_id`、昵称、头像与 token（token 即图库密钥本身，无过期、无会话存储）；该端点与 `/api/timeline/events*`（机器事件令牌）MUST NOT 要求用户凭证。OpenAPI 文档 SHALL 声明全局 HTTP Bearer security scheme 并在豁免路径标注 `security: []`，使生成的客户端自动携带凭证。认证仅确认身份，MUST NOT 代替资源授权。浏览器沿用现有根域登录 cookie，显式 Bearer 优先。

#### Scenario: 无凭证访问任意 API
- **WHEN** 不带凭证请求任一非豁免 `/api/*` 端点
- **THEN** 返回 401，响应体含 `detail`

#### Scenario: 登录换取凭证
- **WHEN** 以 `/图库密钥` 签发的有效密钥调用 `POST /api/auth/login`
- **THEN** 返回 user_id 与 token，后续请求携带 Bearer token 可通过非豁免 API 的身份认证，仍须满足目标资源的授权条件

#### Scenario: 生成客户端自动携带
- **WHEN** 依据 `/openapi.json` 生成客户端并配置 token
- **THEN** 每个非豁免请求自动附带 Bearer 头，无需逐接口手写

#### Scenario: 豁免路径机器认证
- **WHEN** bot 携带事件令牌上报 `/api/timeline/events`
- **THEN** 不需要用户凭证，事件令牌校验独立生效

#### Scenario: 密钥泄漏处置
- **WHEN** 某用户密钥泄漏并私聊重发 `/图库密钥`
- **THEN** 得到同一把钥匙（确定性签名）；处置手段为全局盐轮换两步——换 `AUTH_SALT`（旧盐暂入 `AUTH_SALT_OLD` 兼容）→ 全体重领后清空 `AUTH_SALT_OLD`，旧钥至此全部失效

#### Scenario: 登录后阅读群体年报
- **WHEN** 任一已登录社区用户请求已启用的群体年度内容，包括没有发言记录的账号
- **THEN** 不查询群籍或读取年度准入名单，返回当前版可见内容；登录不能访问未启用的版本、制作材料和他人的个人数据

### Requirement: 媒体引用可解析
API 载荷中的媒体引用 SHALL 为相对路径或文件名，客户端以部署 base_url 拼接为绝对地址；媒体端点前缀（`/thumb/`、`/media/`、`/forum/media/`、`/archive/`、`/trpg/media/`、`/donate/media/`、`/api/yearbook/2026/media/`）SHALL 保持稳定并接受 Bearer 凭证。年度媒体 MUST 限同源且在发出响应前独立核实社区登录、版次及使用范围。

#### Scenario: 客户端渲染图片
- **WHEN** 响应含相对媒体路径且客户端配置了 base_url
- **THEN** 拼接后的绝对地址携带凭证且具备相应权限时可获取媒体内容

#### Scenario: 已知年度媒体地址
- **WHEN** 用户单独打开年度图片相对路径而没有有效凭证
- **THEN** 返回 401 和 `detail`，不跳转、不发送图片内容
