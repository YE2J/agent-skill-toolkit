---
name: ask-today
license: MIT
description: Use when 用户问「今天该干嘛」「还有什么待办」「进度怎么样」。
---

# 问一句就答（主动推送已停）

## 前提：为什么没有晨报推送

用户 2026-11-04 明确决定：**不要主动推送**，改成「我问你就答」。
主动推送类 cron 已全部暂停（`<JOB_ID>` 晨报 = 你要问才答模式，已 pause 保留）。

**因此：本 skill 是唯一的待办入口。** 用户发来相关问句时，**直接调脚本，不要反问「要不要我查一下」**。

## 触发词

「今天该干嘛」「还有什么待办」「有什么没做完」「进度怎么样」「我的清单」「看一下待办」「现在在做什么」
—— 也包括变体（英文/口语/错别字）。

## 执行

```bash
python3 ~/.hermes/scripts/today_view.py
```

输出已经是成品（按项目分组、每组 top 3 + 折叠计数、台账 🔴、复核日按主题归组、今天到期的 cron）。

**需要机器可读 / 需要自己加工时**：

```bash
python3 ~/.hermes/scripts/today_view.py --json
```

**只要「今天该动 3 件事」的精简版**（给推送体用，也可直接答用户）：

```bash
python3 ~/.hermes/scripts/morning_push.py
```

## 输出原则（决定质量的关键）

| 原则 | 做法 |
|:--|:--|
| **不要全量倾泻** | 24 条复核日是噪音。按项目分组 + top 3 + 「…还有 N 条」 |
| **区分「要你做的」和「系统自己在跑的」** | human 卡 = 要你做；台账/复核日 = 系统侧 |
| **超时未动要显式说** | 逾期期限单独列出 |
| **不要反问要不要查** | 用户问了就答，这是被选中的模式 |

## 数据源（5 个，脚本已自动汇总）

| 源 | 位置 | 内容 |
|:--|:--|:--|
| 看板 | `~/.hermes/kanban.db` | 活跃卡（按 project_id 分组） |
| 期限 | `~/.hermes/state/deadlines.json` | 期限真相源（看板无 due 字段） |
| 台账 | `~/.hermes/wiki/<domain>/持续问题台账.md` | 🔴 未修复项 |
| 任务档 | `~/.hermes/tasks/*.md` | 复核日到期（正文里扫，不回填成卡） |
| cron | `~/.hermes/cron/jobs.json` | 今天到期的一次性 job |

## 「有没有没收尾的」六类自查（比 today_view 更深一层）

today_view 只给「待办清单」。用户问**未收尾/没做完**时，还要自己补这六类，且每类都要**实跑复核**，不能凭状态字段推断：

| 类 | 查法 | 关键坑 |
|:--|:--|:--|
| ① 看板活跃卡 | `kanban_list()` + `sqlite3 ~/.hermes/kanban.db "select status,count(*) from tasks group by status"` | 看板**无 due 字段**；期限真相源是 `~/.hermes/state/deadlines.json`（常含已归档卡的**陈旧条目**，需与 tasks 表对账） |
| ② 效果复核到期 | 任务档正文 `复核日:` / `效果目标` 扫 | 「已跑但结论不达标」≠「没跑」——要读任务档结论段再判定 |
| ③ 数据台账 🔴 | `python3 ~/.hermes/scripts/wiki_issue_reconcile.py` 取最后一行 | 对账脚本只翻状态，不改问题/判据/下一步（那属人工裁决） |
| ④ cron 真故障 | `hermes cron list` 看 `last_status`；`delivery_failed` 与 `error` 分开 | **delivery_failed ≠ 没做**（结果可能已落盘，只没送到微信）；repeat 已跑完的 job 会在 inbox 留**陈旧 open 条目** |
| ⑤ 待批准/待裁决 | 任务档 grep `待批准\\|待用户裁决\\|⏳` + `~/.hermes/pending/skills/*.json` 计数 | pending 队列阈值 15，未超阈时看门狗**静默**，只能自己数 |
| ⑥ 文档产物缺口 | `~/.hermes/scripts/wiki_index_budget_check.sh` + 索引 mtime | 索引余量 <45 tok 时**下一次加行必被拒写** |

**沉淀巡检 FAIL 的自愈判据**：失败档若落在**回溯窗口外**，下一轮自动转 PASS（窗口 = now − 48h）。用 `wiki_deposit_audit.py --since 2`（默认）vs `--since 3` 对跑即可定位是不是"陈旧档缺锚"——默认窗口 PASS 而 --since 3 FAIL ⇒ 明早自愈，不必改脚本。



```
今天有 N 件事该动：
1. …（最急）
2. …
其余 M 条在折叠区，需要我展开哪一条？
```

**表格优先、结论先行、我的倾向排第一。**

## 相关

- `intent-route`：用户说了一句话要记成待办时用那个
- `card_ops.py kill <id>`：用户说「算了」「不做了」时杀卡
