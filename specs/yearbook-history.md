# 2026 年报 · 从仓库生成小埃的补充依据

这是本机制作步骤，不是发布或授权。`scripts/review_yearbook.py` 的 `--sources` **读取**补充依据；`scripts/yearbook_history.py` 才从 Git **生成**该文件。无需输入清单、聊天、审核库、账号或站点配置。只用公开、可信的本地完整仓库，事先确认 `HEAD` 对应要核算的主线；命令不联网补历史、不切分支、不执行历史代码。不读取未提交菜单。

## 生成新文件

在有项目 Python 依赖的隔离工作树根目录执行。Git 需支持 `--no-lazy-fetch`（已用 Git 2.50.1 验证）。下面是 Bash 示例，`OUT` 换成已存在、非公开、仓库及实际工作区以外的私有目录。不要选择静态目录、同步盘或任何发布目录。

```bash
OUT='F:/yearbook-private'
SOURCES="$OUT/history-2026-01.json"
python -B scripts/yearbook_history.py --repo . --output "$SOURCES"
```

如有**另行取得的独立 App 仓库**，改用这一条，不能把主仓 `app/` 指针或同仓另一工作树当作它。没有就不传，不计作零次。

```bash
SOURCES="$OUT/history-2026-02.json"
python -B scripts/yearbook_history.py --repo . --app-repo 'F:/public-history/BotEro-App' --output "$SOURCES"
```

- 本期截止固定为**北京时间 2026-12-29 17:26:34**，含该秒的提交。默认 `cutoff_ms=1798536394000`。工作台按毫秒精确比较；若已核实的本批截止值有毫秒尾数，仅可在命令后加 `--cutoff-ms 实际毫秒值`（1798536394000–1798536394999）。不要改批次、猜尾数或使用最后一条保留消息的时间。
- 不接受浅克隆、无截止前快照、目录别名或已有输出文件。失败时先核对仓库与输出位置；重做换新文件名。旧依据缺少下述快照时间时，请重新运行 `scripts/yearbook_history.py`，不要用 `cutoff_ms` 或最后一个有计数的日期补填。

## 两个仓库分别看到哪一天

`cutoff_ms` 是同一批群聊的查询上限，不证明仓库历史覆盖到那一刻。每仓按第一父链记录 `first_ms`（上年末基准快照；无基准则为本年首份快照）和 `head_ms`（截止内最后一份快照），均为 Git 提交时间换算的毫秒。即使最后一次提交只动了子模块指针、不计提交次数，它仍能证明快照日期。

C03 的规模按各仓 `head_ms` 标日期。日历从年初或首份可证快照日到末快照日，首末日含在内，只数实见记录。此范围内没有合格提交记 `0`，范围外记 `null`（未覆盖）；群友发言按群聊范围独立计数。例如主仓 `15d2458` 的快照在 12 月 16 日，则 17 日起主仓提交未覆盖，群聊和 App 仓仍可各有记录。仅有上年快照时只报当时规模，不报本年累计、净变化或零次提交。首尾月份若没有覆盖北京时间月初 00:00:00 至月末 23:59:59，注明未满整月；C02 指令月趋势和月计数使用群聊截止说明，不沿用仓库日期。

## 核对与选材

1. 本地检查 UTF-8 JSON：顶层只有 `bot.history.main` 和可选的 `bot.history.app`。`base`、`head` 是上年末及统计截止前的可证提交；没有 `base` 不推算净增长。`first` / `last` 分列规模、语言和模块；目录名转为固定模块名，未知项并为「其他」。`days`、`months`、`changes` 按北京时间、第一父链非合并提交和纳入范围文件统计；`versions` 是仓库版本字段的变化，无法安全展示的版本名留空。提交标识只用于本机复查，不是提交说明或发布记录。
2. `menus` 是可静态复原的历史快照（可能含年初基准），不是群内生效菜单。昵称变量保留为 `〔昵称〕`，链接略去，示例日期改用年月日。未知插值不推测，疑似账号、路径或代码的快照舍弃。逐份按 `commit` 对照当时的菜单，确认时间、文案、指代和展示边界。自动筛查不代替人工复核；有疑点不选入。不要上传这个 JSON。
3. 在[制作工作台](yearbook-editor.md)点「补充依据…」选该 JSON →「年度核算」→ 核对差异并导入**待审文件**（不是此 JSON）→ 在小埃类别按「单独摘录」核对「历史菜单」。导入不选入，未获准菜单不会出现在 C04；核对 C03 的规模、版本、日历与 C04 的已选快照。核算、预览、生成用同一份依据，重新打开窗口后重新指定。命令行等价的核算步骤如下，仅在获准的制作环境执行：

   ```bash
   python scripts/review_yearbook.py calculate "$PLAN" "$RUN" --sources "$SOURCES"
   ```

**边界**：只生成 `bot.history`，不自动合并已有资料；工作台一次只选一个来源对象。若已有其他经核实依据，先在另一份新文件中人工核对合并 `bot.history`，不要覆盖原件或把 `history.main.versions` 填入 `bot.versions`。本命令不证明功能上线日期、本群生效指令、成功拉取、玩法结果或回复规则，也不补写 `features`、`versions`、`pulls`、`results` 等业务证据。

隔离回归：`python -B -m pytest -q -p no:cacheprovider test/test_yearbook_history.py test/test_yearbook_bot.py 'test/test_dom_render_suites.py::test_dom_render_suite[test_yearbook_bot.js]'`，仅使用临时合成 Git、演练工作台和 DOM 替身，不启动站点。
