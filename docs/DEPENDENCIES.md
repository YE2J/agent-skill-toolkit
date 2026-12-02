# 依赖说明：仓内脚本 vs 本机脚本

## 一、仓内自带脚本（12 个，开箱可用）

| 脚本 | 所属 skill | 作用 |
|---|---|---|
| `run_trigger_eval.py` | `skill-eval-lab` | 触发率评测主程序：跑冻结语料、算触发/未触发 |
| `run_loop.py` | `skill-eval-lab` | 评测循环：基线 → 变体 → 重跑 → 对比 |
| `improve_description.py` | `skill-eval-lab` | 基于评测结果生成 description 候选变体 |
| `eval_common.py` | `skill-eval-lab` | 公共库：语料加载、触发判定、指标计算 |
| `aggregate_benchmark.py` | `skill-eval-lab` | 基准集结果汇总 |
| `aggregate_benchmark_hermes.py` | `skill-eval-lab` | Hermes 侧基准集结果汇总 |
| `generate_report.py` | `skill-eval-lab` | 评测报告生成 |
| `generate_review.py` | `skill-eval-lab` | 评审页生成 |
| `gh_repo_sweep.py` | `skill-eval-lab` | 仓库扫描（找可评测的 skill 来源） |
| `pending_queue_solver.py` | `hermes-agent-skill-authoring` | 待批队列求解：把提案按依赖排成批次 |
| `pending_batch_apply.py` | `hermes-agent-skill-authoring` | 批量执行器：按批次落盘并逐项断言 |
| `rehearse_pending.py` | `hermes-agent-skill-authoring` | 演练：在临时副本上真写，验证后再动生产 |

用法示例：

```bash
python3 skills/software-development/skill-eval-lab/scripts/run_trigger_eval.py --help
python3 skills/software-development/hermes-agent-skill-authoring/scripts/rehearse_pending.py --help
```

> **评测纪律提醒**：`eval_common.py` 的语料加载器在**去标签**这一步是强制的——
> 语料文件里若残留方向标签（"should trigger" 之类写在语料文本内），评测会失真。

---

## 二、依赖本机环境的脚本（需自备）

以下脚本名在 skill 文档中出现，属于**用户自建的本地脚本**，不在本仓分发范围内。
它们在文档里的作用都有说明，可按自己的环境写等价实现：

| 脚本名 | 作用 | 出现在 |
|---|---|---|
| `quick_capture.py` | 口语待办入口：把随口一句话落成看板卡 | `intent-route` |
| `card_ops.py` | 看板卡操作封装 | `intent-route` / `ask-today` |
| `deadlines.py` | 期限真相源读写 | `ask-today` |
| `today_view.py` | 今日视图汇总 | `ask-today` |
| `morning_push.py` | 推送编排 | `ask-today` |
| `req_gate_audit.py` | 需求门禁前置机检 | `task-intake` |
| `wiki_index_budget_check.sh` | 索引热层预算核算 | `llm-wiki` |
| `wiki_index_add.py` | 索引写入闸（默认 dry-run） | `llm-wiki` |
| `wiki_lookup.py` | 知识库检索 | `llm-wiki` |
| `wiki_verify.py` | 知识库判据执行 | `llm-wiki` |
| `wiki_deposit_audit.py` | 沉淀审计 | `llm-wiki` |
| `wiki_issue_reconcile.py` | 持续问题台账对账 | `llm-wiki` |
| `wiki_log_rotate.py` | 日志轮转 | `llm-wiki` |
| `update_book_library_index.py` | 书籍库索引更新 | `book-to-skill` |
| `_test_writegate_regression.sh` | 写入闸回归测试 | `hermes-agent-skill-authoring` |

> 这些是**接口约定**而非打包依赖。核心纪律是「先取证再声明」，
> 而不是「必须用某个脚本」——判据能换成任何等价的可执行形式。

---

## 三、运行时依赖

| 依赖 | 版本 | 用途 |
|---|---|---|
| Hermes Agent | ≥ 3.x | SKILL.md 格式、profile 副本机制、技能库目录约定 |
| Python | 3.11+ | 评测与队列脚本 |
| Python 包 | `scipy`、`pandas` | 触发率统计与指标计算（`eval_common.py`） |
| SQLite | 3.x | 评测结果落盘与对比 |

`skill-eval-lab` 的脚本读 `~/.hermes/skills/` 与 `~/.hermes/` 下的技能库与状态，
部分只读、部分写评测结果到本地目录。在你的机器上跑才有意义，
仓内分发是为了让**方法**可复用。
