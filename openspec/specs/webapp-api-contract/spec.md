# webapp-api-contract Specification

## Purpose
webapp 对外（web 前端、移动端 App、PC 端 App）提供一致的 JSON API 契约：OpenAPI 文档完整可生成类型化客户端、列表分页与错误响应形态统一、媒体引用可由客户端解析、直播流地址可查询。契约演进默认只允许 additive 变更（加字段/加端点）；破坏性变更 MUST minor bump + CHANGELOG 显著标注 + 旧形态保留至少一个版本，不使用 URL 版本前缀。

## Requirements

### Requirement: OpenAPI 契约完整性
全部 `/api/*` JSON 路由 SHALL 在 `GET /openapi.json` 中声明非空响应 schema（`response_model` 或等价显式声明）；媒体与页面路由不受此要求约束。`/openapi.json` SHALL 处于全站登录门控之内，客户端以 Bearer 凭证获取。

#### Scenario: 生成类型化客户端
- **WHEN** 携带有效登录凭证获取 `/openapi.json` 并交给代码生成器
- **THEN** 每条 `/api/*` JSON 路由的 2xx 响应均有具名 schema，生成客户端无无类型接口

#### Scenario: 未登录获取契约
- **WHEN** 无凭证请求 `/openapi.json`
- **THEN** 按全站门控返回 401/302，不暴露契约文档

### Requirement: 列表分页统一（双形态）
列表端点 MUST NOT 使用 `limit` 参数命名。两种分页形态：① 偏移列表 SHALL 使用 `page`（≥1）与 `page_size`，响应体 SHALL 为 `{"items": [...], "total": int, "page": int, "page_size": int}`（可附 `has_more` 等附加字段），`page_size` 上限沿用各端点现值并逐端点在 OpenAPI 声明；② 游标信息流（新内容插入队首的流式端点）SHALL 使用 `cursor` 与 `page_size`，响应体 SHALL 为 `{"items": [...], "next_cursor": ...}`（时间线为 `{"events": [...], "next_cursor"}`，`total` 可选）。非法分页参数 MUST 返回 422 且错误体含 `detail`。

#### Scenario: 偏移列表空首页
- **WHEN** 登录用户以 `page=1` 请求偏移列表端点且无数据
- **THEN** 返回 `{"items": [], "total": 0, "page": 1, "page_size": n}`

#### Scenario: 游标续读
- **WHEN** 客户端携带首页返回的 `next_cursor` 请求游标流端点
- **THEN** 返回下一批 `items` 与新的 `next_cursor`，无跳项/重复

#### Scenario: 非法页码
- **WHEN** 请求 `page=0` 或 `page_size=0`
- **THEN** 返回 422，响应体含 `detail` 字段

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

### Requirement: 错误响应统一
API 错误响应体 SHALL 为 `{"detail": ...}`（值为错误说明字符串或参数校验错误数组），沿用 FastAPI 默认形态，不引入全局异常处理器。HTTP 状态码属于契约；`detail` 文案不属于契约，客户端 MUST 仅展示不解析、逻辑分支只依赖状态码。

#### Scenario: 参数校验失败
- **WHEN** 请求携带类型错误的查询参数
- **THEN** 返回 422，`detail` 为校验错误数组

### Requirement: 媒体引用可解析
API 载荷中的媒体引用 SHALL 为相对路径或文件名，客户端以部署 base_url 拼接为绝对地址；媒体端点前缀（`/thumb/`、`/media/`、`/forum/media/`、`/archive/`、`/trpg/media/`、`/donate/media/`、`/api/yearbook/2026/media/`）SHALL 保持稳定并接受 Bearer 凭证。年度媒体 MUST 限同源且在发出响应前独立核实社区登录、版次及使用范围。

#### Scenario: 客户端渲染图片
- **WHEN** 响应含相对媒体路径且客户端配置了 base_url
- **THEN** 拼接后的绝对地址携带凭证且具备相应权限时可获取媒体内容

#### Scenario: 已知年度媒体地址
- **WHEN** 用户单独打开年度图片相对路径而没有有效凭证
- **THEN** 返回 401 和 `detail`，不跳转、不发送图片内容

### Requirement: 直播流地址查询
`GET /api/live/streams` SHALL 返回 `{"flv": str, "hls": str | null}`：`flv` 恒为配置的 FLV 地址；`hls` 为配置的 HLS 地址，未配置时为 `null`。既有 `/api/live/status|heartbeat|viewers` 行为 MUST NOT 改变。

#### Scenario: 已配置 HLS
- **WHEN** `config.yaml` 设置了 `live.hls_url` 并登录请求 `/api/live/streams`
- **THEN** 返回 flv 与 hls 两个地址

#### Scenario: 未配置 HLS
- **WHEN** 配置缺 `live.hls_url`（旧配置文件）
- **THEN** 启动不报错，`hls` 为 `null`，`flv` 与其余 live API 不受影响

### Requirement: 工具箱列表响应含标签数组
`GET /api/tools` 的响应 SHALL 为 `{"items": [...]}`，其中每个 `items[]` 元素 SHALL 含 `tags` 字段（字符串数组，无标签时为空数组），内容 SHALL 与数据库 `tools_link_tags` 中该链接的标签一致；OpenAPI 的 `ToolItemOut` schema SHALL 声明该字段为字符串数组。该字段为 additive 契约，客户端据此渲染标签并预填编辑表单；标签写入语义（提交值清洗、`PUT` 整体替换）不受本要求影响。

#### Scenario: 列表返回已有标签
- **WHEN** 某链接在 `tools_link_tags` 中挂了两个标签，登录用户请求 `GET /api/tools`
- **THEN** 该链接的 `items[]` 元素包含 `tags: ["标签A", "标签B"]`（顺序与关联记录一致）

#### Scenario: 无标签链接
- **WHEN** 某链接没有任何标签关联
- **THEN** 该元素的 `tags` 为空数组 `[]`，不省略字段

#### Scenario: 生成客户端可见字段
- **WHEN** 以 `GET /openapi.json` 的 `ToolItemOut` schema 生成类型化客户端
- **THEN** 生成的模型包含 `tags`（字符串数组），编辑时可直接回传该值而不会清空已有标签
