# agent-skill-toolkit

> Engineering methods for authoring, evaluating, and maintaining AI agent skills.

一套**技能工程方法论**：怎么写一个 agent skill、怎么证明它真的有效、怎么在多副本环境里
安全地改它、怎么让知识沉淀可检索可审计。

17 个 skill，覆盖五条链路：**写 → 评 → 改 → 沉淀 → 检索**。

---

## 为什么需要它

一个 skill 写出来不等于它在工作。这套工具链处理的是那些「看起来对、其实不对」的问题：

| 问题 | 本仓的对策 |
|---|---|
| skill 描述写不准 → 该触发的没触发，不该触发的乱触发 | `skill-eval-lab` 的触发边界评测集（含负样本与盲测语料） |
| 批量写入直接改生产文件 | `hermes-agent-skill-authoring` 的写入审批闸 + 队列排程 + 批量执行器 |
| 一个 skill 有 N 份副本，改一处漏 N−1 处 | 多副本同步矩阵 + sha 校验 |
| 知识写了但检索不到 / 检索到但不可信 | `llm-wiki` 的热层冷层分层 + 检索痕迹协议 R1–R5 |
| 判据上线后没人知道它准不准 | 误报率 **与** 漏报率必须同时量化 + 自指测试 |
| 需求一开始含糊，后面全歪 | `task-intake` 的提问卡与三档门禁 |
| 交付前不知道该查什么 | `deliverable-selfcheck` 的九条检查面 |
| 别人写的方案该不该信 | `project-evaluation` 的三层来源可信度判据 |

---

## 17 个 Skill

### 写（Authoring）

| Skill | 作用 |
|---|---|
| `hermes-agent-skill-authoring` | SKILL.md 写作规范：frontmatter、体积限制、审批闸、待批队列、超大 body 手术 |
| `agents-md-authoring` | 给项目写 AGENTS.md：扫描项、约定提炼、坑点节素材 |
| `writing`（`source-driven-development`） | 每个模式都能追溯到可验证的权威来源 |

### 评（Evaluation）

| Skill | 作用 |
|---|---|
| `skill-eval-lab` | 触发率评测：基线 vs 变体、描述改进循环、误报率与漏报率 |
| `reviewer-eval-set`（`hermes-review-fleet` 仓） | 评审席本身的基准集（见姊妹仓） |
| `project-evaluation` | 第三方项目/方案评估：来源可信度三层模型、hook 依赖工具的适配审计 |
| `paper-intake` | 论文 triage：值不值得 skill 化，A/B 级走 PoC |

### 改（Mutation）

| Skill | 作用 |
|---|---|
| `hermes-agent-skill-authoring` | 写入审批闸：提案 → 批准 → 落盘 → 验收的完整通道 |
| `deliverable-selfcheck` | 交付前的九条检查面，自检 + 互检两档 |

### 沉淀（Knowledge）

| Skill | 作用 |
|---|---|
| `llm-wiki` | 三层知识库：热层预算 / 冷层数据行 / 检索痕迹协议 R1–R5 |
| `book-to-skill` | 电子书 → 知识笔记 → skill 的全流程 |
| `session-librarian` | 会话归档、改名、清理 |
| `wiki`（`ask-today`） | 「今天该干嘛」——跨看板/期限/台账/cron 的统一查询 |

### 检索与路由（Routing）

| Skill | 作用 |
|---|---|
| `task-intake` | 新任务启动：按阻断不确定性选提问卡，走三档确认与门禁 |
| `intent-route` | 一句话判成待办 / 新任务 / 正常对话 |
| `interview-me` | 需求含糊时一次一问，直到能预测用户下三个反应 |
| `prompt-cards` | 12 张思维框架卡（苏格拉底提问/事实核查/钢人论证…） |
| `tui-widgets` | 终端 UI 组件开发 |
| `doc-artifact-redgreen-acceptance` | 文档/产物类交付的红绿验收 |

---

## 三条贯穿全仓的纪律

1. **先量化再优化** — 「描述写得好不好」不是感觉问题，是触发率问题；「判据准不准」不是
   印象问题，是误报率与漏报率两个数。
2. **先备份再落盘** — 任何写入生产文件或副本的动作，先存基线（含 sha256），改后用
   **独立方法**复算比对。
3. **盲区必须显式** — 「跳过 N 档」的口径要追问「跳过」由谁定义；判据上线要同时报误报与漏报；
   不能只报让人安心的那一半。

---

## 安装

```bash
git clone https://github.com/YE2J/agent-skill-toolkit.git
cd agent-skill-toolkit

./scripts/install.sh ~/.hermes/skills          # 安装全部
./scripts/install.sh ~/.hermes/skills --force  # 覆盖已存在的
```

或手动复制单个 skill（每个目录自包含）：

```bash
cp -r skills/software-development/skill-eval-lab ~/.hermes/skills/software-development/
```

---

## 目录结构

```
skills/
  software-development/   # 写作规范、评测实验、AGENTS.md、来源驱动、需求访谈
  productivity/           # 任务接入、意图路由、今日待办、会话管理、提示卡、TUI、文档验收
  research/               # 论文 triage、项目评估、知识库、书籍入库
scripts/
  install.sh              # 安装脚本
docs/
  ARCHITECTURE.md         # 写→评→改→沉淀→检索 的闭环与判据
  DEPENDENCIES.md         # 仓内脚本 vs 本机脚本、运行时依赖
```

---

## 依赖

- **Hermes Agent** ≥ 3.x（skill 格式、profile 副本机制）
- Python 3.11+（评测脚本用 `scipy` / `pandas` 做统计）
- 部分脚本读 `~/.hermes/` 下的技能库与状态库，只读不写

## License

MIT — 见 [LICENSE](LICENSE)。

## 致谢与归属

本仓含四个非纯自研的 skill，全部保留上游原始版权与许可条款：

| Skill | 上游 | 许可 | 相似度 |
|---|---|---|---|
| `hermes-agent-skill-authoring` | Hermes 官方 optional skill（大幅扩展） | MIT, Nous Research | 0.066 |
| `llm-wiki` | Hermes 官方 optional skill（大幅扩展） | MIT, Nous Research | 0.419 |
| `tui-widgets` | Hermes 官方 `hermes-agent` 的 reference（拆分） | MIT, Nous Research | 0.980 |
| `skill-eval-lab` | Anthropic `skill-creator`（移植） | Apache-2.0, Anthropic PBC | — |
| `interview-me` | addyosmani/agent-skills（移植） | MIT | — |

上游 LICENSE 原文在各 skill 目录的 `LICENSE.upstream` / `LICENSE.txt`，
SKILL.md 顶部有扩展说明。其余 13 个 skill 为独立编写。
逐文件核对结果与全量相似度实测见 [NOTICE](NOTICE)。
