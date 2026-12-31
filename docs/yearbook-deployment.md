# 2026 年度回顾：部署、停供与收藏发行

这是**受限主机操作手册**，不是上线记录。公开前须完成[整本验收](yearbook-2026.md)并取得本次操作授权。制作机和部署主机不共享控制记录；工作台中的启用、撤下、生成或导出不会在另一台机器生效。没有网页管理路由、定时开放、自动回滚或读者名单。

## 只给本人测试（不显示入口）

普通 Web 进程使用已核验的正式包。不要用 `--yearbook-preview`，不要装旧的程序压缩包。拉取本仓库代码只更新程序，**不会下载年报内容或自动开放**。由站点所有者完成下述准备，使用与 Web 相同的服务用户、虚拟环境和配置；先备份，按现有流程 `git pull --ff-only origin master`，核对提交和依赖。配置与私有成品均留在 Git 之外。

1. 在原有配置的对应小节增加或修改以下键，**不要重复整段**。示例路径需改为实际的独立私有空目录，群号与账号换成数字。保留 YAML 布尔 `false`，不要写成字符串。
   ```yaml
   paths:
     yearbook: /home/dore/yearbook-2026/live
   yearbook:
     group_id: "来源群号"
     online: false
     test_user: "本人社区登录的QQ号"
   ```
2. 首次部署将 R1 **内容包** 经受保护渠道上传。以实际目录为准，分别创建私有部署目录和全新的暂存目录，不能放在任何静态挂载下。保持旧站关闭年报，先不要重启：
   ```sh
   umask 077
   INCOMING=/home/dore/yearbook-2026/incoming-r1
   mkdir -p /home/dore/yearbook-2026/live
   mkdir "$INCOMING" && tar -xzf /私有目录/yearbook-2026-r1.tar.gz -C "$INCOMING"
   python scripts/manage_yearbook.py status
   ```
3. 核实 `online: false`、`direct_test: true`、`pending: null` 和 `serial`。仅在首次空目录时序号是 0。按下方“检查和显式启用”的命令执行 `check` → `activate` → `status` → 用最新序号复验。**测试全过程不把 online 改为 true**。使用制作机核对单中 `transfer.json` 的 SHA-256，不是压缩包摘要。若同版已安装且有效，只复验，不能重复安装。
4. 复验通过后，用有服务管理权限的账号重启 `botero-web`。本人登录后直达 **`https://littlero.tech/yearbook/2026`**；未登录会先跳登录。所有人包括本人在首页均无入口，其他登录账号访问年报页面、API、图片、下载或互动返回 404。测试中留言和挑战使用站点实际数据库，测试留言可能在以后公开，退出前自行删除。
5. 结束测试：删除 `test_user` 键、保持 `online: false`，重启 Web 并验证原直链 404。普通关闭不执行 `stop`；若涉及撤下材料则必须按停供流程处理。日后全体开放必须完成[发布核对单](yearbook-2026.md)并另获授权，移除测试键再明确改为 `online: true`。两者冲突时两种访问都关闭。

## 先做隔离演练

仓库根执行 `python test/scripts/check_yearbook_online.py`。脚本在临时目录生成配置、数据库、两位同名作者和无记录读者的合成包，用进程内客户端实际调用命令和站点，不连接部署机。它复验回环隔离、旧包和预览包拒收、上传与启用分离、并发换版、停供中断与恢复、封存与发行。整本排印、断网阅读和真实手机走读另验，不能以此替代。

浏览器合成走读可运行 `python test/scripts/yearbook_online_fixture.py`，只打开打印的回环地址，按脚本头部操作临时账号和控制文件，发 `stop` 后确认退出。**不要**把这个服务、`--yearbook-preview` 或测试故障控制接到反代。合成数据、预览目录和第 2 版验收包都不能作为正式交付物。

## 准备与权限

1. 按[站点部署手册](web-apps-deployment.md)核对已授权的远端提交、运行目录、虚拟环境与 `BOTERO_CONFIG`，备份配置、现有部署控制记录和版本目录，做 SQLite 一致性备份。保留 HTTPS、社区登录及单 Web 进程，不加缓存、公开映射、跨源白名单或第二个写入服务。脚本与站点用同一受限系统用户、同一配置及同一个 `paths.db`，在仓库根执行。维护权限由主机账号和文件权限控制，不能把命令开放给站点用户。
2. 初次部署创建独立空目录作为 `paths.yearbook`（建议绝对路径、目录权限 0700，维护时 `umask 077`），设置 `yearbook.group_id` 为本次来源群号，`yearbook.online: false`。不要嵌套静态、业务媒体、制作、传输和部署目录；不使用软链接、目录联接、硬链接、网络盘或嵌套挂载。预留上传副本、完整同卷暂存、旧版本、附件及快照空间。不要覆盖或清理旧批来腾位置。
3. 用默认关闭的普通站点确认社区导航、登录和其他功能可用，年度入口不出现。公开模式要求 `yearbook.online` 为 YAML 布尔 `true` 且不含 `test_user` 键；测试模式要求布尔 `false` 与合法测试号。缺省、字符串和数字均不放行。开关只控制正式功能，不能代替授权、启用或停供。修改配置后需重启 Web 才能让运行中的站点重新读取。
4. 制作机用工作台「生成正式包」后，核对同一审核修订、预览、全部用途与授权，再「导出部署文件」。等价导出命令见下；变量均由操作者核对填写，不要把配置、凭证、真实身份、私有摘要或操作记录粘到公共工单。

```sh
# 仅制作机：OUT 须为不存在的新目录
python scripts/review_yearbook.py export "$PLAN" "$RUN" --version "$REVISION" --target "$OUT"
```

只通过受保护渠道传 `OUT` 的两项到部署主机**新的私有目录** `INCOMING`：`transfer.json` 和 `release/`（`manifest.json` 及其白名单文件）。禁止上传制作库、聊天源、候选、未裁剪图、身份总表、工作台控制记录或仓库历史。`transfer.json` 和部署端 `gate.json` 含最小身份映射，均不是静态文件。把**制作机导出时独立复核**的 `transfer.json` SHA-256 经另一可信渠道交给操作员，原样填写为 `SHA256`（64 位小写十六进制）；不要从同一批上传文件现算现放行。

## 检查和显式启用

以下命令均在部署主机。`status` 只显示当前命令读取的 `online`（全体）和 `direct_test`（仅指定账号）、`serial`（控制序号）、`active`（版次）、`min_review`（审核下限）、`pending`（中断操作）。它不是站点探活。首次空目录序号为 0；**每次**操作都从最近一次核对过的状态取 `SERIAL`，不得自行假定加一或在冲突后自动重试。

```sh
python scripts/manage_yearbook.py status
python scripts/manage_yearbook.py check "$INCOMING" --sha256 "$SHA256" --expected "$SERIAL"
```

`check` 不开放。核对输出的 `candidate`、`review` 与制作机回执。会拒绝不匹配的年、群、身份、审核修订、摘要、重复字段、路径别名、未列入清单文件、缺件、未知格式和 `preview_only: true`。内容是否获准使用、证据与授权是否仍有效，仍须在制作机人工确认。**单账号测试按上方配置，不开公开开关**。只有已经获准全体开放时才移除 `test_user` 并设 `yearbook.online: true`。首次安装时让仍处于关闭状态的旧进程继续服务，核对所选模式后执行：

```sh
python scripts/manage_yearbook.py activate "$INCOMING" --sha256 "$SHA256" --expected "$SERIAL"
python scripts/manage_yearbook.py status
# 重新核对并填写返回的新序号
python scripts/manage_yearbook.py check --expected "$SERIAL"
```

完整暂存核验后，切换和读者写入共用 `BEGIN IMMEDIATE`；先写待处理、解除旧版，再同卷更名到 `releases/<revision>/`、复核清单并原子更新控制记录。不得重复使用或覆盖已有版次。首次按站点流程重启 Web 让新配置生效；后续同配置热切换不必重启。未通过切换后复验前，不宣布上线。

- **单账号测试**按上方测试步骤核对，其他已登录账号也不能读；不要为三账号复验擅自开放。
- **获准正式公开后**，电脑及真实手机浏览器分别检查未登录页面 302、接口/图片/下载直链 401；已登录两位作者和无发言账号都能看到同版群体内容、只看到本人报告及准用资源。验证切号、后台恢复、旧图及旧下载失效、旧版写入冲突，确认常驻导航、其他功能和登录未受影响。未封存或未明确发行时不应有群体收藏下载。
- 记录时间、执行人、部署提交、版次、审核下限、控制序号、结果与偏差，保存在受限操作记录里。不要记录账号、留言、下载者、凭证或可复原内容。只完成上传、启用或重启其中一步不等于发布成功。

## 停供、跨机撤下和中断

**受影响材料先在部署主机停供，复验后才在制作机修改。** 先核对 `status`，记录受影响版次、当前审核修订和制作机所有已导出受影响版本的最高审核修订。`NEXT_REVIEW` 要高于这些修订；只有确认当前已是最高者时才可省略 `--min-review`（默认当前下限 + 1）。

```sh
python scripts/manage_yearbook.py stop --expected "$SERIAL" --min-review "$NEXT_REVIEW"
python scripts/manage_yearbook.py status
```

确认 `active`、`pending` 均为空且下限已提高，登录后入口隐藏，页面、接口、旧图和下载均 404，社区仍可用。此时才能回制作机撤下和核对关联用途，重做、重验、导出新版本，再从检查开始。不能只换包名；重新启用必须达到新下限。若新下限无法由真实审核修订满足，保持停供，不改库造号。

- 任何失败先看 `status`，不要盲目重发。`pending` 非空时读者核验失败（503），核对其中的操作、版次和下限后，执行 `python scripts/manage_yearbook.py recover --expected "$SERIAL"`，再查 `status`、复验 404。**恢复只到停供**，保留审核下限，不续发、不自动换回旧版。若中断时目标目录已落盘，另做新版本，不删目录复用编号。
- 若控制损坏、记录遗失、下限不明、锁或磁盘异常导致无法确认停供，立即移除 `test_user`、将 `online` 改为 `false` 并按站点流程重启、核实直链失效，保留现场，人工核对授权记录和最新审核下限后再处理。非空目录没有控制记录时不能当作首次部署。禁止删除待处理标记、手改或换回旧 `gate.json`、把制作机的控制文件覆盖到部署机。服务代码回退也要先停供，保持关闭；不得回滚整个 SQLite、删表、清登录或恢复失效包。

## 留言和群体收藏版

这些动作都要重新核对部署序号。它与留言的 `version`、封存的 `seal`、群体收藏包编号不是同一件事。普通开放不自动封存，封存不可自动重开，快照不是发行。

```sh
# 部署主机：负责人明确结束征集后
python scripts/manage_yearbook.py seal --expected "$SERIAL"
python scripts/manage_yearbook.py snapshot --expected "$SERIAL"
```

核实封存后不再允许读者改删。只把当前 `snapshots/<seal>.json` 安全送到制作机：仅含年份、封存修订和明确勾选的署名、正文、净化图，命令不把内容打印到终端。核对同意数量、截图与隐含指代、单独离线许可和适用的正式来源版，任何疑点先停止发行。制作机使用同一批次和补充依据（未使用补充依据则省略 `--sources`）：

```sh
python scripts/collect_yearbook.py "$PLAN" "$RUN" "$SNAPSHOT" --version "$REVISION" --sources "$SOURCES"
```

逐页检查精装 PDF、断网打开互动 HTML，核实不依赖在线服务、不包含个人报告或未同意留言。仅上传已验收的独立子目录（`book.pdf`、`book.html`、`manifest.json`）到部署主机私有临时目录，同卷更名为 `paths.yearbook/collections/<编号>/`，不能覆盖旧目录或上传发行控制文件。用**制作机单独核对**的编号（清单 SHA-256 前 32 位）作为 `COLLECTION`，不能从上传目录名盲取。上传不生效，得到单独授权后执行：

```sh
python scripts/manage_yearbook.py publish --collection "$COLLECTION" --expected "$SERIAL"
```

核对不同账号取得同版同文件、匿名无权，修订时检查旧链接失效和不含隐私的通知。若留言需事后撤下，先通过受限的只读数据库工具按本人申请核准本年 `yearbook_wall` 目标行，取当前 `entry`、`version`（不要仅凭同名署名，禁止直接改库）；再执行：

```sh
python scripts/manage_yearbook.py remove --entry "$ENTRY" --version "$VERSION" --expected "$SERIAL"
```

若版本冲突，重新核对而非覆盖。已停供且无中断待处理时仍可撤下留言，无须为此恢复供读。复验在线留言和附件不可取；已封存时这次撤下改变封存修订，旧收藏链接立即失效，其他留言不解封。重导新快照、重核两份成品并明确发布，不能再用旧快照发行。涉及在线来源材料的撤下走上面的全版停供流程。**已由读者保存的文件无法远程收回。**
