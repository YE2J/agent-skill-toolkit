---
name: doc-artifact-redgreen-acceptance
description: Use when 验收多页固定结构的文档型静态工件。红绿双向：GREEN 结构断言 + 每判据造反例夹具。
version: 1
author: solution-strategist
license: MIT
metadata:
  hermes:
    tags: [acceptance, verification, redgreen, kanban, documentation]
    related_skills: [deliverable-selfcheck, task-intake]
---

# 文档工件红绿双向验收

## When to Use
把逐字原文蒸馏成多页静态工件（固定小节结构），或需过「判据逐条实跑、红绿双向」类验收/复核卡的场景。不适用：代码单测场景（用 pytest 常规夹具）。

## GREEN 脚本（verify_*.py）必备四类断言
1. **存在/命名**：sorted(glob) 与期望清单逐字相等（别用计数——命名错检不出）。
2. **结构**：`splitlines()` 后取 `startswith("## ")` 序列做**有序逐字相等**断言（`h2 == TITLES`），比每标题 grep=1 更严（能抓顺序错、多余小节）。
3. **节内计数**：先用 `lines.index(title)` + 下一个 `## ` 切出节范围，再数节内 `^- ` ——「N 条以内」类判据必须节级计数，全文计数会误报/漏报。
4. **逐字引文回查**：正则从证据行提取 `(第N行, 「引文」)`，断言 `src_lines[N-1].strip() == quote`。这是最硬的一条：能同时抓引文走样和行号漂移。

## RED 夹具（redgreen_fixtures.py）铁律
- 全部在 `scratch/` 副本上变异，生产文件零写入；恢复循环用**生产正本回拷**，绝不用 `replace("", x)` 逆向恢复（空串 replace 会把内容插进每个字符之间，实测踩过）。
- 每条判据一个「必须 FAIL」夹具；对照组（未变异副本）+ 生产终检必须同轮全绿。
- 夹具常见假坏（门没坏、夹具错）：
  a) 基数数错（骨架 4 问塞 1 条=5 仍合法，要塞 2 条才越界）；
  b) 目标字样在别处复现，first-occurrence 替换删不净（引文篡改要锚定 `原文「` 前缀）；
  c) 判据是「存在性 grep」，只改一种写法其余引用仍在——需 `all_occ=True` 全局删净；
  d) 判据为真的情形别造「其实不违规」的夹具（文件他处仍含关键词，PASS 是正确行为）。

## 打包与收尾
- 交付物 bundle（tar.gz：产物+脚本+报告）+ acceptance-report.md（内嵌真实命令输出）。
- `kanban_attach` 大 base64 必截（~24KB 即坏）；走 `kanban_request_review(artifacts=[绝对路径])` / `kanban_complete(artifacts=...)` 由内核收编进 durable attachments。先手写进 attachments 目录再 attach 时，内核 dedup 会改名 `(1)`/`_1`，属正常。
- 终检 sqlite `task_attachments` 非空行才算交付。

## 蒸馏运行时接口页的心法
- 「命中信号」写成用户会怎么说的可观察表述；「禁用信号」写成最容易误触发到这张卡的任务形态。
- 重量级交付卡（万字约束）在需求阶段只给**路由决定与交付约束**，禁借其分析框架产出内容。
- 与下游主控卡对齐专属判据用词（如五元组、出口去向），提前消灭下游摩擦；发现别卡基线数字与磁盘不符 → comment 报「问题/影响/建议」，附 mtime 等证据，勿自行改判据。
