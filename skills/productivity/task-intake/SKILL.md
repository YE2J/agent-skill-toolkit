---
name: task-intake
description: Use when 新任务启动。按阻断不确定性选提问卡、走三档确认与门禁。
version: 1.0.0
license: MIT
---

# task-intake（需求阶段：选卡路由 + 提问协议 + 门禁）

## 硬规则：每新任务先查需求确认状态

**每新任务**（每个新任务，含 kanban 卡、直接指令、cron 产物）动手前先问：本任务是否已有已确认的《需求确认书》？

- 没有 → 进入本 skill 流程，先定需求再干活。
- 已有 → 校验 `REQ-CONFIRMED` 锚与摘要有效后放行；无效一律按失败处理（失败默认关闭）。

## 三档流程骨架

1. **定档**（判据见 `references/gate-rules.md`「三档阈值」）：
   - **快速通道**：明确可执行、无风险信号 → 微型需求书 + 一次显式确认。
   - **轻量档**：单一不确定性，或命中风险信号（不可逆/外发/生产/权限/资金/隐私，**无论几步至少到轻量档**）→ 假设 + 1 问 + 显式确认。
   - **完整选卡**：多个不确定性 → 走路由表 + 提问协议全流程。
2. **选卡**（完整档）：按「当前阻断需求定稿的那个主要不确定性」查 `references/routing-table.md`。0 命中 → **不选卡**，走轻量确认；命中人生信号（11/12）→ 转出至人生入口，本路由零参与。
3. **提问**：按 `references/question-protocol.md`（复用 interview-me：假设+信心数字、一次一问+GUESS、六要素复述、显式「是」、双停止判据）。选定主卡后**只借骨架提问**，不执行整卡。
4. **落需求书**：模板唯一真源 `~/.hermes/skills/autonomous-ai-agents/standard-task-lifecycle/references/requirement-template.md`（只引用路径，不复制正文）。产出 `~/.hermes/tasks/<日期>_<短名>_requirement.md`。
5. **过门禁**：`REQ-CONFIRMED` 锚 + 摘要 + 双入口校验，判读口径见 `references/gate-rules.md`。确认前只许无副作用探测（产物叫 `discovery`/`proposal`，不得伪装成 runbook）。

## 与 prompt-cards 的分工：两种运行模式

同一张卡有两种跑法：**执行整卡**（用户点名把某张卡做完 → prompt-cards 模式 A，退出本 skill）vs **借骨架提问**（需求确认阶段，本 skill 选卡后只借卡的提问骨架，唯一产出物是《需求确认书》）。判据见 `~/.hermes/skills/productivity/prompt-cards/SKILL.md`。

## 禁止

- 未过门禁就写 runbook 或执行任何有副作用动作。
- 01 苏格拉底提问当默认卡；风险处置塞进任何思维卡。
- 在需求书里复制需求模板正文或思维卡报告章节。

详细规则：路由表 `references/routing-table.md`｜提问协议 `references/question-protocol.md`｜门禁 `references/gate-rules.md`｜卡片工件 `references/cards/`。
