## Why

所有者已确认更新代码、上传 R1、执行一条部署命令的方案，并要求：「执行简化，不需要限制是否是超级用户才能访问，不提供网页入口就没有人能在不知道URL的情况下访问」。

所有者补充：「不要修改任何已有的网站页面，不要加新的按钮，只提供一个通过URL访问的方式」。

隐藏入口不等于保密。任何已登录用户都可能猜到地址或收到转发。管理员执行安装即授权全部社区登录用户通过直链阅读，不是私密预览；本次不提供任何页面入口。

## What Changes

- 增加主机命令 `python scripts/deploy_yearbook.py`，从机器人 Python 数据目录或其 `yearbook/` 子目录取 `yearbook-2026-r1.tar.gz`；缺省部署在数据目录下的 `yearbook/live/`。自动核对独立摘要、解包、校验、核对序号与安装。不要求填写群号、账号或编辑配置，不自动管理 systemd。
- 私有 `gate.json` 增加向后兼容的直链授权标记；快捷版只要求原有登录，始终不下发展示许可；不改既有页面、脚本、样式或导航。无安装行为不扩大旧版权限。
- 复用 `/yearbook/2026` 和现有服务。无机器人指令、数据库表、网页路径、客户端或内容格式变更。新增部署能力，minor 2.8.0 → 2.9.0。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `yearbook-publishing`：单命令安装、独立核验、同版复验和启动边界。
- `yearbook-replay`：登录直链与首页发现分离，个人权限不变。

## Scope and Compatibility

社区版和私有版两者一致。现有单账号模式仅为旧部署兼容，不要求新安装设置它。仅拉取或上传不开放，不读取制作库；不接受未知批次、预览包、停供旧版，不改现有站点配置或个人数据。主机操作由所有者执行。测试包含本机临时目录、合成账号及只读 R1 核对；不部署到线上、不上传私有数据。

## Acceptance Criteria

| 编号 | 命令 | 通过条件 |
|---|---|---|
| AC-01 | `python test/scripts/check_yearbook_online.py` | 无专用配置、无默认群，仅上传不供读；调用部署入口后自动建私有目录、启用同一正式版，二次执行不改序号与控制记录。 |
| AC-02 | `python test/scripts/check_yearbook_online.py` | 损坏、路径别名、非法归档、错误来源、失效或中断记录被拒绝，不覆盖或恢复旧版。 |
| AC-03 | `python test/scripts/check_yearbook_online.py` 和 `node test/test_yearbook_online.js` | 非超级用户与无记录登录账号能直达；匿名仍 302/401，个人下载跨号拒绝，所有人的首页无入口；即使切换旧显示开关，快捷版也不下发入口。另用 `git diff --exit-code 11a8614 -- webapp/static core/web/static test/test_yearbook_online.js` 确认页面与前端测试未改。 |
| AC-04 | 依部署手册在私有临时环境用制作机 R1 副本执行 `python scripts/deploy_yearbook.py` | 真实压缩包无需手工解包、序号、摘要或年报配置即可安装，已安装版本能通过现有复验；不触线上或制作库。 |
| AC-05 | `python -m pytest -q`、`openspec validate 2026-12-31-yearbook-quick-deploy --strict` | 全量回归、契约与严格校验通过，版本、文档、发布边界一致。 |
