---
name: skill-eval-lab
description: 评测 skill 触发率、A/B 基线与方差，产出人工审阅报告.
version: 0.1.0
author: Hermes Agent
license: Apache-2.0
platforms: [macos, linux]
metadata:
  hermes:
    tags: [skill-eval, trigger-rate, benchmark, ab-test, quality]
---

# skill-eval-lab

把「这个 skill 会不会被正确触发、触发之后比不触发强多少」从主观感觉变成可复现的数字。
它只测**触发**与**结构**，不测回答的语义质量——这是刻意的边界，见 `## Pitfalls`。

评测台分两层：机器层全自动出数字（触发率、A/B 基线、方差、train/test 留出），
人工层半自动收证据（逐条看产物、打分、留反馈），两层的结果都能回流到下一轮迭代。

## When to Use

- 要验收某个 skill 的 description 触发准确率：该触发的触发，不该触发的别乱触发
- 要比较「有 skill」与「没 skill」在同一批 query 上的差值，并且要方差而不是单次结果
- 要改 description 但怕过拟合评测集，需要 train/test 留出集来选最优版本
- 要人工复核机器评测的产物：逐条看、逐条打分、把反馈沉淀成 feedback.json

不适用：评测回答内容对不对（语义正确性）。要评语义质量请用别的手段。

## Prerequisites

- 解释器 Python ≥ 3.10。脚本用了 `X | None` 形式的注解，Python 3.9 会在运行期抛
  `TypeError: unsupported operand type(s) for |: 'type' and 'NoneType'`（`ast.parse` 却不报错，
  所以「能 parse」不等于「能跑」）。用 `~/.hermes/hermes-agent/venv/bin/python3`。
- 跑触发率评测需要能直调的 provider API 与 API key（key 从 Hermes 自己的 `.env` 读，
  不写进任何产物文件）。
- 交互式审阅服务器要 `lsof` 来清端口（macOS/Linux 自带）；`--static` 模式只依赖标准库。

## How to Run

在 skill 目录下执行。三条主命令覆盖「跑评测 → 聚合成数字 → 人工复核」：

```bash
# 1) 触发率评测：with_skill / without_skill 两组对照，每条 query 重复 3 次算方差
~/.hermes/hermes-agent/venv/bin/python3 scripts/run_trigger_eval.py \
  --eval-set evals/evals.json --skill-name <skill-name> --runs-per-query 3

# 2) 聚合成 benchmark.json：组间 delta + mean/stddev 方差，并同时写出 benchmark.md
#    用 Hermes 侧包装脚本（会额外把「口径边界声明」与真实模型名补进 metadata/notes）：
~/.hermes/hermes-agent/venv/bin/python3 scripts/aggregate_benchmark_hermes.py \
  workspace --skill-name <skill-name> --eval-log <评测层 stdout.json>
#    注：上游零改动脚本 aggregate_benchmark.py 仍可直接用，但它的 notes 恒为 []、
#    metadata.executor_model 是占位符 <model-name> —— 只交它产出的 benchmark.json 会丢掉口径声明。

# 3) 人工审阅：产出单文件静态 HTML（含 Benchmark 标签页），交人逐条打分
~/.hermes/hermes-agent/venv/bin/python3 scripts/generate_review.py \
  workspace --benchmark workspace/benchmark.json --static out/review.html
```

各脚本的确切参数以 `--help` 的实际输出为准（脚本的 argparse 是权威，不是本文档）。
上面第 1 条的 `--skill-name` / `--eval-set` 等参数名以触发率评测脚本的真实 argparse 为准；
上游原版用的是 `--skill-path`，改名与否取决于实现，以 `--help` 为准。

## Quick Reference

脚本：

| 脚本 | 作用 |
| --- | --- |
| `scripts/run_trigger_eval.py` | 触发率评测：跑 eval 集，判定该触发/不该触发，出 A/B 两组结果 |
| `scripts/aggregate_benchmark.py` | 聚合各 run 的 `grading.json` → `benchmark.json` + `benchmark.md`（含 mean/stddev/min/max 与组间 delta） |
| `scripts/aggregate_benchmark_hermes.py` | **Hermes 侧包装**：调上游聚合器后，把评测层的口径声明 notes 与真实模型名补进 benchmark.json（上游零改动文件保持原样，不破坏 sha 证据链） |
| `scripts/generate_review.py` | 生成审阅页（起本地服务）或写静态 HTML，供人工逐条打分 |
| `scripts/run_loop.py` | 迭代闭环：切 train/test → 评测 → 改 description → 再评测，按 **test** 分数选 best |
| `scripts/improve_description.py` | 只负责改写 description（受 Hermes 的 60 字符上限约束） |
| `scripts/eval_common.py` | 共享工具：frontmatter 解析、provider 直调封装、skills 索引渲染、触发判定 |
| `scripts/generate_report.py` | 把迭代过程（每轮每条 query 的对错）渲染成 HTML 报告 |

角色说明（人工/Agent 评审时读）：

| 文件 | 角色 |
| --- | --- |
| `references/grader.md` | 评分员：对着 expectations 判 PASS/FAIL，**必须给证据**，并顺手批评「这条断言是不是白送分」 |
| `references/comparator.md` | 盲评员：拿到 A/B 两份产物但不知道谁是谁，只按产物质量判胜负，去掉对某个 skill 的偏向 |
| `references/analyzer.md` | 事后分析员：拆开盲评结果，解释「赢家为什么赢、输家怎么补」 |

数据结构与模板：

| 文件 | 内容 |
| --- | --- |
| `references/schemas.md` | JSON schema 权威定义：evals.json / grading.json / benchmark.json / comparison.json / analysis.json |
| `assets/eval_review.html` | 评测集审阅模板：浏览器里增删改条目并导出 JSON |
| `assets/viewer.html` | 产物审阅查看器模板（`generate_review.py` 的模板） |

## Procedure

1. **造评测集** —— 20 条左右真实口吻的提问，一半该触发、一半不该触发。
   负样本必须够难：明显无关的 query 属于白送分，模型一次都不误触发是应该的，评测集就没有区分度。
   值得的负样本是「同域但不同需求」——关键词高度重叠、语义上却不该触发。
   先用 `assets/eval_review.html` 过一遍人眼再跑，坏评测集会污染全部下游数字。
2. **跑触发率评测** —— 两组同批 query：`with_skill`（注入候选 skill）与 `without_skill`（不注入）。
   判定口径是「模型是否调用了目标 skill 的查看工具，参数 `name` 等于候选 skill 名」；
   只调了别的 skill、或只调了列表工具，都算**未触发**。
3. **聚合成 benchmark** —— 每个指标给出 mean ± stddev（附 min/max）与组间 delta。
   差值小于 stddev 就是没差别，别拿单次结果下结论。
4. **迭代时留出** —— 改 description 只在 train 集上动手，最终按 **test** 集分数选 best。
   防过拟合的刀只有这一把，删掉它整套数字就没有意义了。
5. **人工审阅** —— 打开审阅页逐条看产物、逐条打分，反馈落成 `feedback.json`，
   下一轮迭代直接读它。空反馈也要留着：它说明这条当时就没问题。

## Pitfalls

- **不测语义质量。** 只测「触发 / 不触发」和「产物结构是否符合断言」。答案内容对不对，评测台不管。
- **直调 provider API ≠ 真实会话。** 评测器自己拼请求直调 provider，只带被测 skill 那一小段上下文，
  **不覆盖** Hermes 运行时注入的东西：完整工具集、记忆、SOUL、会话历史。
  所以这里量到的触发率是**下界**，不等于真实 Hermes 会话里的触发率，报告里必须这么写。
- **样本量决定结论强度。** 六条 query 跑三次能证明「台子跑得通、数字带方差」，
  **不能**支撑统计显著性结论。想下统计结论就把评测集和重复次数都放大。
- **description 上限是 60 字符，不是 1024。** Hermes 的 skill 索引按 60 字符截断 description，
  超出会被裁掉尾部。这是 Hermes 的硬约束，与上游 skill-creator 的 1024 不是一回事。
- **上游 `aggregate_benchmark.py` 写出的 `notes` 恒为 `[]`、`metadata.executor_model` 是占位符。**
  它只从 `grading.user_notes_summary` 取 notes，不读**评测层**的 notes →
  「直调 API ≠ 真实会话触发率，只是下界」这句口径声明在汇总产物里丢失。
  → **用 `scripts/aggregate_benchmark_hermes.py`**（包装层，不改上游零改动文件）补齐；
  或在报告里自己写这句。**只交上游产出的 benchmark.json 会踩这条。**
- **不要手改 benchmark.json 的字段名。** 查看器按固定字段名读数据，
  把 `configuration` 写成 `config`、或把 `pass_rate` 从 `result` 里挪到顶层，页面会显示空值或零。
- **`generate_review.py` 里的模板路径已改过一行**（上游模板与脚本同目录，本地拆到 `assets/` 后
  改成跨目录解析），其余逐字未动。
- **改写 description 的安全网是「概率性再问一次」，不是硬截断。**
  `improve_description.py` 的 60 字符安全网只在超限时再问模型一次；模型两次都超限，
  输出仍可能 > 60 字符（实测对抗用例输出 61 字符）。
  注入路径本身是安全的：`run_trigger_eval.py` / `run_loop.py` 都走 `clip_description()`，
  **进 index 的行一定 ≤ 60**；风险只在 `run_loop` 的历史里可能存超限原文（注入时才被裁）。
  → **任何把优化器输出直接写回 skill description 的路径，必须自己补一道
  `clip_skill_description()` 硬截断**（生产实现见 `agent/skill_utils.py`，按词边界截断并加 `...`），
  不要依赖模型自律。
- **触发率基线依赖本机已安装的 skill 集，跨机器不可横向对比。**
  干扰项（distractor）取自本机实际安装的 skill；不同机器 skill 库不同 → 同一个评测集跑出的
  触发率基线不同，比较必须同机进行。
- **`--raw-description` 会绕过 60 字符裁切，与生产 index 行为不一致。**
  默认关闭（注入的是裁剪后的 description）；误开它会注入超限原文，可能**高估**触发率。
  报告里若用了这个开关，必须显式声明。

## Verification

- 看 `benchmark.json` 的 `run_summary`：每个指标同时有 `mean` 和 `stddev`，
  且 `stddev` 是真实算出来的（重复次数 ≥ 2 时不应恒为 0）。
- 数一遍负样本里被实际误触发的条数：应为 ≥ 1，否则评测集没有区分度，得先补更难的负样本。
- 打开静态审阅页，确认 Outputs 与 Benchmark 两个标签页都有内容，不是空表。
- 报告里必须写明「直调 API 路径不覆盖 Hermes 运行时注入的上下文（工具集/记忆/SOUL），
  这个触发率 ≠ 真实会话触发率」。

## 溯源

评测闭环移植自 Anthropic 官方 `skill-creator`（`anthropics/skills` 仓库，Apache-2.0，
版权归 Anthropic, PBC）。上游的 `agents/` 与 `eval-viewer/` 不在 Hermes skill 允许的子目录白名单内，
因此重新映射到 `references/` 与 `assets/`（`scripts/` 在白名单内）。
除 `scripts/generate_review.py` 的一行模板路径外，其余文件逐字复制，未改逻辑。
上游许可证原文见 `LICENSE.txt`。
