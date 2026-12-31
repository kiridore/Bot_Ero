# 2026 年度总结彩蛋兑换码

## Why

> 增加一个新的兑换码 YEAR-BOOK-2026, 解锁称号「2026」,描述是「2026年度总结彩蛋」

让发现纪念票根彩蛋的人可以在个人主页领取并佩戴这个称号。

## What Changes

- 在现有「个人主页 → 兑换码」注册 `YEAR-BOOK-2026`。每个登录账号各可兑换一次，沿用忽略大小写、去除首尾空白的规则，不要求先访问年报。
- 只解锁社区称号「2026」（ID 506，来源 `redeem`）。称号描述和本人兑换历史描述均为「2026年度总结彩蛋」。不加积分，不自动佩戴，不进抽奖池或商店。
- 现有 R1 制作时尚无该称号。随程序新增一张仅含「2026」的透明字图，供缺此字图的旧包合成本人的总结图。新包有自己的字图时优先使用包内版本。
- 不增删 QQ 指令、页面路径、按钮、API、数据库表或配置项。不新增运行数据文件，不改票根、已发布内容包或个人 PDF。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `redeem-codes`：明确年度彩蛋奖励、本人兑换反馈及重复兑换行为。
- `yearbook-personal`：保证已佩戴的「2026」在旧版和新版三套个人总结图上都按槽位显示。

## Scope and Compatibility

社区版与私有版两者一致。保留既有码、旧记录、已有佩戴顺序及原有权限。兑换不依赖年报是否启用，不新增截止时间、全站名额或自动发放。QQ 端仍只引导至网页兑换。以日历兑换称号为例，未指定的稀有度建议为「稀有」。不在用户菜单、页面提示或公开更新文案中给出兑换码。

## Impact

沿用 `plugins/title/defs.py`、`webapp/profile/redeem_service.py` 和 `webapp/yearbook/keepsakes.py`。无需数据库迁移、重发 R1 或新增依赖。升级后重启 Web 和机器人以加载同一称号定义。数据结构与接口不变，无需修改客户端。新增可领取奖励，按新功能自 2.9.3 升至 **2.10.0**，不合并上一项修复的版本记录。

## Acceptance Criteria

| 编号 | 独立验证命令 | 通过条件 |
| --- | --- | --- |
| RT-01 | `python test/scripts/check_redeem_web.py` | 登录后提交含首尾空白的小写码返回 200，提示「兑换成功，解锁称号：「2026」」。只新增 506，称号及历史描述精确匹配，历史存规范大写码，积分和佩戴不变。可手动佩戴与卸下。 |
| RT-02 | `python test/scripts/check_redeem_web.py` | 同人再用大写码返回 400 且记录不重复；其他账号看不到该记录、可独立领取。匿名 401；模拟新码发奖中途失败后称号与使用记录一并回滚，重试成功。原有三种码用例仍通过。 |
| RT-03 | `python -m pytest -q test/test_shop_shelf.py test/test_redeem_code_stub.py` | 506 唯一，名称、描述、稀有度及来源与提案一致；抽奖候选及商店货架不含 506；群聊指令仍只提示网页兑换。 |
| RT-04 | `python test/scripts/check_yearbook_keepsakes.py` | 用合成包模拟有、无「2026」字图两种状态，三模板均只在佩戴后显示，随槽位换序、卸下，差异限于称号区。包内图优先，不可自填称号或读取他人名片。 |
| RT-05 | `python -m pytest -q --disable-warnings`；`openspec validate 2026-12-31-yearbook-redeem-title --strict` | 全量回归无失败，提案严格校验通过；2.10.0 更新记录与玩法表同步，原称号定义和旧兑换记录兼容。 |
