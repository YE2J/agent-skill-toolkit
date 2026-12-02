---
name: intent-route
license: MIT
description: Use when 用户要把一句话记成待办，或判断该建什么卡、归哪个项目。
---

# 意图路由（捕获层第一道）

## ⚠️ 前置硬规则：用户问待办时，不要反问，直接答

用户 2026-11-04 定案：**不要主动推送，改成「我问你就答」**。

所以当用户问「今天该干嘛」「还有什么待办」「有什么没做完」「进度怎么样」时：

```bash
python3 ~/.hermes/scripts/today_view.py
```

**直接执行并给结论，不要先问「要不要我查一下」。** 这是被明确选中的交互模式。

详见 `ask-today` skill。

## 何时用
- 用户在微信/对话里说了一件事，想让你记住、变成待办
- 不确定一句话该建成什么卡、归哪个项目

## 铁律：路由不能交给 specifier 猜

**实测依据（2026-11-04 P-0）**：
- 输入「搭建属于我的 super agent 系统」→ specifier 理解成**软件产品**（要 README、单元测试、"全新环境可运行"），并把"系统不执行真实交易"写进 Out of scope——恰好排除了用户最想要的
- 输入「把这套系统用在每天的业务复盘上」→ specifier 展开成**真判据**（复用现有系统、按收盘时间触发、逐项对齐 decision_log、Out of scope 不碰策略参数）

**结论：产出质量取决于输入有没有业务上下文。路由与上下文补充必须由 agent 做。**

## 三类意图

先判断这句话属于哪一类，判断依据是**用户要的结果形态**，不是句子结构：

| 类型 | 用户要的结果 | 标志 | 要写清什么 |
|:--|:--|:--|:--|
| **A. 造一个东西** | 一个软件/工具/流程/文档 | "搭个""做个""写个""设计" | 产出物是什么、怎么验收能跑起来 |
| **B. 做一个决定** | 一个结论/选择 | "该不该""要不要""选哪个""值不值" | 对照基准是什么、谁外部裁判 |
| **C. 安排一件活** | 一件事被做完 | "帮我…""跑一下""看一下""读完" | 输入是什么、结果长什么样、什么时候要 |

**歧义处理**：一句话同时像 A 和 C 时，按**用户拿到手的东西**判断——能"用起来"是 A，能"收到一个结果"是 C。
**判断不了就问一句**，别猜（猜错代价 = 整条链跑偏）。

## C 类必须补业务上下文（关键）

specifier 只看到你写进 body 的东西。**你必须替它补三样**：

1. **复用哪个现有系统/数据**——不要让它假设新建
2. **在什么时点/什么条件下触发**——收盘后？跑完流水线后？用户手动？
3. **产出物给谁看、用来干什么**——决定验收标准的写法

写法：把用户的原话扩写成 1–3 句陈述句，**保留用户的具体名词**（`decision_log`、业务清单、收盘价这些），再交给 specify。

## 执行步骤

### 第 0 步：口语入口（用户随口说的 → 自动建卡，2026-11-11 加）

**先判断这句话是不是派活**（见 SKILL.md 顶部「判定规则」）。命中 → 直接调脚本：

```bash
~/.hermes/hermes-agent/venv/bin/python3 ~/.hermes/scripts/quick_capture.py "<用户原话>" --project <slug> [--due YYYY-MM-DD] --json
```

脚本会自己处理：先验 project slug（不存在则拒绝建卡，不静默丢链）｜幂等防重（同句不重复建卡）｜
失败落 `state/inbox.json` 兜底（原话不丢）｜`assignee` 默认 `human`。

**退出码**：`0` 成功或命中幂等 ｜ `1` 校验失败（**未建卡**）｜ `2` 建卡失败但已进 inbox（**没丢**）。

⚠️ **口语入口不自动 specify、不自动派工** —— 只存用户原话。
下面第 1–4 步是**明确指令**下的手工建卡流程（含 triage → specifier 展开），
口语入口**不走**第 3 步（specifier 会越权改写「不做什么」，见上方「铁律：路由不能交给 specifier 猜」）。

### 第 1–4 步：明确指令下的手工建卡

```bash
# 1. 选项目（已有就归，没有就建；建项目必须显式 --slug）
hermes project list
hermes project create "<项目名>" --slug <小写连字符slug> --description "<一句话>" --icon <emoji>

# 2. 建卡（triage 状态 + 项目 + 紧急度）
hermes kanban create "<标题>" --body "<补好上下文的描述>" \
  --triage --priority <30|10|1> --project <slug> --json

# 3. 让 specifier 展开规格
hermes kanban specify <task_id> --json

# 4. 登记期限（看板没有 due 字段，必须单独记）
python3 ~/.hermes/scripts/deadlines.py set <task_id> <YYYY-MM-DD> "<标题>" <slug>
```

> ⚠️ **第 2 步的 `--project` 有静默丢链风险**：它用**当前 profile** 的 `projects.db`
> 解析项目（`projects_db.py:23-25` → `get_hermes_home()/projects.db`）。
> 本机 6 个 profile 副本都是 **0 行空壳** → **worker profile 建的卡会静默丢掉 project 归属**
> （卡建出来、`project_id` 为空，不报错）。建卡后**必须读回 `project_id` 校验**：
> ```bash
> sqlite3 ~/.hermes/kanban.db "SELECT project_id FROM tasks WHERE id='<task_id>';"
> ```

## 紧急度 3 档（别自创中间值）

| 值 | 含义 |
|:-:|:--|
| 30 | 今天做 / 阻塞主线 |
| 10 | 本周做 |
| 1 | 先记着 |

看板里已有历史卡带 20/26/28/32/34 等中间值，**别跟着用**。

## 期限：不要写 body

**实测**：
- `#due:YYYY-MM-DD` 写在 body **首行** → 存活（位置 0）
- 写在 body **末尾** → specifier **语义搬运**进 Goal 句子
- 真实卡（正文较长、业务名词多）→ **直接丢失**

**Hermes 看板没有任何期限字段**：tasks 表 40 列无 due/wake/deadline；`scheduled` 状态也没有时间列（`schedule_task()` kanban_db.py:4128 只写 status，靠 `unblock_task` 手动唤醒）。

所以：**期限一律存 `~/.hermes/state/deadlines.json`**，用 `deadlines.py` 读写。

## 谁执行（必填，不能留空）

**每张卡都要标执行者。** 理由：Hermes dispatcher 每 15 秒在 gateway 里跑一次
（`kanban.dispatch_in_gateway=true`, `dispatch_interval_seconds=15`），
`ready` 队列里的卡会被自动领走。

判定逻辑（`hermes_cli/kanban_db_dispatch.py:2077-2079`）：

```python
profile_exists = _profile_exists_fn()
if profile_exists is not None and not profile_exists(assignee):
    result.skipped_nonspawnable.append(task_id)   # ← 永不被领
```

`profile_exists('human')` 实测 = False（无该 profile 目录），
而 `profile_exists('default')` 恒为 True（profiles.py:455-456 特例）。

| 谁做 | 怎么标 | 实测命令 |
|:--|:--|:--|
| **只有用户能做** | `assignee = "human"` | `python3 ~/.hermes/scripts/card_ops.py setwho <id> human` |
| **agent 能做** | `assignee = "<真实profile名>"` | `python3 ~/.hermes/scripts/card_ops.py setwho <id> security-ops` |

**❌ 不要写 `assignee=None`**——`None` 会走 `kanban.default_assignee` 自动分配路径
（`dispatch.py:2434-2442`），本机虽然 `default_assignee=''` 故落 `skipped_unassigned`，
但这是配置依赖，不可靠。

**❌ 不要写不认识的假名字**——虽然效果一样（nonspawnable），但 `show`/`tail` 的诊断会显示
误导性的 assignee 名。用 `human` 这个约定名。

### 真实 profile 名（实读盘上目录，不要硬编码）

`default` / `orchestrator` / `deepseek` / `architect` / `qa-engineer` /
`security-ops` / `solution-strategist` / `data-engineer`

用 `card_ops.py audit` 看当前真实清单（它从 `~/.hermes/profiles/` 实读）。

## 杀死一张卡（用户说「算了」「不做了」「kill」）

```bash
python3 ~/.hermes/scripts/card_ops.py kill <task_id>
```

**实测**：human 卡直接 `hermes kanban archive <id>` 即可（`拒绝 0 / 放行 1`），
不需要 `--force`。归档闸门只拦已完成卡（`review_policy='required'` 且 `completed_at` 非空）。

归档后还要清期限表，否则 `today_view.py` 会继续显示一条已死卡的期限：

```bash
python3 ~/.hermes/scripts/deadlines.py rm <task_id>
```

## 收尾（建完卡必做三件事）

```bash
# 1. 标执行者
python3 ~/.hermes/scripts/card_ops.py setwho <task_id> human

# 2. 登记期限（看板无 due 字段）
python3 ~/.hermes/scripts/deadlines.py set <task_id> <YYYY-MM-DD> "<标题>" <slug>

# 3. 查询层自检：应该能看到这张卡、项目、期限
python3 ~/.hermes/scripts/today_view.py
```

看不到 = 归项目或期限登记有问题。
**第3 步是验收点——写入后必须读回，不接受「命令返回 ok」当成功**（P-4 实测踩过：
`assign_task` 返回 `ok=True` 但写的是 `None`，读回才发现没生效）。
