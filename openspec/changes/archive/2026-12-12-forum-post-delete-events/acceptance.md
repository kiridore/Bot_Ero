# 验收记录

环境：Windows / Python 3.14 / `python test/scripts/check_forum_comment_threads_api.py` 与 `python -m pytest -q`（临时 DB，不触真实 `data.db`）。

## 红测（先证明测试能抓住原缺陷）

把 `webapp/forum/app.py` 临时回到改动前（`git checkout -- webapp/forum/app.py`）后运行测试：

```
FAIL - 撤回评论事件 + 投票结束 + 帖子（先子后父） ['forum_post:4']
FAIL - 删除后信息流无「端到端帖」  ['投票「端到端投票」已结束|', '{id:3915014383} 在「端到端帖」回复了|端到端回复二', '{id:1057613133} 在「端到端帖」回复了|端到端回复一']
FAIL - 删除后信息流无「端到端回复一」 （同上：回复卡片仍在）
FAIL - 删除后信息流无「端到端回复二」 （同上）
FAIL - 删除后信息流无「端到端投票」  （投票结束卡片仍在）
5 FAILURES
```

残留内容正是所有者报告的症状；改后同两条命令均 `PASS`。

## AC 逐条

| 编号 | 命令 | 结果 | 证据 |
|---|---|---|---|
| AC01 | `python test/scripts/check_forum_comment_threads_api.py` | 通过 | 撤回 key 序列恰为 `['forum_comment:11', 'forum_comment:12', 'forum_poll_close:4', 'forum_post:4']`（2 条评论 + 投票结束 + 帖子） |
| AC02 | 同上 | 通过 | 上面的序列末项为 `forum_post:4`；另有断言「最后一次撤回是帖子本身」 |
| AC03 | 同上 | 通过 | 端到端段：关闭投票 → 删帖后 `GET /api/timeline` 不再含「投票「端到端投票」已结束」；打桩段 key 列表含 `forum_poll_close:4` |
| AC04 | 同上 | 通过 | 无评论帖删除的撤回 key 为 `['forum_poll_close:5', 'forum_post:5']`，不含任何 `forum_comment:` 前缀项 |
| AC05 | 同上 | 通过 | 真实 emit/retract（TestClient 进程内分发）→ 删除前信息流含「端到端帖 / 端到端回复一 / 端到端回复二 / 端到端投票已结束」四条，删除帖与投票帖后同一接口四者皆无 |
| AC06 | `python test/scripts/check_forum_edit_api.py`、`python test/scripts/check_forum_comment_threads_api.py` | 通过 | 均 `PASS`：评论软删占位只撤回自身、编辑按同 key 重发、删帖后 `forum_post:{id}` 既有断言照旧成立（先子后父顺序未打破 `call_args` 断言） |
| AC07 | `python -m pytest -q` | 通过 | `1065 passed, 18558 warnings in 355.21s (0:05:55)` |
| AC08 | `openspec validate forum-timeline-events --strict`；归档与实现同一 commit | 通过 | 见交付 commit；`CHANGELOG [2.4.3]` 与 `BOTERO_VERSION = "2.4.3"` 一致 |

## 范围外的已知残留

本次修复之前已删掉的帖子，其回复/投票结束事件在数据库里仍是孤儿（帖子行已不存在，无法从帖子反查）。需要清理时按部署侧一次性处理（扫描 `timeline_events`，删除 `dedup_key` 形如 `forum_comment:*` 但其帖子已不存在的行）。
