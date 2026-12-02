---
name: llm-wiki
description: "Karpathy's LLM Wiki: build/query interlinked markdown KB."
version: 2.5.0
author: Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [wiki, knowledge-base, research, notes, markdown, rag-alternative]
    category: research
    related_skills: [skill-eval-lab, book-to-skill]
---
> **Attribution**: 本 skill 基于 Hermes Agent 官方 optional skill `llm-wiki`
> (MIT, Copyright (c) 2025 Nous Research) 大幅扩展而来；其 wiki 模式最初源自
> Andrej Karpathy 的 LLM Wiki pattern (gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)。
> 本仓版本新增了「热层/冷层分层预算」「写入闸」「检索痕迹协议 R1–R5」「误报率与漏报率双量化」
> 「自指测试」等章节。原始版权声明与许可条款见同目录 `LICENSE.upstream`。


# Karpathy's LLM Wiki

Build and maintain a persistent, compounding knowledge base as interlinked markdown files.
Based on [Andrej Karpathy's LLM Wiki pattern](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f).

Unlike traditional RAG (which rediscovers knowledge from scratch per query), the wiki
compiles knowledge once and keeps it current. Cross-references are already there.
Contradictions have already been flagged. Synthesis reflects everything ingested.

**Division of labor:** The human curates sources and directs analysis. The agent
summarizes, cross-references, files, and maintains consistency.

## When This Skill Activates

Use this skill when the user:
- Asks to create, build, or start a wiki or knowledge base
- Asks to ingest, add, or process a source into their wiki
- Asks a question and an existing wiki is present at the configured path
- Asks to lint, audit, or health-check their wiki
- References their wiki, knowledge base, or "notes" in a research context

## Wiki Location

**Location:** Set via `WIKI_PATH` environment variable (e.g. in `${HERMES_HOME:-~/.hermes}/.env`).

If unset, defaults to `~/wiki`. **本机（Hermes default profile）实际主库为 `~/.hermes/wiki/`，WIKI_PATH 未设置——所有会话沉淀一律以「会话知识沉淀」节的权威路径为准，勿按默认值 `~/wiki` 投递。**

```bash
WIKI="${WIKI_PATH:-$HOME/wiki}"
```

The wiki is just a directory of markdown files — open it in Obsidian, VS Code, or
any editor. No database, no special tooling required.

## Architecture: Three Layers

```
wiki/
├── SCHEMA.md           # Conventions, structure rules, domain config
├── index.md            # Sectioned content catalog with one-line summaries
├── log.md              # Chronological action log (append-only; ≤600 lines, overflow rotated to log/ shards)
├── log/                # Rotated log shards: YYYY-MM-DD.md (name = shard's first section date), ≤600 lines/shard
├── raw/                # Layer 1: Immutable source material
│   ├── articles/       # Web articles, clippings
│   ├── papers/         # PDFs, arxiv papers
│   ├── transcripts/    # Meeting notes, interviews
│   └── assets/         # Images, diagrams referenced by sources
├── entities/           # Layer 2: Entity pages (people, orgs, products, models)
├── concepts/           # Layer 2: Concept/topic pages
├── comparisons/        # Layer 2: Side-by-side analyses
└── queries/            # Layer 2: Filed query results worth keeping
```

**Layer 1 — Raw Sources:** Immutable. The agent reads but never modifies these.
**Layer 2 — The Wiki:** Agent-owned markdown files. Created, updated, and
cross-referenced by the agent.
**Layer 3 — The Schema:** `SCHEMA.md` defines structure, conventions, and tag taxonomy.

## Resuming an Existing Wiki (CRITICAL — do this every session)

When the user has an existing wiki, **always orient yourself before doing anything**:

① **Read `SCHEMA.md`** — understand the domain, conventions, and tag taxonomy.
② **Read `index.md`** — learn what pages exist and their summaries.
③ **Scan recent `log.md`** — read the last 20-30 entries to understand recent activity.

```bash
WIKI="${WIKI_PATH:-$HOME/wiki}"
# Orientation reads at session start
read_file "$WIKI/SCHEMA.md"
read_file "$WIKI/index.md"
read_file "$WIKI/log.md" offset=<last 30 lines>
```

Only after orientation should you ingest, query, or lint. This prevents:
- Creating duplicate pages for entities that already exist
- Missing cross-references to existing content
- Contradicting the schema's conventions
- Repeating work already logged

For large wikis (100+ pages), also run a quick `search_files` for the topic
at hand before creating anything new.

## Initializing a New Wiki

When the user asks to create or start a wiki:

1. **Determine the wiki path** (from `$WIKI_PATH` env var, or ask the user; default `~/wiki`)
2. **Check for pre-existing content** — before creating the formal structure, scan the target
   directory for existing `.md` files. Users often have ad-hoc notes already in place:
   ```bash
   ls "$WIKI"/*.md "$WIKI"/**/*.md 2>/dev/null
   ```
   If found, catalog them: read their frontmatter (if any), note the organizational scheme
   they follow (domain-based folders, flat list, etc.), and preserve that scheme when
   building the index. Don't force existing pages into entities/concepts/comparisons/
   directories if they follow a different pattern — layer the formal structure on top
   while keeping the existing files in place.
3. **Create the directory structure** (`raw/`, `entities/`, `concepts/`, `comparisons/`,
   `queries/`, `_archive/`). The `mkdir -p` won't clobber existing files.
4. **Ask the user what domain(s) the wiki covers** — be specific. If pre-existing content
   already defines implicit domains, propose them to the user for confirmation.
5. **Write `SCHEMA.md`** customized to the domain(s) (see template below). Include a
   tag taxonomy section per domain. Update the conventions section to note any
   pre-existing organizational patterns that are being preserved.
6. **Write initial `index.md`** with sectioned header:
   - If pre-existing content was found, catalog every page under its domain section
     with a one-line summary (read each page briefly). Set the total page count correctly.
   - Use domain-based sections (not type-based) as the top-level grouping when the
     wiki covers multiple domains. Each domain section lists its pages with
     `[[wikilinks]]` + summary.
7. **Write initial `log.md`** with creation entry, noting:
   - The wiki path and domains
   - How many pre-existing pages were discovered and integrated
   - All files created
8. **Confirm the wiki is ready** and suggest first sources to ingest

### SCHEMA.md Template

Adapt to the user's domain. The schema constrains agent behavior and ensures consistency:

```markdown
# Wiki Schema

## Domain
[What this wiki covers — e.g., "AI/ML research", "personal health", "startup intelligence"]

## Conventions
- File names: lowercase, hyphens, no spaces (e.g., `transformer-architecture.md`)
- Every wiki page starts with YAML frontmatter (see below)
- Use `[[wikilinks]]` to link between pages (minimum 2 outbound links per page)
- When updating a page, always bump the `updated` date
- Every new page must be added to `index.md` under the correct section
- Every action must be appended to `log.md`
- **Provenance markers:** On pages that synthesize 3+ sources, append `^[retrospectives/source-file.md]`
  at the end of paragraphs whose claims come from a specific source. This lets a reader trace each
  claim back without re-reading the whole raw file. Optional on single-source pages where the
  `sources:` frontmatter is enough.

## Frontmatter
  ```yaml
  ---
  title: Page Title
  created: YYYY-MM-DD
  updated: YYYY-MM-DD
  type: entity | concept | comparison | query | summary
  tags: [from taxonomy below]
  sources: [retrospectives/source-name.md]
  # Optional quality signals:
  confidence: high | medium | low        # how well-supported the claims are
  contested: true                        # set when the page has unresolved contradictions
  contradictions: [other-page-slug]      # pages this one conflicts with
  ---
  ```

`confidence` and `contested` are optional but recommended for opinion-heavy or fast-moving
topics. Lint surfaces `contested: true` and `confidence: low` pages for review so weak claims
don't silently harden into accepted wiki fact.

### raw/ Frontmatter

Raw sources ALSO get a small frontmatter block so re-ingests can detect drift:

```yaml
---
source_url: https://example.com/article   # original URL, if applicable
ingested: YYYY-MM-DD
sha256: <hex digest of the raw content below the frontmatter>
---
```

The `sha256:` lets a future re-ingest of the same URL skip processing when content is unchanged,
and flag drift when it has changed. Compute over the body only (everything after the closing
`---`), not the frontmatter itself.

## Tag Taxonomy
[Define 10-20 top-level tags for the domain. Add new tags here BEFORE using them.]

Example for AI/ML:
- Models: model, architecture, benchmark, training
- People/Orgs: person, company, lab, open-source
- Techniques: optimization, fine-tuning, inference, alignment, data
- Meta: comparison, timeline, controversy, prediction

Rule: every tag on a page must appear in this taxonomy. If a new tag is needed,
add it here first, then use it. This prevents tag sprawl.

## Page Thresholds
- **Create a page** when an entity/concept appears in 2+ sources OR is central to one source
- **Add to existing page** when a source mentions something already covered
- **DON'T create a page** for passing mentions, minor details, or things outside the domain
- **Split a page** when it exceeds ~200 lines — break into sub-topics with cross-links
- **Archive a page** when its content is fully superseded — move to `_archive/`, remove from index

## Entity Pages
One page per notable entity. Include:
- Overview / what it is
- Key facts and dates
- Relationships to other entities ([[wikilinks]])
- Source references

## Concept Pages
One page per concept or topic. Include:
- Definition / explanation
- Current state of knowledge
- Open questions or debates
- Related concepts ([[wikilinks]])

## Comparison Pages
Side-by-side analyses. Include:
- What is being compared and why
- Dimensions of comparison (table format preferred)
- Verdict or synthesis
- Sources

## Update Policy
When new information conflicts with existing content:
1. Check the dates — newer sources generally supersede older ones
2. If genuinely contradictory, note both positions with dates and sources
3. Mark the contradiction in frontmatter: `contradictions: [page-name]`
4. Flag for user review in the lint report

## 会话知识沉淀（Wiki 知识沉淀纪律 v4，2026-09-08 起生效）

> ⚠️ **权威库路径 = `~/.hermes/wiki/`**（cron「Wiki 增量整理」与 SCHEMA.md 所在）。WIKI_PATH env 未设置时**勿用**本 skill 默认 `~/wiki` —— 那是遗留轻量回顾库（09-04 前产物；曾致 2026-09-08 <vendor_e> 内容错投事故）。投递前先 `ls ~/.hermes/wiki/` 确认目标目录/页面存在。

**目标**：任务中产生有用内容（拍板/避坑/方法论）无需用户提醒自动进 wiki。本节点是**唯一权威源**（MEMORY / SCHEMA / task-handoff / standard-task-lifecycle 均指向此处，防规则漂移）。

### 触发条件 T1-T4（命中即投递，不等收尾）

| # | 触发 | 时机 |
|---|------|------|
| T1 | 拍板/评审/决策结论确认（MOA 裁决、用户拍板、决策点） | **即时**：确认当下投递，不等 task-handoff 收尾 |
| T2 | 避坑/根因/数据坑经验发现 | 发现即投递 |
| T3 | 复杂任务（≥3 步）收尾归档 | 随任务档 ✅ 完成同步投递 |
| T4 | skill 新建/重大增强 | 落盘时同步投递（只写元知识，不抄代码/公式） |

排除项：临时查询、无结论讨论、Hindsight 已有且无结构化价值。

### 路由表（目标页均为主库 ~/.hermes/wiki 下实测存在的真实页面，不建新页）

| 触发 | 目标页（相对 `~/.hermes/wiki/`） | 写入内容 |
|------|-------------------------------|----------|
| T1 拍板/决策 | `方法论/决策记录.md` 追加行 | 日期\|决策\|原因\|替代方案（表行） |
| T2 避坑/根因（运维/API 类） | `Hermes/运维避坑.md` 追加小节 | 坑\|根因\|解法（三栏表）；带 frontmatter 页须 bump `updated` |
| T2 管线类坑 | `<业务域>/数据管线.md` 追加「已知问题」行或小节 | 脚本\|现象\|修复 |
| T3 任务收尾 | 长篇任务回顾 → `retrospectives/<YYYYMMDD>-<slug>.md` 新建（带 frontmatter，正文保持原回顾格式）；短内容按 T1/T2/T4 归口 | 纯过程记录不入 wiki（留任务档） |
| T4 skill 要点 | `方法论/决策记录.md` 或 inbox | 仅元知识：何时用/为什么/陷阱 |
| 模糊/无归属 | `queries/_inbox/<日期>-<主题>.md` | cron 03:30 自动归档（补 frontmatter/wikilinks） |

高频日切片页（每日盘面/资金流追踪/估值动态/Hermes 日报归档）由 wiki cron 03:30 生成，主 Agent **不写**切片页。

跨类型内容取单一主路由；无法判断归属 → 投 inbox（30 秒规则）。

**索引同步维护**：每次投递知识页时须同步维护 `~/.hermes/wiki/经验索引.md`——新增页补一行；页面价值/坑位变化时更新「一句价值」与「避免什么坑」列（读侧协议 R1 的唯一检索入口依赖本表，漏更即断链）。

  - ⛔ **写入闸的沙箱入口是 `--index PATH`，不是环境变量**（2026-11-17 我自己踩坑并写进生产）：我以为 `WIKI_INDEX_PATH` 能指向副本 ⇒ **它不是覆盖入口**（脚本用 `WIKI` + 固定 `经验索引.md`）⇒ `--commit` **打到了生产**，写入 1 行「超限测试」。**精确回滚**（按触发词 ∧ 页面唯一定位删 1 行 ⇒ 39→38 表行、1575→1547 tok、**其余 42 行逐字未变**（逐行 sha 比对）、备份留证）。⇒ **纪律：测 `--commit` 必须用 `--index PATH`；每次沙盒测试都要断言「生产 sha + 行数前后完全一致」**（把该断言写进脚本，别靠人记）。
  - ⛔ **测 `--auto-overflow --commit` 必须建**完整 wiki 副本**，`--index` 不够**（2026-11-18 实测）：`--index PATH` **只换索引文件**，**换不了冷层 / 触发词全量表 / 页面** ⇒ 在 `--index` 副本下跑 commit **仍会写生产的冷层与全量表**。**正确沙盒法**：① `copytree` 整个 `~/.hermes/wiki` ② `copytree` 整个 `~/.hermes/scripts`（**必须**，否则闸门报「缺 wiki_index_overflow.py —— 拒写」rc=3）③ 在**副本脚本**里把 `WIKI = ...` 常量指向副本（**`wiki_index_overflow.py` 也要改**，它决定「页龄」从哪读）④ 设 `WIKI_INDEX_OPS_DIR` 隔离台账 ⑤ 在副本里跑 commit ⑥ **每次写盘前后断言生产 sha + 行数完全一致**。
  - ✅ **`--auto-overflow --commit` 全链路已实测通过**（2026-11-18，完整 wiki 沙盒，**rc=0**）：降 7 行 → 冷层、加 1 行 → 热层（单次热层提交）、终态 1429/30 行（≤1600）；热层表内空行 0/`^||` 0/**孤儿 0**；冷层带第 5 列「溢出依据」；**触发词全量表新增「## YYYY-MM-DD 冷层搬出」登记 9 条 ⇒ 检索入口不丢**；ops 台账两阶段记录齐全；**生产 sha 与行数全程逐字未变**。⇒ **这个治本方案可以放心用**。
  - ⛔ **写脚本时两个会静默出错的地方**（2026-11-18 自踩并修正）：① **判列表成员用 `r in prod_ops` 比的是 tuple** ⇒ 会「已移出 0 条」但**文件已被写成空** ⇒ 判成员**用索引**（`prod_ids = {r["op_id"] for r in prod_ops}`）② **`wc -l` 数 JSONL 记录数** ⇒ 空文件的 1 个换行会被误报成「1 条」⇒ **按解析后的条数数**（`[json.loads(l) for l in ... if l.strip()]`）。⇒ 改完台账/清单类文件后**必须断言「剩余 + 移出 == 原始条数」**。
- ⚠️ **写入闸只管「加行」，不管「改行」** —— 改写已有行的措辞、或给已有行补一段「避免什么坑」，同样会推高 token，**却完全绕过写入闸**（闸门只在 `--page/--trig` 新增时触发）。实测：给已有行补一句说明 → 索引从 1194 直接冲到 1212 → **超上限**。**改行前先算 token 差**（`tiktoken` 量改前/改后），并优先**压缩自己那一行的描述列**腾空间，而不是新增行或动别人的行；改完复测 token ≤ 上限再汇报。描述列（一句价值 / 避免什么坑）不是检索锚，压缩它无损；触发词列与页面路径列才是，**不得为省 token 改动它们**。

**写入闸的退出码语义（0/1/2/3）**：`0`=落在正常区(≤1500) ｜ `1`=落在告警区(1501-1600，仍可写但建议腾空间) ｜ `2`=超上限(拒写) ｜ `3`=用法/校验错误。
⚠️ **退出码 1 不是失败** —— 判据脚本若用 `rc != 0` 当失败，会把「落在告警区」误判为错误。

**搬冷层机制的三条实测铁律（2026-11-15 落地，5 席评审 + 发起方独立复算）**：

- ⛔ **「触发词已下沉」不能用「token 出现在全量表全文」来判 —— 它方向性空转**（实测）：全量表 L101 的表头是「| 页面 | 索引实际保留的锚点 |」，那张表的语义是「**热层当前实际保留的锚点**」，与「已下沉」**相反**。⇒ 用「还在热层」的清单自证「已下沉」永远成立。实测：旧判据 `any(token in ft)` 判通过的 19/38 行，按词级口径**全部是假阳性**，全表**真词级下沉记录 = 0 行**。
  - ⛔ **别用 any→all 收紧**（实测证伪）：38 行里 22 行是**单 token**（手绘/沉淀闭环/写侧三查…），单 token 行 `any ≡ all` ⇒ 改量词后输出**一字节不变**。病根是**命中位置不校验**，不是量词。
  - ✅ **正确判据（词级 B）**：一条 FT 行 R 是页面 P 的「词级下沉记录」，当且仅当 ①R 所在节标题不含「索引保留锚点」「维护纪律」②R 不是含「索引保留锚点：」的散文行 ③R 的页面列 == P（2 列表页面在第 1 列、4 列表页面在第 2 列）④token 与 R 词列拆分出的词**整词相等**。实现见 `wiki_index_overflow.py` 的 `ft_sink_rows()` / `j4_v2()`。
  - ⛔ **J4 的语义是「搬时做什么」不是「事前门槛」**：True = 已有记录 ⇒ 搬移**免登记**；False = 搬移**必须登记**（由写入闸的无条件登记保证）。若仍当门槛用，新判据下会永远 0 候选。
- ⛔ **搬移必须自带登记 + 事务性**（实测两处真实故障）：①旧写入闸用 `if page not in ft:`（页面路径判）⇒ 页面早已在全量表 ⇒ **生产执行零登记、且连「跳过」提示都不打印**（静默丢记录）。②旧写盘顺序是「全量表→热层→冷层」，崩在热层写后/冷层写前 ⇒ **4 行在热层和冷层都不存在**（双层都丢，检索入口彻底消失）。
  - ✅ **写序必须是：冷层先写 → 全量表次之 → 热层删除最后（commit point）** ⇒ 任一崩溃点只剩「冷层已追加、热层还在」（= 双层重复，**检索不丢**）或「全部完成」，**不存在双层都丢窗口**（崩溃注入实测：4 行全丢 → 0 行）。
  - ✅ 三处写盘用 `tmp + os.replace`（同文件 retire/加行路径的现成模式）；写后断言失败即从 `.bak` 回滚。
  - ✅ **冷层追加也要防重**：热层唯一性只能间接兜底，写序改为冷层先写后**重复行会先落盘** ⇒ 必须显式判「冷层已有同 (触发词,页面) 行 ⇒ 跳过」。
- ⛔ **「审计绿」不等于「agent 找得到」**（实测）：`wiki_deposit_audit.py` 三查②用热层+冷层拼接 ⇒ 搬移后审计**绿**；门禁只报行数 ⇒ **也绿**。但读侧协议 R1 原文是「读 `经验索引.md`（**只读该页**）」⇒ 实测只读热层时**已搬走的 6 个主题命中 0/6**，且**没有任何门禁会发现**。
  - ✅ **读侧必须用确定性路由脚本**（`~/.hermes/scripts/wiki_lookup.py`：HOT→COLD→FULL，命中即停，输出 60–73 tok，未命中 rc=1），不要手写 grep（裸 grep 单次 73–307 tok，且会命中「索引保留锚点的实况」这类**语义相反**的行）。
  - ⛔ **R1 与 R3 必须同步改**（实测两处互相矛盾）：R1（L543）改为「调用路由脚本」，R3（L545）原写「未命中时仅读索引页」——只改 R1 会留下矛盾协议。
  - ⛔ **「冷层页头写了『找不到再 grep 本页』」不构成机制** —— 那只是一行文字，无 cron、无脚本、R1 无此步，agent 看不到它。
- ✅ **门禁的「误删」判据已从「比行数」改为「比集合」**（2026-11-15 夜修，卡 t_7655e966，主控 7 态夹具独立验收）：
  - ⛔ **只比行数会漏报三类真实删除**（实测）：①**删 3 条 + 加 3 条**（总行数不变）②**预存冷层 + 热层真删 5 行**（冷层行数填平差额）③**整份冷层文件消失**（冷层不计入热层预算，行数判据测不到）—— 三者原判据均 **rc=0 静默通过**。
  - ✅ **现行判据（三条独立集合判据 + 双基准）**：①**热层真缺失 ≥3**（备份或快照里有、当前热层与冷层都没有）②**冷层消失**（快照记录冷层有行、当前文件缺失/为空）③**冷层真缺失 ≥3**（缺失行也未出现在热层 ⇒ 已排除合法搬回）。
  - ✅ **双基准** = 最近备份（`.bak-*`，写盘前的热层纯快照）+ **门禁自维护快照** `经验索引.md.budget-state.json`（记热层+冷层集合）。**rc=2 时不更新快照** ⇒ 快照恒为「上次已知良好状态」。
  - ⚠️ **搬冷层必须原样搬行**（被搬的行要完整出现在冷层）⇒ 否则集合对不上会误报。**合法搬冷层实测 rc=0**（不误报）。
  - ⚠️ **门禁的负例必须含「合法操作」态**（搬冷层 rc=0）—— 只测真故障会把门写成误报器。
  - ⚠️ **改判据前先列「哪些真故障不能被放过」的清单**，再改；**只验「假红消失」不够**（2026-11-15 止血阶段就漏了这三类，复核席查出）。
- ⛔ **页面 mtime 不能当「内容年龄」**（实测）：批量备份/批量 touch 会把多个页面的 mtime **精确刷成同一时刻** ⇒ 龄期测的是**备份动作**不是内容年龄。判据须识别「批量 touch 簇」（同一秒级时间戳 ≥3 个页面）并退回下界口径（如「该页在索引备份序列中首次出现」）。
- 📌 **搬移的选行不要只看龄期**：先查 `WIKI-READ` 留痕 —— **有留痕 = 真被查过的活入口**，搬走即在窄口隐藏它（本轮实测：写侧三查 3 次留痕 ⇒ 换出；恒生聚源 0 留痕 + 龄期最老 ⇒ 换入）。

- ⛔ **档位(tier) 与进程退出码(exit code) 是两层语义，必须解耦**（2026-11-11 实测修复，**已确认是系统性病，至少 2 例**）：cron 调度器**只有二值** —— 源码 `cron/scheduler_script.py:529` 是 `if proc.returncode != 0: return False` → **任何非零退出码都被判成脚本失败**（→ 失败投递 + `last_status=error` + `failure_streak` 累加），调度器侧**没有「告警」这一档**。⇒ 判据脚本现在的口径是：**tier≥2 → `exit 2`（真故障照常告警）；tier=0/1 → `exit 0`**。
  - 📌 **为什么必须这样**：skill 明写「**退出码 1 不是失败**」，写入闸 `wiki_index_add.py` 也用 **rc=1 = 告警区**（`WARN=1500`）→ **三处口径里门禁脚本曾是唯一没对齐的那个**。实测后果：**预算门禁 8 次假失败**（10-25/26、10-31、11-01/02/03/04、11-11），还把 11-05～11-08 的 **4 次真超标（rc=2）淹没在噪音里**；**评测集巡检 2 次假失败**（11-10/11-11，`PASS(注意)｜提示 1 项`）且因 `failure_deliver=origin` **直接推到用户微信**（真 FAIL 只有 4 天 ⇒ **噪音比真问题还多**）。且同一问题 **9 天前**已在 `log.md` 登记为「待裁决、三项均未擅自改」→ **原样复发**。
  - ⛔ **要表达「告警但不是故障」就用 `exit 0` + stdout**（no_agent 模式下 stdout 即投递内容）：「WARN 档不刷屏」的**实现前提就是 exit 0** —— 用 exit 1 表达 WARN 反而**最会刷屏**（失败投递比普通投递更重，还误伤 cron 健康位）。
  - ⛔ **判据红了还要验「送不送得到」**：`failure_deliver='local'` 是**结构性 opt-out**（源码 `cron/scheduler_delivery.py:868-882`，`_resolve_delivery_targets` 返回 `[]`，不是「没配置」）；且 `deliver`/`failure_deliver` 写着 `origin` 但 job 的 `origin=null` 时同样返回 `[]`（静默）→ **必须调解析函数实跑**，不能只看字段。

**写入闸的四道结构防护**（2026-10-27 加固，回归测试 PASS 14/0）：
| 防护 | 触发条件 | 处置 |
|:--|:--|:--|
| 页面必须**是文件而非目录** | `os.path.exists` 对目录返回 True → 误通过 | 用 `os.path.isfile` + 显式排除目录 |
| 表头**可识别性** | 表头靠「含『触发』」识别；措辞一改（如「触发词」→「关键词」）→ 表头会被当数据行 | 写前要求表头含「触发」**且**存在分隔行，**且**既有行列数 == 新行列数 → 否则 rc=3 |
| **写后表头/行数比对** | 写盘后结构被意外改动 | 表头不一致或行数 != 预期+1 → **立即回滚** rc=2 |
| **双分隔符 `||` 检出** | 重建分隔符时出错 | 写后计数 `||` 行数，非 0 → 立即回滚 |

> 回归脚本：`bash ~/.hermes/scripts/_test_writegate_regression.sh`（9 组场景，覆盖 dry-run/空参/目录/重复触发词/重复路径/超上限/commit/回滚/**生产未被触碰**）。**改写入闸后必跑**。
> ⚠️ 回归脚本里每组场景要用**不同的、未在索引里的真实页面** —— 否则「重复路径」校验会把上一轮残留误判为本次失败（2026-10-27 实测踩过）。
> ⚠️⚠️ **回归脚本必须在副本上跑，绝不能碰生产索引**（2026-10-27 实测事故）：脚本原先开场对**生产** `经验索引.md` 执行 `--rollback` 到旧基线，
> 且断言写成「终态 sha 必须等于基线 sha」→ **通过条件恰恰要求索引回到旧状态** → 每次运行都抹掉当天新增的索引行，
> 而脚本仍报 `PASS 14/0`（**假绿**）。索引是 wiki 的检索入口，这条脚本又被挂在每日全链验收里 → 每天抹一次。
> **现修法**：`wiki_index_add.py` 支持 `--index PATH`（可指定副本）｜脚本全程改沙箱副本 `~/.hermes/cache/scratch/writegate-regress`｜新增第 ⑨ 项硬守卫「生产索引 sha 前后必须不变」（PASS 15/0）。
> ⚠️ **通用纪律**：**凡是带 rollback / 破坏性动作的测试，必须在副本上跑，并加一条「生产未被触碰」的守卫断言。**
> 最隐蔽的形态是：**测试的断言被写成「回到旧状态」** → 它不但破坏生产，还把破坏当成通过条件，于是「测试通过」与「生产被改」同时成立且没有任何报错。
> ⚠️ bash 坑：`$VAR` 紧跟**全角括号**在字节向 locale 下会被当成变量名的一部分（`SHA_FINAL\xef: unbound variable`）→ 变量引用一律写 `${VAR}`。

**预算 ≤1600 token 是硬约束——改完必须实测，不要引用上次的数字**（该表会被日切/其他任务悄悄改胖；曾实测到基线本身 923 超线而无人在维护时复测）：

> **1200 的出处（2026-10-26 实测溯源）**：900 于 2026-09-13 从 800 提上来（原因：799/800 只剩 1 token →「首次维护即破」），即 **900 本是「余量保护」而非成本上限**；真正的上游约束是 **R3 的单任务检索预算 3.5K**。2026-10-26 上调到 1200：余量由 44（≈1 行）提到 **344（≈11 行）**，仍满足「留 ≥10% 余量」（1200×10%=120，实际 344）。
> **2026-11-09 上调到 1600**：当轮实测 1105/1200、余量仅 15 → 任何一次 +61 tok 的加行即撞 1200 硬上限被拒写；升到 1600 后余量 495（≈13 行），索引占 R3 3.5K 的 32%（检索成本不变——上限只是门禁阈值，不消耗 token）。
> ⚠️ **上限只是门禁阈值，不消耗 token** —— 实际文件占用才计检索成本。别把「上限」当「当前占用」来算代价（2026-10-26 曾误报「每次检索多占 344 tok」，实为 0，只有文件真涨到 1100 才会多占 244）。

```bash
# hermes venv 与系统 python3 一般都带 tiktoken
~/.hermes/hermes-agent/venv/bin/python3 - <<'PY'
import tiktoken, os
t = tiktoken.get_encoding("o200k_base")
p = os.path.expanduser("~/.hermes/wiki/经验索引.md")
print("tokens =", len(t.encode(open(p, encoding="utf-8").read())), "| budget 1600")
PY
```

- **先备份并测基线，再改**（`.bak-<日期>`）：只有基线在手，才能区分「是我加超的」与「本来就超了」。汇报时**给出这个拆分**——不要把既有溢出当成自己的，也不要默默替历史债买单。
- **超标时的处置边界**：可做**无损**压缩——把自己的页名改短、删自己行里的冗余词、删同页**同义重复**词条（如「天梯口径」vs「天梯JSON不同步」、「文案≠入库」vs「文案日期语义」）、压缩「价值/避免」列的措辞（描述列不是检索锚，触发词列才是）。**删别人的检索锚、或重命名别人的页面 = 影响检索能力的改动，必须先请用户裁决**（给选项：触发词下沉到各页页顶 vs 逐条删词条 vs 接受超标）。
- **下沉/删除前必须核两件事，否则检索锚会静默消失**：
  ① **载体页是否被 cron 重写** —— `Hermes/运维避坑.md` 与 `<业务域>/数据管线.md` 每日 03:30 被 LLM cron「Wiki 增量整理」改写。**判据只能读 `~/.hermes/cron/jobs.json` 里该 job 的 prompt 自列的更新页面，不要凭印象传播**：实测该 prompt 列的是 `SCHEMA.md`、日切片 `_latest.md`、`<业务域>/持续问题台账.md`、`index.md`、`log.md` —— **不含 `经验索引.md`**，故索引本身是安全载体；而追加到 `index.md`/`log.md` 的登记项有被 LLM 改写覆盖的理论风险，次日复核一次即可。⚠️ 但该 job 同时加载本 skill，而本 skill 正文又要求「投递时维护经验索引」→ **不能断言它绝不会动索引**。往这两个页插的区块当天就可能丢 → **下沉载体必须落在 cron 更新集之外**（如 `方法论/`、`retrospectives/`），并在载体页顶部写明「本页不被 cron 改写，勿下沉到 X/Y」，否则下一个人会重犯。
  ② **词条是否已在目标页正文里** —— 逐词 `grep` 目标页：命中则可无损删；**页内 0 命中的词条必须由载体页接住**，否则永久失去检索入口（实测一批待删词条中 12 个页内 0 命中）。判断依据只能是 grep 结果，不是「应该在里面」。
  新载体页建好后**必须登记进 `index.md` 对应章节**，否则成为孤儿页（lint 会报）。
- **新建复盘页文件名要短**：索引行携带完整路径 `retrospectives/<日期>-<slug>.md`，长中文名按 token 计价直接吃预算；页内 `title:` 写全称即可。改完文件名必须 `grep -rn <旧名>` 同步 `index.md` 的 `[[wikilink]]` 与 `log.md` 里的路径引用，**残留数必须为 0**（改名发生在「已登记」之后时，登记与引用会一起失效）。
- **改名会连带刷新 mtime → 可能制造巡检假红（2026-10-26 实测）**：批量改名时若用脚本改写**任务档正文**里的路径引用，这些档的 mtime 会被刷新成「今天」；而 `wiki_deposit_audit.py` 判检窗是**按 mtime 筛文件**（`if mtime < cutoff: continue`）→ 一批历史欠账档被拉进判检窗 → 巡检从 PASS 变 FAIL 5 档（内容其实没变）。**修法**：改完同步任务档后，把「被本次波及」的档 mtime **恢复为其真实创建日**（从档名 `YYYY-MM-DD` 或 `YYYYMMDD` 解析，取当天 12:00 避免日切边界）→ 实测恢复 27 个档后巡检回到基线（判检 1 档 / PASS 1 / FAIL 0）。
  - ⚠️ **判据文件名日期不等于不受 mtime 影响**：`doc_create_date()` 用文件名日期判 cutover，但**窗口筛选仍看 mtime** —— 两者要分开看，只按 `created` 推理会漏判。
  - 排查顺序：巡检 FAIL 数突然变多 → 先查是不是自己刚才改过这些档 → 查 mtime 是否被刷新 → 恢复 mtime 而非改判据。
- **表格行的精确编辑**：`patch` 的模糊匹配会顺手规整锚定行的空格，`diff` 里因此可能出现你没打算动的那一行 → 审核 diff 时只认「新增行 + 锚定行格式微调」，出现语义变化即回退重做。
- **脚本批量改表格行必须按列下标改，且绝不 join 出 `||`**：写脚本改表格行时两个坑会**静默毁结构**——
  ① `line.split('|')` 会留下**首尾两个空元素**，再 `'|'.join(cells)` 就多出两个 `|` → 行变 `||A|B||`；而按 `startswith('| Q')` / `startswith('| ')` 过滤的解析器会**整行跳过**（人眼和 diff 都看不出少了什么）。
  ② 若用「值A|值B」这种**跨列拼接串**做替换，匹配点可能落在**列与列之间那个 `|`** 上（如页面列尾+价值列首）→ 改到隔壁列，把页面路径截断。
  → 正确做法：`cells = line.split('|')` 后**保留首尾空元素**，只 `cells[i] = 新值`，最后 `'|'.join(cells)` 原样回写。
  → 写完必查三样：`grep -c '^||' <表>` = 0、每行列数不变、`parse_rows()`（脚本自己的解析函数）解析行数与 id 集合不变。**改前先 `.bak` + md5**；发现异常**先回滚再查**，不要在坏结构上继续修。
- **脚本批量改表格行：按列索引改，且 split/join 必须保留首尾空字段**。三个已实测的静默损坏模式：
  - **双分隔符 `||`**：`split('|')` 的首尾是空字段，若先 `strip()` 再用 `'|'.join(...)` 拼回 → 行首行尾各多一个 `|`（`|A|B|C|` → `||A|B|C||`）。下游若按 `startswith('| ')` 过滤行，该行会被**整行静默跳过**（人眼与 diff 都看不出来）。改完必查 `grep -c '^||' <表>` = 0。
  - **整串替换会跨列命中**：把「列A|列B」当子串去替换，匹配点可能落在**列B 尾与列C 首之间的那个 `|`** 上 → 相邻列被截断（实测一次批量改名误伤 10 个页面名）。必须按**列索引**定位单元格，不靠字符串匹配位置。
  - **dry-run 必须与真跑产生同样的副作用状态**：只读模拟时若不真的写盘，后续「残留校验」会去读**未被修改**的文件 → 必报残留、误判脚本有 bug。做法：把目标目录 `cp -R` 到临时副本，让 dry-run 在副本上**真写**，校验通过再对生产目录执行。
- **先量化收益与代价，再决定动不动**：1600 是 R3 自设纪律，**不是技术限制**（1600 tok ≈ 1.25% 上下文，超 100 tok ≈ 0.08%）。
  - 结论不变但更精确：路径与描述列**都是真杠杆**，「描述列不是大户」只成立于「单项收益小」；真危害仍是**行数膨胀导致窄口退化**（22 行一眼扫完，40 行要挑着读），不是几十个 token。压缩措辞若同时要删别人的锚、改别人的文件名，带真实风险。
- **维护靠进出门槛，不靠压缩**：进门——新行只收「≥3 步任务产出 + 含可复用的坑/方法 + 复盘页文件名短（路径按 token 计价）」，且**必须走写入闸** `wiki_index_add.py`（预演→超限即拒写）；出门——⚠️ **原写的「龄期 >90 天且被任务档引用 0 次」已实证走不通**（2026-10-26 实测：全期/近 90 天/近 180 天三种口径下**零引用条目恒为 0** —— 任务档仅 111 份，任何页面被提过一次引用数就永久 ≥1；且引用数低端全部并列，该规则实际退化成「淘汰最老的」）。**引用数不是有用性度量**（某页 slug 被提 24 次但那只是顺带提到，不是被查过），**不要把它制度化成自动规则**（那等于让机器持续执行一个已证伪的决策，错误随每次加行复利）。
  - 替代口径：优先用**写入闸的实现**做唯一真相源（「溢出/退役规则以 `wiki_index_add.py` 为准」，本文不另写一份排序规则，避免文档与代码各写一份后漂移）。
  - **退役条款（2026-11-16 定稿，席4 + 复验席 + 发起方三方；原「90 天未读 + 有引用豁免」在冷启动期不可直接执行）**：
    ① **冷启动闸**：读日志覆盖 <90 天 ⇒ 一律判 `NO_EVIDENCE`，**不得据此退役任何行**；本机最早可判日 **2027-02-14**（留痕首条 2026-11-16、覆盖仅 1 天；热层索引**无 `last_read` 列**）。
    ② **坏引用不计数**：豁免只认**可解析**的引用；`[[X]]` 不可解析、纯文本按旧 title 称呼 ⇒ **不计入**（实测 219 处旧名断链中仅 **182 处**是 wikilink 真断链，其余 37 处是「按 title 称呼现存页」）。
    ③ **豁免须有下限**：实测「有引用」近乎全命中，**不能单独作为豁免依据**。
    ④ **退役覆盖冷层**：`wiki_index_add.py --retire` 须能退役冷层行（否则冷层行永久无法退役 ⇒ 入口静默丢失）。
    ⑤ **退役写全量表**：退役时登记词级下沉记录 ⇒ FULL 层仍可达。
    ⑥ **退役后三层可达性断言**：退役后该触发词必须仍能在 HOT/COLD/FULL **至少一层**命中，否则**回滚**（宁可退役失败，也不让唯一入口静默丢失）。
    ⑦ **空候选如实报**：候选数为 0 时如实报，不得放宽判据凑数。
    ⑧ **机器不自行退役**：退役属人工裁决（MEMORY 铁律：改写索引行不得由机器自行决定）。
  - 移除别人的条目先请用户裁决。
- **退役条目后必须重写“改动后”的备份，否则门禁拿旧备份比对→假红（实测 2026-10-13）**：门禁的「数据行比最近备份少 ≥3 行 = 疑似误删」以 `ls -1t` 取**最新**备份为基准。若备份只写在改动**前**（22 行），则刚核准的退役（19 行）立刻被报 `rc=2` —— 此时应**再 `cp -p` 一份改动后的新 `.bak-<日期>-postretire`**（19 行，mtime 最新）作为已核准基准，而非放宽行数阈值。改动前的两份备份均保留，可随时回滚。
- **操作顺序（别跳步）**：先跑**逐行 token 计量**找大户 → 再定方案 → 改 → 复测 → **自查可读性**。不要先承诺「压到 N tok」再动手：本类任务里描述列/表头从不是大户，先承诺必然估错。把描述列压成单字（「协议」「边界」「已验」）会毁掉它「一眼判断值不值得打开」的功能 → 宁可留 token；发现压过头要**主动回退并说明**（有 `.bak` 才能退）。
- **触发词列与页面路径列 = 检索锚，压缩时不得改动**；每次动触发词列**必须同步更新 `方法论/触发词全量表.md` 的「索引保留锚点」小节**，否则后来的维护者按旧说明对不上账（实测踩过：说明写 7+9 个锚点，索引实际只有 4+4）。
- **门禁**：`bash ~/.hermes/scripts/wiki_index_budget_check.sh` —— **三档口径（2026-11-11 与脚本实现对齐，避免注释/实现/本文三处不一致）**：档位 `tier=0` ≤1500 正常（**完全静默**，可直接挂 cron 无日常噪音）｜`tier=1` 1501–1600 接近上限（只打 1-2 行，不刷屏）｜`tier=2` >1600 超标（完整处置块，>1800 加标「严重」）。
  - ⛔ **⚠️ 档位(tier) 与进程退出码(exit code) 是两层语义，必须解耦**（2026-11-11 实测修复）：cron 调度器**只有二值** —— 源码 `cron/scheduler_script.py:529` 是 `if proc.returncode != 0: return False` → **任何非零退出码都被判成脚本失败**（→ 失败投递 + `last_status=error` + `failure_streak` 累加），调度器侧**没有「告警」这一档**。⇒ 门禁脚本现在的口径是：**tier≥2 → `exit 2`（真故障照常告警）；tier=0/1 → `exit 0`**。
  - 📌 **为什么必须这样**：skill 明写「**退出码 1 不是失败**」，写入闸 `wiki_index_add.py` 也用 **rc=1 = 告警区**（`WARN=1500`）→ **三处口径里门禁脚本曾是唯一没对齐的那个**。实测后果：**8 次假失败告警**（10-25/26、10-31、11-01/02/03/04、11-11），还把 11-05～11-08 的 **4 次真超标（rc=2）淹没在噪音里**；且同一问题 **9 天前**已在 `log.md` 登记为「待裁决、三项均未擅自改」→ **原样复发**。
  - ⛔ **要表达「告警但不是故障」就用 `exit 0` + stdout**（no_agent 模式下 stdout 即投递内容）：「WARN 档不刷屏」的**实现前提就是 exit 0** —— 用 exit 1 表达 WARN 反而**最会刷屏**（失败投递比普通投递更重，还误伤 cron 健康位）。
  - ⚠️ **判据脚本若要表达多档（OK/告警/故障），只有「二值出口」可用** —— 故 tier 必须在**脚本内部**判定，对外只暴露「0 = 可接受 / 2 = 真故障」两个出口；**告警信息靠 stdout 传递**，不要靠退出码。
  - ⛔ **表内空行 = 表格被切断，token 与行数都测不出来**（2026-11-09 实测）：markdown 规则是**空行终止表格** → 空行之后的数据行**不会渲染成表格行**（行还在、`grep` 照样命中，但 Obsidian 里看到的是裸的 `|a|b|c|d|` 文本）→ **R1 窄口在视觉上断链**。根因是 `patch` 把表格行整行替换掉后**留下空行**（当时 `--retire` 尚未上线）。**判据只查 token + `^|` 行数 → 对结构断裂结构性无感 → rc=0 全绿**。⇒ **任何程序改写「表格类」文件（窄口索引 / 持续问题台账 / 触发词全量表）后，必须额外断言「数据行区间内无空行」**；修法用 python **按行精确删除**（**勿用 `patch` 模糊匹配**——它会顺手规整锚定行空格）。详见 [[20261109-索引表结构断裂]]。
  - ⛔ **判据缺失 × 投递静默 = 最坏组合**：判据红了若**送不到**，等于没修。cron 门禁必须验「**红了谁会知道**」：源码 `cron/scheduler_delivery.py:868-882` 中 `failure_deliver='local'` 是**结构性 opt-out**（`_resolve_delivery_targets` 返回 `[]`，不是"没配置"）→ **FAIL 连推送都被抑制**。⇒ 挂 cron 前查该 job 的 `failure_deliver`：为 `local` 就把失败通道改成与 PASS **同通道**（`bot-chat:default`），否则门禁红了也没人知道。**改 `jobs.json` 后必须逐 job diff**（确认只有目标 job 的目标字段变化）。
  - ⛔ **验证「红了谁会知道」要算真目标，不能只看字段**：`deliver`/`failure_deliver` 写着 `origin` 但 job 的 `origin=null` 时，实测 `_resolve_delivery_targets(...)` 返回 **`[]`**（与 `local` 同样静默）→ **必须调解析函数实跑**（`cron.scheduler_delivery._resolve_delivery_targets(job, for_failure=True)`），别看配置字段就下结论。
  - ⛔ **门禁容差必须用业务口径的单位**（2026-11-09 实测，`quant_table_drift_check.py` 修订）：旧口径「落后 >4 个**自然日**即报」**两头都错** —— **漏报**：周内停摆（表停 11-05、基准 11-09 = 4 自然日）判「容差内」不报，而这正是真实故障早期的形态（每天只落后一点点、逐步恶化）；**误报**：长假后首个交易日（基准 10-08、表停 9-30 = 8 自然日）超容差误报，实际只落后 1 个交易日。⇒ 改按 `<trade_calendar_table>` **真实交易日历**算、**容差 1 交易日**（T+1 披露口径的表天然落后 1 天，容差 1 恰好留余量）。**两条通用铁律**：① **「慢速恶化」是门禁最该抓的形态**，却最容易落在宽松容差里 → 容差要贴着「正常最大落后」设，而非「跨周末不误报」就够；② **基准日本身也要验** —— 用表内众数当基准时，若所有表同时停摆 → 基准也停 → 全表「一致」→ **恒绿**（需独立日历锚定）。⚠️ 用交易日历时两个坑：**日历表含未来日期**（实测 `<trade_calendar_table>.max(cal_date)=20261231` 而当天才 20261109）→ 查询**必须**带 `<= today`，否则基准日取到未来 → 恒绿；**多交易所各存一份**（EXCH_A/EXCH_BZSE → 26,128 行只有 13,162 个不同日期）→ 必须 **DISTINCT**，否则同一交易日算 2 天 → **容差悄悄放大一倍**。日历不可用时应**退回旧口径并在输出标注**，不静默失效。
  - ⛔ **`| tee` + `|| true` 会吃掉退出码**（2026-11-09 实测）：`|| true` 会**重置 `PIPESTATUS`**（`false | cat || true` 之后 `${PIPESTATUS[0]}` = **0**，不是 1）→ wrapper 里 `RC=${PIPESTATUS[0]}` **恒为 0** → 脚本任何失败码都传不到 cron。⇒ 管道里**不带 `|| true`**，改 `set +e` + **紧邻管道、任何其他命令之前**抓 `${PIPESTATUS[0]}`。
  - ⛔ **数据采集的「0 行」必须与「无事可做」分开**（2026-11-09 实测，`<price_table>` 连续 3 个交易日静默缺失）：上游 API **静默返回空集**（不抛异常）→ 脚本把 0 行解释成「非交易日」→ 写入 0 行仍打印 `DONE` + `exit 0` → cron 记 `success` → **主行情表缺 3 天而系统全绿**。⇒ 采集脚本**必须在写后断言行数**（如 `< 4800` → `sys.exit(2)`），「0 行」只有**再确认一次「今天真的是非交易日吗」**才允许放过。
  - ⛔ **上游接口会静默变更，验收不能只看「没抛异常」**：2026-11-09 实测某数据源对**逗号多代码** `pro.daily(ts_code="A,B,C")` 返回 **0 行**（不报错），而 `ts_code='<CODE>.<EXCH>'`（单只）→ 1 行、`trade_date='X'` → 5573 行；且该形态对**所有日期**一致（连旧路径曾成功的日期也一样）⇒ 判别「接口变更」vs「某天数据问题」的关键是**是否普遍失效**。⇒ 改取数路径前必须做**等价性证明**：新路径结果与**生产库既有正确日**逐字段对账（实测 5218 个标的 × 10 字段全等）才允许回补生产。
  - ⛔ **查到一个「落后/缺失」先问是缺陷还是口径**：融资融券 `<margin_table>` 天然落后 1 个交易日（T+1 披露口径，作业主动去拉 T-1 数据并如实报成功，最近 12 个交易日连续在位）—— 这不是缺陷。判据若不区分口径与缺陷，就会长期「报真但无效」的假红。
- **备份名日期用 `date` 实测**：写 `.bak-<日期>` 前先跑 `date +%Y%m%d` —— 跨天的长会话里凭「会话开始日」命名会写出错误日期（实测踩过），破坏可追溯性。

### 投递闭环三段：可检测 → 可兜底 → 事后验证（v2.5，2026-10-14 Kanban 5 席复核后定稿）

「靠主 Agent 收尾记得投递」不成立：实测出现过任务全绿、有 `- WIKI-READ:` 痕迹、**写侧零投递**，而旧巡检**不报**（用户追问才发现）。闭环必须三段齐备：

1. **可检测（写侧四查 + 两档严格度，已上线）**：`~/.hermes/scripts/wiki_deposit_audit.py` 对收尾档做**四向交叉验证**——① 锚行 `- 归档：wiki=<相对路径>` 指向的复盘页在磁盘存在 ② `经验索引.md` 含该**相对路径**（单元格内相对路径，写绝对路径必假阳）③ `log.md` 含该**复盘页名 basename** ④ **新鲜度**：log 中该页名所属小节的日期 ≥ 档 `created`，**或**页 mtime ≥ `created`。缺任一 = `FAIL(投递)`。
   - ⛔ **只有 ①②③ 不够**：它们只证明「历史上存在过」——锚指向任一历史页即全过，今天零投递照绿（实测用十几天前的旧 log 行通过）。④ 就是补这一维。
   - ⚠️ ④ 的已知残余面：**共享热页**（如每日被 cron 改写的 `Hermes/运维避坑.md`，log 日期与 mtime 永远达标）锚它即穿透。这不是加严能解的，靠观测「**借锚率**」（产物 slug ∉ 目标名，且目标被 ≥2 档共享 / 不在专属目录）→ >0 人工复核；**不要硬封 FAIL**，合法共享知识页是真实需求。
   - **两档严格度**：宽限期内的老档「标完成 + 有 `- WIKI-READ:` 痕迹」即可过（读侧痕迹不是写侧证据，只为不刷存量红而暂时保留）；**新生效日起**「标完成却无锚」直接判 `FAIL(投递·缺锚)`，读侧痕迹不再是通行证。
   - ⛔ **三查③ 不得用「log 当日有任意条目」**：`log.md` 被 03:30 cron 天天写（实测 13/13 天）→ 该口径**恒真**，等于没查；且 log 只记复盘页名（连字符），**从不记任务档 slug**（下划线），档名↔页名无机械映射（`20261011_MOA幻觉诊断与修复.md` ↔ 复盘页 `20261011-MOA幻觉闸门.md`）。
   - ⚠️ **锚行必须只给纯相对路径，附加内容一律另起一行**：`- 归档：wiki=` 后面的值会被正则 `[^\n|]+` 整段抓走当路径，反引号、括号注释、空格跟在路径后面都会让「磁盘存在该页」这一查判否。写法：`- 归档：wiki=retrospectives/<slug>.md`，说明另起一行。
   - ⛔ **锚行路径必须带 `.md` 后缀**：三查①是拿锚值去磁盘上 `os.path.exists` 找文件，**不带后缀就找不到真实文件** → 判「缺①复盘页」。写 `- 归档：wiki=retrospectives/<slug>` 会 FAIL；必须是 `retrospectives/<slug>.md`。
   - ⛔ **三查③ 查的是「复盘页的 basename 出现在 log.md 里」，不是交付物路径**：若同一份内容同时落到共享目录（如 `個人評價/xxx.md`）与 wiki，log 条目里**必须出现 wiki 页名**（`<slug>.md`），只写共享目录那份的文件名 → 判「缺③log条目」。一行里两个路径都写上最稳。
   - ⚠️ **写完必跑判据脚本再汇报**：锚行/索引行/log 三处任一写错，巡检会判 `FAIL(投递)`；这是**可跑判据自己说的**，不要手查三处就宣布完成。
   - ⚠️ **手查三查通过 ≠ 判据通过，必须跑判据自己的脚本**：判据 ④ 还校验新鲜度（log 小节日期 ≥ 档创建日，或页 mtime ≥ 档创建日），手查看不到这一层。投递后跑 `python3 ~/.hermes/scripts/wiki_deposit_audit.py`，看自己的档是 PASS 还是 FAIL。
   - ⚠️ **状态行里的「待裁决/部分完成」措辞会把档踢出判检范围**：写「✅ 已完成并验收」才进三查；写「待裁决」会被判 SKIP（盲区），巡检汇总里「PASS 但盲区 ≥ 判检」不等于自己的档被验证过。
   - 出口 `- 归档：wiki=N/A(≥6字理由)` 或 `- WIKI-SKIP: <≥6字理由>`；**豁免数与盲区数必须单列在汇总行**，否则「跳过」会吞掉盲区。
   - 生效日门槛：只判规定日期之后**创建**的档，历史档不追判（旧账天天刷红 = 狼来了）。测试/回溯用 `--no-deposit-cutover`。
   - ⛔ **「已上线」≠「有闸门」：无锚档会走旧通道静默放行（实测）**。三查只对**写了 `- 归档：wiki=` 锚**的档生效；没写锚的标完成档落到旧通道分支，**只要求存在一行 `- WIKI-READ:` 痕迹就判 PASS** → 写侧零投递照样通过。实测同一窗口内两档判 PASS，而 `retrospectives/` 里没有当日页（「读痕迹」这个成本更低的相近动作冒充了「写投递」这个目标）。**判据与目标不同构时，闸门退化成通过仪式。**
     - 收紧口径：按**新生效日**起，标完成而缺锚 → `FAIL(投递)`；读侧痕迹降级为观测指标（汇总行照旧统计，不再作通行证）；存量档给宽限、不追判。
     - 收紧前先算锚覆盖率，否则启用当天全红：`grep -l '归档：wiki=' ~/.hermes/tasks/*.md | wc -l` 对比 `ls ~/.hermes/tasks/*.md | wc -l`。覆盖率≈0 → 必须与「建档即写锚」的落点（模板 + task-handoff 建档清单）同批上线，否则只是多一个天天红、没人看的检查。
   - ⛔ **兜底出口的输入不能是「已被判失败」**：`--list-missing` 只收集 `verdict == "FAIL(投递)"` 的行，而漏报恰恰发生在**判不出来**的档上 → 清单恒空（实测输出 `missing=0` 时，确实存在零投递的当日档）。要报缺口就得独立枚举「标完成 ∧ 无锚 ∧ 未豁免」，或对宽限档做推断检定（档内出现 `retrospectives/<页>.md` 且三查齐 → PASS(推断)）。
   - **补锚是「替换」不是「追加」**：解析器取**首个**匹配。产物里已有 `- 归档: wiki=<占位>` 时再追加一行真值 → 首匹配仍是占位符 → 判「含尖括号」FAIL。用 `re.sub(r'^- 归档\s*[:：].*$', new, txt, count=1, flags=re.M)`，并断言全文匹配数 = 1（**半角/全角冒号都要覆盖**，只认全角会把半角占位行漏成双锚）。
   - **归档自证 = 让巡检查自己的档**：投完跑一次 `python3 ~/.hermes/scripts/wiki_deposit_audit.py`，本档应为 PASS；再直调 `check_deposit(<页相对路径>, env.index_text, env.log_text)` 应为 `True`。两个都过才算归档完成——「我写了」不算证据。
2. **可兜底（⏸ 缓上，勿在生产上自作主张开启）**：把「发现缺投递」交**确定性只读出口**（`wiki_deposit_audit.py --list-missing`），写入侧必须另有可回滚点。**实测否决过两个直接做法**：① 给 03:30 的 LLM job 加补投步——该 job 实跑 6–10 分钟，与 03:40 巡检派发**余量仅 13 秒**，加步必撞车（巡检会读到中间态）；② 让 LLM 直接拿 wiki 写权限——`~/.hermes/wiki` **非 git 仓库**、页无 `.bak`，写坏不可撤销。转正前置：wiki 上 git 或页级快照 + 产出页带 `auto-backfill` 标记 + 抽检 N 次。
3. **事后验证（hindsight 别凭感觉写）**：投递后跑一次 `hindsight_recall(<任务关键词>)`——**≥1 命中 → 不写**（每 6 轮自动捕获通常已覆盖，主动再 retain 只会造两份互相竞争的同一事实）；**0 命中 → 才补一次 retain**（写结论与判据，不写过程）。关键词取**唯一 token**（任务 slug），宽词会恒真。
4. **检测必须被看见**：巡检 rc 只落 `cron/output/` = 无人闭环（实测该 job 投递目标 `deliver="origin"` + **`origin=null`**，比 local 更糟：连回投对象都没有）。`FAIL 计数 + 首个档名` 必须并入晨报待办段（`daily_morning_report_v7.py` 的 `report_wiki_issues()`，复用同一调用点与 else 告警分支）或推送渠道。
   - **把「判据失败」与「投递失败」分开读**：cron 显示 `last_status=delivery_failed` 但 `failure_streak=0` → 脚本是绿的，只是消息没送出去（微信 iLink 会话过期是常态）。用户已裁决**不改通道机制**：失败不丢（全文落在 `~/.hermes/cron/output/<job_id>/`），改为**助手每次会话开头**扫一遗「近 24–30h 内 `last_status ∈ {delivery_failed, error}` 的任务」，把结论补报给用户，不要求人去翻日志。
   - **微信是「窗口可达」不是通/不通**：`hermes send -t weixin --json` 在用户最近发过消息的窗口内返回 `success=true` + `message_id`，窗口过期则 `iLink ... ret=-2 session not ready`（rc=1）。要证明「能送」必须贴 `message_id`，不能只贴 rc=0。

**投递真落盘的反向核对**（不看「我写了」，看前后差异）：投递前对一个特征串跑 `grep -rln <串> ~/.hermes/wiki | wc -l`，应 **0**；投递后应 **>0**。这两个数字就是投递证据，且顺手证明新页不是孤儿。

**判据上线铁律**（2026-09-29 教训 + 2026-10-14 复核加固）：同时量化**误报率与漏报率**；汇总行必须显式列出「跳过/未判定」的**分桶**计数；**做自指测试**（把本任务自己的档喂给新判据，期望「归档前 FAIL → 归档后 PASS」，能变红也要能变绿）；改动前后对同一窗口做**逐档 diff**，否则会漏掉语义回归（实测踩过：为修一个 P0 把 DONE 判定提前，冲掉了「部分完成不计入分母」语义）。

### 投递动作守则

- **写前校验**：先 `ls ~/.hermes/wiki/` 定位目标页（勿用默认 `~/wiki`）；带 frontmatter 的页面更新后 bump `updated`、保持 ≥2 `[[wikilinks]]`、tag 来自 SCHEMA taxonomy
- 写 inbox 文件时用模板：`# <YYYY-MM-DD> <主题>` + 结论/上下文/经验/后续
- **每次写入后追加 `~/.hermes/wiki/log.md`** 一条：`## [YYYY-MM-DD] update \| <文件>（内容摘要）`
- **汇报末尾固定行**：`📥 已沉淀：<路径> — <一句话>`；缺失 = 流程未闭环（用户可见，不靠自觉）
- 所有落盘文本不写无法溯源的模型归属（只写"用户确认 + MOA 评审执行"或明确日期）
```

- **引用数口径 = 命中「文件数」，不是「提及次数」**：同一份任务档里提 5 次仍只算 1 个引用。用提及次数会把「被反复提及的旧条目」算成高引用，从而错失退役候选。统计时用页面 slug 做子串匹配、逐文件计数。
- **退役路径可能整条不可用 —— 先验证再动手**：实测存在「零引用条目 = 0」的情况（每条都至少被 1 份任务档引用），此时「退役低引用条目」根本无处可退。遇到超标先跑一次引用统计确认候选数；**候选为 0 时不要反复压措辞**，直接进下面的交权路径。
  - ✅ **治本方案已存在：`wiki_index_add.py --auto-overflow`（2026-11-16 定稿落地，2026-11-17 实测可用）** —— 规格 = **单次计划、单次热层提交、超上限时自动降行（搬冷层）而不拒写**。**生产模式实测**：新行 +38（额度内）→ 不降行直接写入（终态 1585）；新行 **+88（会超）** → **自动降行 7 条共 211 tok**（cron清单/SQLite WAL/MOA幻觉/find~/vendor_401/默认模型/Q10口径）→ 终态 **1424/30 行（≤1600）** ✅；真实待补页 ×2 → 1586/1593 ✅ ⇒ **超上限不再撞墙**（自动补「全量表待登记」条目，检索入口不丢）。⇒ **遇「索引逼近上限」先查这条路，而不是先人工搬冷层**。
  - ⛔ **`--auto-overflow` 的副本验证是假阴性**（2026-11-17 实测坐实）：用 `--index PATH` 副本测它，**必然**报「龄期可信且不在冷层的候选只有 0 行 —— 候选耗尽仍不够」。**根因**：`_page_age_tag` 副本模式把 `_ovf.WIKI` 切到副本根 ⇒ `page_age_days` 的 `getmtime` 在副本里找不到 wiki 页文件 ⇒ 全部返回 `mtime-degraded` ⇒ `age_trustworthy` 判 False ⇒ **每一行都被排除**（实测复算：生产 tag=`mtime`/17.98 天 vs 副本 tag=`mtime-degraded`）。⇒ **正确验证法 = 生产模式 dry-run**（不加 `--commit`，实测 rc=0、三文件 sha 不变、行数不变）。⚠️ 这条同时意味着**「候选 0 行」的报错在副本里无意义**。
  - ✅ **超标时先查 `--auto-overflow` 这条治本路，而不是先人工搬冷层**（2026-11-12/13/14/15/17 实测复现并量化）
- ⛔ **「页内 0 命中的悬空行」不是坏锚点，而是**唯一检索入口** —— 方向搞反会**误删唯一入口**（2026-11-14 实测纠偏）：曾用「触发词在目标页正文 0 命中」判出 12 行「悬空」并称「自主可退 86 tok」—— **完全反了**。本文明文「**页内 0 命中的词条必须由载体页接住**」，否则永久失去检索入口 ⇒ 0 命中行 = 该词**只靠索引行**能找到 ⇒ **它是最该留的行**，该修的是**词**不是**行**；11-09 四席仲裁对 #6 的结论也是「触发词失真，**应修词而非退役**」。⇒ 判「能不能退役」前先问「**这个词除了索引行，还有别的找得到它吗**」。
- ⛔ **退役前置条件要逐词 grep，不能按报告字面照抄**（2026-11-14 实测真实缺陷）：11-09 退役 #28 时要求先下沉「看门狗盲区 / 日内峰值 / **采样频率**」，实测前两词已下沉、**「采样频率」全库 0 命中** ⇒ **检索入口静默丢失**。**根因是转述失真**：源页 L228 实际写「**每日单次采样**的看门狗会漏掉日内峰值」⇒ 报告的字面词页内根本不存在 → 下沉时按字面 grep **grep 不到就没登记**。⇒ **退役后必须做一次「被退役行的所有子坑词全库可寻」的反向核对**；且下沉时用**页内真实措辞 + 用户批准的原词并列登记**，两种写法都能检索到。
- ⛔ **「删同页同义重复词条」是可做的无损压缩**（2026-11-14 实测）：同一索引行的多个触发词指向**同一页**时，其中**同指一事**的词是同义重复（不是两个检索入口）⇒ 可下沉到全量表。实测把自建行的「门禁rc1假失败」（与同行「rc1被判失败」同指一事）下沉 ⇒ 索引 -7 tok、**页面不合并**、检索入口不丢。⚠️ 但**换触发词 = 改检索锚 ⇒ 属用户裁决**；自主可动的只有「**我自己行的**同义重复」。
- ⛔ **「合并自己的两页」要先看合并后行数**（2026-11-14 实测）：合并省 60 tok 看着划算，但两页合并后 **648 行**（本文阈值 >200 行应拆）⇒ **代价更大，不合并**。⇒ 腾空间的优先级：**下沉同义触发词 > 压缩描述列 > 搬冷层**；「合并页」不是杠杆。
- ⚠️ **中文关键词的批量检查一律用 Python，不用 shell 循环**（2026-11-14 实测）：`for w in 看门狗盲区 日内峰值 采样频率` 的变量在输出里变成乱码 ⇒ 差点把「已下沉」误读成「未下沉」。⇒ **写文件再跑，或用 `execute_code`**。
- **压前先量每项的真实收益，别信估算**：对每个候选改法跑一次 token 计量（改前 vs 改后的差值），只保留**实测正收益**的项；同值替换（改前改后词一样）收益为 0，写进去只会平白增加改动面与风险。

## 持续问题台账与消费侧闭环（v5，2026-09-13 起生效）

**背景**：日切片写入侧一直正常，但「持续问题」只是每天被 LLM 手抄一遍、无人消费——实测 main_net_amt 全 NULL 带病 13 天、估值停更 62 天、Coze job 缺失 73 天，全是「记录了却没人修」。修法不是「多读 wiki」，而是把状态类内容做成**可自证的台账 + 对账门禁 + 窄口呈现**。

### 三层结构与职责

| 层 | 文件 | 谁写 | 谁读 |
|---|---|---|---|
| 事实切片 | `concepts/*/YYYY-MM-DD.md` + `_latest.md` | wiki cron 03:30 | 晨报只读 `_latest.md` |
| **状态台账** | `<业务域>/持续问题台账.md` | 人（追加行）+ `wiki_issue_reconcile.py`（回写状态） | wiki cron、晨报 |
| 呈现 | 晨报「⚠️ 数据管线待办（wiki 台账）」段 | `report_wiki_issues()` | 用户 |

### 链接锚体检（2026-11-26 新增）

`wiki/index.md` 是**零 token 成本**的兜底检索层（不进热层预算），也是「页面从热层降进冷层后」最后的发现入口。

- **零成本层没有体检 ⇒ 链接断裂不触发任何门禁 ⇒ 必须主动扫。**
  实测：62 个 wikilink 里 **23 个（38%）指向不存在的页**。
- **「能解析」≠「解析对」**：`[[每日盘面]]` 能解析，但指向 `_archive/每日盘面.md` 这个 124 KB **归档孤儿页**，
  而活切片在 `concepts/每日盘面/` ⇒ **静默指错的危害 > 死链**（死链会报错，静默指错不会）。
- **改名/建页后必须同步三处**：正文 `[[wikilink]]` ＋ `index.md` ＋ **经验索引行**。
  只同步第一处不够（改名链只做了第一处 ⇒ index.md 的链接全断了）。
- **链接命名要统一**：裸名 / 带路径 / 带 `.md` / 带别名 混用 ⇒ 改名后极易失配。
  建议统一写成 `[[相对路径/页名.md]]`（含 `.md`、带相对路径）⇒ 解析无歧义。
- **写前先扫、写后先怀疑工具**：解析器自己会错。
  踩坑两次：① 对自带 `.md` 的链接去找 `X.md.md` ⇒ 23 条真悬空被渲染成 26 条；
  ② 自动匹配在「同日期多页」时会挑错（`20261011-MOA幻觉闸门` → 错挑 `20261011-D5补丁.md`）。
  ⇒ **每条悬空必须做存在性直查**；**映射表逐条 ground truth 人工核**，不信任模糊匹配。
- **改 index.md 的安全边界**：只改链接目标、描述文字一字不动（写后把 `[[...]]` 抹掉再逐行 diff）；
  **不碰** 03:30 cron 强制的逻辑指针 `[[每日盘面/_latest]]` / `[[日报归档/_latest]]`；
  不碰 `Queries 查询沉淀` 区；不碰任何人的热层索引行。
  备份 `index.md.bak-<日期>-fixlinks`。

## 铁律

1. **台账列固定 9 列**：`id│级别│问题│首次记录│状态│验证命令│最近验证│滞后天数│下一步动作`。
2. **只放「状态断言」（时变）；「历史事实」不入台账**。区分法：能被修复动作翻假的表述（「未修复/滞后 N 日」）是状态断言，必须带 `验证命令`；根因/修法这类不可变记录留在知识页，永不判腐坏。
3. **验证命令只认 exit code：rc=0 = 健康（已修复/不存在）**，不解析 stdout。写不出一行 shell 判据（含 rc 语义）的问题**不要进台账**——否则门禁大面积假阴/假阳。shell 里别扭的判据（JSON 解析、双源对账）收敛到 `~/.hermes/scripts/wiki_verify.py` 的子命令。
4. **判据必须先手工试跑再入库**，并按真实 schema 写：`<fund_flow_table>` 用 `date`（非 `trade_date`）、`<valuation_table>` 用 `run_date`/`data_as_of`（非 `batch_time`）、`<market_regime_table>`/`<price_table>` 用带横杠 `trade_date`/`date`、`<sector_flow_table>` 用无横杠 `20260911`（跨表比对要 `replace(x,'-','')` 归一）。
5. **失败安全**：verify_cmd 超时/异常 → 该条保持「待验证」，**不翻转**（防伪造「已修复」）。
6. **禁止人工回写状态**：修复发生后由对账脚本自动翻 `✅ 已修复`；人工只加行/改问题描述与下一步动作。
7. **log.md 的「持续问题」字段 = 对账脚本输出的最后一行原样复制**——禁止凭记忆手抄（手抄正是内容腐坏的源头）。
8. **编辑台账行一律用精确字符串替换，禁用 `patch` 类模糊匹配**：它会在表格行首重复一条 `|`（写成 `|| Q7 |`），而对账脚本按 `line.startswith("| Q")` 过滤 → **该行被静默跳过**：状态永不回写、条目在机器视角里消失，而人眼和 `diff` 都看不出来。改前先 `.bak-<日期>` + md5；改后必查三项：行首前缀为**单个** `|`、`awk -F'|' 'NR==<行号>{print NF-2}'` 列数 = 9、`grep -c '^||' <台账>` = 0。最终用**脚本自己的 `parse_rows(lines)`** 断言该 id 回到解析结果——手写复刻解析逻辑不算证据。修复另开一张卡，不顺手改。
   **新增行同样按结构编辑对待**：改完必须跑同一组三查 + `parse_rows` 断言（解析行数 = 旧行数 + 1、每行列数 = 9、无列数告警），因为「加了行」和「加的行能被消费」是两件事；且新判据必须**当前为红、根因修复后能转绿**（例：盯「断点之后废弃列是否重新有值」），写成当下即绿的判据等于加了一条永不生效的条目。判据本身要用单引号包 SQL、外层双引号包命令替换，风格与本表既有行保持一致，并实跑贴 rc。

8b. **机器解析的表有三条独立的损坏路径（不止 `patch` 模糊匹配这一条）** —— 索引 / 台账 / 触发词全量表 都由脚本按分隔符解析，任一路径损坏的后果相同：**整行被静默跳过**（人眼和 `diff` 都看不出）：
   - **路径① 模糊匹配**：行首多出一条 `|`（见铁律 8）。
   - **路径② 跨列字符串替换**：拿**跨列拼接串**（如把「值|避免」当一个整体）当替换目标时，匹配点可能落在**前一列末尾与本列之间的那个分隔符**上 → 结果改到了**相邻列**的内容（实测把 10 个页面名截短）。**规则：改表按 `split('|')` 后按列索引赋值，不要用跨列拼接串当替换目标。**
   - **路径③ split→strip→join 往返**：`|a|b|c|` 拆得 `['','a','b','c','']`；若先把每项 `strip()` 再 `'|'.join()`，**首尾会多出分隔符** → `||a|b|c||`。**规则：要么保留首尾空元素原样 join，要么手工拼 `'|'+'|'.join(cells)+'|'` 且 cells 已不含空首尾。**
   - **改完必查（四项）**：行首前缀为**单个** `|`、列数不变、`grep -c '^||'` = 0、用**消费方自己的解析函数**断言目标行回到解析结果。
   - **dry-run 必须与真脚本同代码路径**：只把写盘那一步拿掉的 dry-run，其残留校验扫的是**未改动的文件** → 必然报残留 → 误判脚本有 bug 而去改脚本。**规则：要么在副本目录实跑，要么让 dry-run 复用同一逻辑与同一份扫描列表。**
9. **判据必须跟着口径迁移，且与该条问题的本体一致**：列被废弃/替换后判据仍盯旧列 = 永久假红（诊断法：把同型判据施加于**已知最新鲜的表**，若它也 rc≠0，说明判据本身不可满足，而非数据有病）。反向的坑更隐蔽：判据测「数据是否存在」而问题本体在**代码**时，rc=0 只代表数据侧健康——必须在「下一步动作」写明剩余的代码侧动作，否则该条会「绿着带病」。
   **比「同型施加于新鲜表」更强的一条诊断法：判据可满足性要对照「产出该字段的代码」，不只对照数据。** 读一眼写入脚本就能证明某列**永远不会有值**（典型：写入行写死 `None,  # 无卖出数据，无法计算` → 该列在那个数据源里结构性不存在，且**无源可回填**）。这样的判据无论数据多新都不可满足，会让条目**永久 🔴**，并伪装成「没人修」。**判据写完先问：「有什么代码路径能让它变成假？」答不上来 = 判据设计错了，不是数据有病。**
10. **rc 判据别被 NULL 弄成 shell 语法错**（原第 10 条，内容保留）
11. **本体不可修复的外部限制 → 改写成「围栏判据」，不要留在不可满足的原条件上**：有些条目的本体是**上游数据源的结构性缺失**（该源根本不提供某一侧的分解 → 对应列在该源永远为空，且无源可回填）。这类条目的正确闭合形态**不是「把数据补上」**，而是三步：① **口径裁决**（定出唯一合法口径列）② **在生产代码里文档化该限制**（写清同列跨源/跨期语义不同、禁止跨期比较）③ **围栏判据**——把判据从「原条件成立」换成「围栏到位」，围栏判据至少含三条：**唯一合法口径列在断点前后全区间覆盖且 NULL 数为 0**（实测前后两段各 14,294,053 / 422,245 行全非空）／**消费端对已断供列的非注释引用数 = 0**（扫的是「实际 SELECT」，写侧与审计脚本不算引用，纯注释行要排除）／**限制说明在代码里可检出**（防止被静默删掉）。→ 判据表达的是「限制已被正确围住」，而不是「限制不存在」。
   ⚠️ **状态语义**：台账只有 ✅已修复 / 🔴未修复 两态。「已知限制且已围栏」用 ✅，并在**问题描述**里写明「方案 C（写入端统一）未做，属已知限制」；**不要**为了让状态变绿而手改状态字段（铁律 6：状态只由对账脚本翻）。
   ⚠️ **改判据不是「放宽判据」**：围栏判据要求的是「**围栏到位**」（引用数为 0、限制在文档里、唯一口径全覆盖），比原判据**更严**，不是把门槛降低。判据一旦写成永远为真的形状（如「该列有值」而该列永不有值），就是这条的假绿来源。
10. **rc 判据别被 NULL 弄成 shell 语法错**：无行时 `SUM(col)` 返回 NULL，`[ "" -gt 0 ]` 抛 `integer expression expected`（rc=2）。方向安全（非 0 仍当未修复）但不优雅——一律包 `IFNULL(SUM(...),0)`。
11. **shell 比较必须用 `test` 或 `[ ]` 包住**：裸写 `$(sqlite3 ... ) -ge $(sqlite3 ... )` 会被 shell 解析成「先执行 sqlite3，再把它的输出当命令运行」→ rc=127 `command not found`（看着像「sqlite3 坏了」）。正确写法 `test "$(sqlite3 ...)" -ge "$(sqlite3 ...)"`。⚠️ 同理**日期两侧都要归一**（`replace(x,'-','')`）——只归一一边会得到 `20261026` vs `2026-10-26`，抛 `integer expression expected`（rc=2）。**rc=2 与 rc=1 在「非 0 即未修复」口径下长得一模一样**，所以记录判据结果时必须写清**是哪一个**——「它变红了」远弱于「它按指定理由返回了 false」。
12. **判据从红翻绿时，先确认产出方还活着**：一条 rc 判据由红转绿，可能是「缺陷真被修了」，也可能是**产出证据的任务根本没跑**（job 被停用/未触发/上游断供），于是判据只是读到了陈旧产物。两种情况在台账上长得一模一样。**规矩**：翻绿时回答「证据的产生者还活着吗」——查产出它的那张表/文件的最近更新时间是否晚于修复时间、查产出它的 job 是否 `enabled` 且真的触发过。已修的判据要**留一条回归防护**（断言「不再出现该症状」），否则缺陷复发时无人发现。

### 落地件（本机实测）

```bash
python3 ~/.hermes/scripts/wiki_issue_reconcile.py             # 对账并回写（rc=0 翻 ✅，更新 最近验证/滞后天数）
python3 ~/.hermes/scripts/wiki_issue_reconcile.py --dry-run   # 只跑判据不回写
```

- 接线点：wiki cron prompt 第 6.5 步（03:30，紧接切片写入后）；晨报 `report_wiki_issues()` 读台账推 **🔴 优先 + 同级按滞后降序 ≤5 条**（纯文件读取，0 LLM 成本）。
- **窄口呈现**：只推最老的几条 + 字段「下一步动作」，其余折叠为「另有 N 条」；周日/周一简化版晨报不推（用户偏好周末不报管线问题）。
- **消费链健康内建**：消费方读不到 wiki 时必须**显式告警**（如晨报输出「⚠️ Wiki 消费链异常」），不得静默降级——否则消费链断掉无人知晓。

### 首轮执行评审加固（2026-09-13，5 worker + 仲裁后必修）

以下每条都是实测缺陷换来的，落地时必须照做：

1. **消费方只测「存在+非空」会漏掉停跑**：cron 停了 3 天，旧 `_latest.md` 仍可读、仍静默输出。必须加**新鲜度判据**（文件 mtime 或切片日期超 N 天 → 视同读取失败走告警分支）；台账同理（陈旧 = 对账步没跑）。
2. **每个消费模块都要有自己的告警分支**：只保护了 A 模块、新加的 B 模块忘了 else，等于把同一个病复制一遍（本次实测：`report_wiki_latest()` 有 else，旁边新写的 `report_wiki_issues()` 没有）。新增消费点时必须同步补告警。
3. **跨表比日期不要拿另一张数据表当基准**：`<leader_table>.MAX` vs `<price_table>.MAX` 在两张表同时停更时误报「已修复」。正确做法是与**交易日历**比，且**必须加 `AND cal_date <= strftime('%Y%m%d','now','localtime')`**——否则 `MAX(cal_date) WHERE is_open=1` 会返回**未来日期**（实测 20261231）造成永久假报警。另注意 `<leader_table>.trade_date` 是带横杠、`cal_date` 是无横杠，需 `replace(x,'-','')` 归一。
4. **verify_cmd 是只读断言**：台账里的「验证命令」会被 `bash -lc` 执行，而台账可被 LLM/人改写 → 加**危险指令黑名单**（`rm/mv/dd/sudo/curl/重定向` 等）拒执行并保持原状态。用黑名单而非白名单，保留判据可自由扩展的能力；拦截信息必须落进「说明」列（待人工复核），不得静默。
5. **失败安全要覆盖解码异常**：`subprocess.run(text=True)` 默认 `errors='strict'`，单条命令吐非 UTF-8 字节 → 整轮对账 `UnicodeDecodeError` 崩掉（违背自身「失败安全」设计）。用 `errors='replace'` + 兜底 `except Exception`。
6. **解析失败不得静默跳过**：列数≠9 或单元格含 `|`（未转义）会让整行被丢弃——「条目消失」会被误读为「已解决」。应报错或标警告。
7. **判据要防「自愈假阳性」**：把每天自动跑的任务（如 <rotation_table> 生成 <leader_table>）列为「7 日翻转」候选，会被零人工动作的自动恢复满足，得出「触达→修复成立」的错误结论。**只有依赖人工动作的条目才算证据**，自动恢复记「自愈样本」不计入。
8. **日期基准不得向前取「今天」（盘前窗口必假阳性）**：判据写成 `表.MAX(date) == MAX(cal_date) WHERE is_open=1 AND cal_date<=今天` 时，03:30 对账跑在开盘前——**当日任何数据都不存在**（管线 18:00~20:30 才写），于是每个交易日盘前必然 rc≠0，形成永久 🔴 假阳性。正确基准是**上一个已完成交易日**（`cal_date < 今天`）或**改对另一张同期数据表**（如 `<rotation_table>`）比对。**验证方法**：把可疑判据同型施加于**已知最新鲜的表**（如 `<price_table>`），若它也 rc≠0，则判据本身不可满足，而非数据有问题。此坑与第 3 条（未来日期）互为镜像：一条向前取未来、一条向前取当天，写判据时必须显式声明「基准日期 = 哪一个已收盘交易日」。

### 反形式主义判据（机制可被证伪）

上线后 7 个自然日内，台账「可机器闭环」条目须 **≥1 条状态翻转**；0 条 → **回滚呈现段**（保留对账门禁，它至少消灭了状态腐坏）。外部依赖类（如 <vendor_c> 口径缺数据）豁免，但要写清豁免理由。

### 空壳层处理

长期 0 文件的层（entities/comparisons/raw）**标 deprecated 并从 SCHEMA 移除描述**，不要「待补」——消费闭环没跑通前补实体页仍是只写不读。用一张「目录分层（活跃/deprecated）」表做结构权威源。

### index.md Template

Choose the organizational scheme based on wiki shape:

**Single-domain / type-organized wikis** — section by page type:
```markdown
# Wiki Index

> Content catalog. Every wiki page listed under its type with a one-line summary.
> Read this first to find relevant pages for any query.
> Last updated: YYYY-MM-DD | Total pages: N

## Entities
<!-- Alphabetical within section -->

## Concepts

## Comparisons

## Queries
```

**Multi-domain wikis** (or wikis with pre-existing content) — section by domain:
```markdown
# Wiki Index

> Content catalog. Every wiki page listed under its domain with a one-line summary.
> Read this first to find relevant pages for any query.
> Last updated: YYYY-MM-DD | Total pages: N

## [Domain 1]

## [Domain 2]
```

Domain sections list pages with `[[wikilinks]]` + one-line summary. Cross-domain
pages (e.g., methodology) can get their own section or be noted under relevant domains
with a reference pointer.

**Scaling rule:** When any section exceeds 50 entries, split it into sub-sections
by first letter or sub-domain. When the index exceeds 200 entries total, create
a `_meta/topic-map.md` that groups pages by theme for faster navigation.

### log.md Template

```markdown
# Wiki Log

> Chronological record of all wiki actions. Append-only.
> Format: `## [YYYY-MM-DD] action | subject`
> Actions: ingest, update, query, lint, create, archive, delete
> When this file exceeds 600 lines, rotate: move the oldest whole sections into log/YYYY-MM-DD.md
> ⚠️ **执行方式**：跑 `python3 ~/.hermes/scripts/wiki_log_rotate.py --commit`（默认 dry-run 不写盘）。
>   **不要手写分片** —— 脚本保证「完整小节为原子 + 命名取首节日期 + 幂等 + 备份」；手切会切断小节导致归属日期错乱（假绿）。
> shards (shard name = its first section's date), keeping log.md ≤600 lines. Never split a section.

## [YYYY-MM-DD] create | Wiki initialized
- Domain: [domain]
- Structure created with SCHEMA.md, index.md, log.md
```

## 读侧协议 R1–R5（2026-09-13 MOA 6 席评审定稿〔有效 4/6〕起生效）

**目的**：补齐消费侧的主动检索入口——Agent 接到多步任务时先查 wiki 过往经验，避免重犯已记录坑、重问已归档结论。与窄口入口 `~/.hermes/wiki/经验索引.md` 配套使用。

- **R1 触发（条件化，非每次）**：Agent 接到 **≥3 步任务**时，在 task-handoff 建档的同一步骤**调用读侧路由脚本**（不要手写 grep）：
  ```bash
  ~/.hermes/hermes-agent/venv/bin/python3 ~/.hermes/scripts/wiki_lookup.py "<触发词>"
  ```
  路由顺序 **热层 → 冷层 → 全量表（仅结构化下沉记录）**，命中即停；输出 = 来源标记 + 行号 + 页面路径 + 该行文本；**未命中 → 非零退出**（此时才考虑打开页面正文）。
  命中即打开对应页面。豁免（不查）：单步操作、纯查询/事实问答、同一任务内追问、与 wiki 领域无交集的任务。
  - ⛔ **为什么必须用脚本、不能只读热层**（2026-11-15 实测）：冷层已真实在用（11-14 搬 2 行、本轮再搬 4 行）。实测**只读热层**时，已搬走的 **6 个主题命中 0/6**；而审计（`wiki_deposit_audit.py` L521 用两层拼接）与门禁（`wiki_index_budget_check.sh` 只报行数）**都判绿** ⇒ **「审计绿」不等于「agent 找得到」**。
  - ⛔ **不要用裸 grep 代替脚本**（实测）：裸 grep 单次输出 **73–307 tok**（噪声大，且会命中「索引保留锚点的实况」这类**语义相反**的行 —— 那张表的表头是「| 页面 | 索引实际保留的锚点 |」，语义 = 那些锚点**仍在热层**，与「已下沉」相反）；脚本单次输出 **60–73 tok** 且只返回结构化记录行。
  - ⛔ **不要依赖「冷层页头写了『找不到再 grep 本页』」** —— 那只是一行文字，**无任何强制机制**（无 cron、无脚本、R1 无此步），agent 看不到它。
- **R2 必查域与显式关键词**（命中任一即视为「有交集」）：业务系统、`<db_file>`、表名（`<fund_flow_table>`/`<leader_table>`/`<valuation_table>`/`<market_regime_table>`/`<sector_flow_table>`/`<price_table>`/`<watchlist_table>`）、cron/crontab、脚本、备份/恢复、沙箱/权限、MOA、评审、多模型、`worker-*`、kanban、skill、Coze、task-handoff、wiki 自身。
- **R3 预算**：单任务检索 ≤3.5K token。**R1 路由脚本单次输出 60–73 tok**（实测），命中即停、不展开页面 → 成本可控；未命中时脚本 rc=1，**此时不得改用裸 grep 扫全量表**（实测 73–307 tok 且会引入语义相反的假命中），而是直接判定「未命中」并继续；超预算降级为「只跑一次路由脚本、不展开任何页面」。索引页本身 ≤1600（热层口径，留 ≥10% 余量；tiktoken o200k 实测，禁用字符启发式；每次维护补行后复测）。
- **R4 可证伪判据（滚动 7 日窗口，2026-09-29 起改为常驻）**：每 7 个自然日自动复评一次，**不再写死到期日**（原「至 2026-09-20」写法逾期 9 日无人复评，属结构性缺陷）：
  - F1 重犯已记录坑（**仅当未查才算失败**——查了但未命中不算）
  - F2 重问已归档评审结论
  - F3 零触发（期间 ≥3 次 ≥3 步任务而按上述命令统计为 0）
  - F4 查而无用（≥5 次查阅〔按上述命令统计〕、0 次影响决策）
  - 任一成立 → 回滚：删索引页 + 删本节 + 撤销 index/log 指针。
  - **复评动作**：每 7 日读 `~/.hermes/wiki/经验索引.md` 与本节，跑 F3/F4 统计命令，结论写回本页并 bump `updated`；**F1 已有半自动观测手段**（2026-10-14 起）：巡检汇总行输出「F1 同页候选」——同一窗口内多个已判档引用了**同一经验页**的对，提示可能同根因重复，**只列候选不判 FAIL**（关键词聚类假阳率高，人工判真伪）；**F2 仍是人工**：`session_search` 检索同主题重复提问 + 人工登记，本页如实标注「非自动」，不得当作已覆盖。
  - **首轮终评（2026-09-29）**：F1/F2 **当时无观测手段**（协议未定义如何测「重犯/重问」→ 观测缺口，2026-10-14 已补 F1 半自动候选、F2 维持人工）；F3 不成立（该日协议生效后任务档 29 个、留痕 10 行 > 0）；F4 不成立（痕迹多数注明对任务的影响）→ **判定保留协议**，由一次性判据转滚动窗口。
  - **已知观测缺口（勿当成通过）**：留痕覆盖率实测偏低（2026-09-29：协议生效后 29 档仅 7 档留痕，≤24%）→ 覆盖率是**过程指标，不等于省 token**；真正的结果指标用「痕迹行含具体影响的比例」，可用 `grep -rhE '^- WIKI-READ: [^<]' ~/.hermes/tasks/*.md | grep -cE '影响|本任务|据此'` 近似。

#### 判据上线铁律：误报率与**漏报率**必须同时量化（2026-09-29 实测教训）

沉淀巡检首版把**误报率**从 81% 压到 0%、三态齐备、行首锚定——看着合格，随即上线。
但**误报率 0% 不代表可信**：同一脚本的状态行正则只认 `-`/`*` 开头，而真实写法有 5 种
（`- 状态：` / `> 状态：` / `## 状态：` / `> **任务状态：**` / `创建: X | 状态：Y`）。
实测 47 档里 **35 档（74%）取不到状态 → 全判 SKIP → 已标 ✅ 完成的任务被静默跳过、永不审计**，
其中 11 档历史真漏此前完全不可见；修好后第一次跑就抓出 12 档（含本任务自己的档）。

**三条铁律**：
1. 上线前**同时**量化 `误报率` 与 `漏报率`。只报其中一个 = 未验证（「误报 0%」是最容易让人放心的假安全感）。
2. 「跳过/未判定」档数必须**显式出现在汇总行**（本例单列 `SKIP(no-status)`），禁止用 `SKIP` 这类中性词
   把盲区混进「正常跳过」；盲区 ≥ 判检数时须打印警戒行——否则 PASS 只代表在判检的那几档没漏，**覆盖面没被量化**。
3. **最便宜的漏报检测 = 自指测试**：拿「本任务自己的档」喂给自己写的判据跑一遍。

推论：凡「跳过 N 档」的口径，都要追问**「跳过」的定义是谁定的**、真实格式有几种。
- **R5 检索痕迹（使 F3/F4 可测）**：每次读侧动作在本任务档 `~/.hermes/tasks/<日期>_<名>.md` 的「关键上下文」记一行，行首锚定格式 `- WIKI-READ: <页面> → <影响>`（示例中 `<页面>` 为占位符，实录时替换为实际页面名）；F3/F4 按上述命令统计：`grep -rhE "^- WIKI-READ: [^<]" ~/.hermes/tasks/*.md | wc -l`（`^- ` 锚定行首，`[^<]` 排除占位符形式，使定义说明文字不被计数）。

## Core Operations

### 1. Ingest

When the user provides a source (URL, file, paste), integrate it into the wiki:

① **Capture the raw source:**
   - URL → use `web_extract` to get markdown, save to `retrospectives/`（**若仓库 SCHEMA 声明 `raw/` 为 deprecated——本机主库 `~/.hermes/wiki` 已声明——一律落 `retrospectives/`，不要重建 raw/ 孤儿目录**）
   - PDF → use `web_extract` (handles PDFs), save to `raw/papers/`
   - Pasted text → save to appropriate `raw/` subdirectory
   - Name the file descriptively: `retrospectives/karpathy-llm-wiki-2026.md`
   - **Add raw frontmatter** (`source_url`, `ingested`, `sha256` of the body).
     On re-ingest of the same URL: recompute the sha256, compare to the stored value —
     skip if identical, flag drift and update if different. This is cheap enough to
     do on every re-ingest and catches silent source changes.

② **Discuss takeaways** with the user — what's interesting, what matters for
   the domain. (Skip this in automated/cron contexts — proceed directly.)

③ **Check what already exists** — search index.md and use `search_files` to find
   existing pages for mentioned entities/concepts. This is the difference between
   a growing wiki and a pile of duplicates.

④ **Write or update wiki pages:**
   - **New entities/concepts:** Create pages only if they meet the Page Thresholds
     in SCHEMA.md (2+ source mentions, or central to one source)
   - **Existing pages:** Add new information, update facts, bump `updated` date.
     When new info contradicts existing content, follow the Update Policy.
   - **Cross-reference:** Every new or updated page must link to at least 2 other
     pages via `[[wikilinks]]`. Check that existing pages link back.
   - **Tags:** Only use tags from the taxonomy in SCHEMA.md
   - **Provenance:** On pages synthesizing 3+ sources, append `^[retrospectives/source.md]`
     markers to paragraphs whose claims trace to a specific source.
   - **Confidence:** For opinion-heavy, fast-moving, or single-source claims, set
     `confidence: medium` or `low` in frontmatter. Don't mark `high` unless the
     claim is well-supported across multiple sources.

⑤ **Update navigation:**
   - Add new pages to `index.md` under the correct section, alphabetically
   - Update the "Total pages" count and "Last updated" date in index header
   - Append to `log.md`: `## [YYYY-MM-DD] ingest | Source Title`
   - List every file created or updated in the log entry

⑥ **Report what changed** — list every file created or updated to the user.

A single source can trigger updates across 5-15 wiki pages. This is normal
and desired — it's the compounding effect.

### 2. Query

When the user asks a question about the wiki's domain:

① **Read `index.md`** to identify relevant pages.
② **For wikis with 100+ pages**, also `search_files` across all `.md` files
   for key terms — the index alone may miss relevant content.
③ **Read the relevant pages** using `read_file`.
④ **Synthesize an answer** from the compiled knowledge. Cite the wiki pages
   you drew from: "Based on [[page-a]] and [[page-b]]..."
⑤ **File valuable answers back** — if the answer is a substantial comparison,
   deep dive, or novel synthesis, create a page in `queries/` or `comparisons/`.
   Don't file trivial lookups — only answers that would be painful to re-derive.
⑥ **Update log.md** with the query and whether it was filed.

### 3. Lint

When the user asks to lint, health-check, or audit the wiki:

① **Orphan pages:** Find pages with no inbound `[[wikilinks]]` from other pages.
```python
# Use execute_code for this — programmatic scan across all wiki pages
import os, re
from collections import defaultdict
wiki = "<WIKI_PATH>"
# Scan all .md files in entities/, concepts/, comparisons/, queries/
# Extract all [[wikilinks]] — build inbound link map
# Pages with zero inbound links are orphans
```

② **Broken wikilinks:** Find `[[links]]` that point to pages that don't exist.

③ **Index completeness:** Every wiki page should appear in `index.md`. Compare
   the filesystem against index entries.

④ **Frontmatter validation:** Every wiki page must have all required fields
   (title, created, updated, type, tags, sources). Tags must be in the taxonomy.

⑤ **Stale content:** Pages whose `updated` date is >90 days older than the most
   recent source that mentions the same entities.

⑥ **Contradictions:** Pages on the same topic with conflicting claims. Look for
   pages that share tags/entities but state different facts. Surface all pages
   with `contested: true` or `contradictions:` frontmatter for user review.

⑦ **Quality signals:** List pages with `confidence: low` and any page that cites
   only a single source but has no confidence field set — these are candidates
   for either finding corroboration or demoting to `confidence: medium`.

⑧ **Source drift:** For each file in `raw/` with a `sha256:` frontmatter, recompute
   the hash and flag mismatches. Mismatches indicate the raw file was edited
   (shouldn't happen — raw/ is immutable) or ingested from a URL that has since
   changed. Not a hard error, but worth reporting.

⑨ **Page size:** Flag pages over 200 lines — candidates for splitting.

⑩ **Tag audit:** List all tags in use, flag any not in the SCHEMA.md taxonomy.

⑪ **Log rotation:** If log.md exceeds 600 lines, run `python3 ~/.hermes/scripts/wiki_log_rotate.py --commit`
   (never hand-edit shards — the script guarantees whole-section atomicity + idempotency + backup),
   rotating the oldest whole sections into
   log/YYYY-MM-DD.md shards (shard name = its first section's date; never split a section).

⑫ **Report findings** with specific file paths and suggested actions, grouped by
   severity (broken links > orphans > source drift > contested pages > stale content > style issues).

⑬ **Append to log.md:** `## [YYYY-MM-DD] lint | N issues found`

## Working with the Wiki

### Searching

```bash
# Find pages by content
search_files "transformer" path="$WIKI" file_glob="*.md"

# Find pages by filename
search_files "*.md" target="files" path="$WIKI"

# Find pages by tag
search_files "tags:.*alignment" path="$WIKI" file_glob="*.md"

# Recent activity
read_file "$WIKI/log.md" offset=<last 20 lines>
```

### Bulk Ingest

When ingesting multiple sources at once, batch the updates:
1. Read all sources first
2. Identify all entities and concepts across all sources
3. Check existing pages for all of them (one search pass, not N)
4. Create/update pages in one pass (avoids redundant updates)
5. Update index.md once at the end
6. Write a single log entry covering the batch

### Archiving

When content is fully superseded or the domain scope changes:
1. Create `_archive/` directory if it doesn't exist
2. Move the page to `_archive/` with its original path (e.g., `_archive/entities/old-page.md`)
3. Remove from `index.md`
4. Update any pages that linked to it — replace wikilink with plain text + "(archived)"
5. Log the archive action

### Obsidian Integration

The wiki directory works as an Obsidian vault out of the box:
- `[[wikilinks]]` render as clickable links
- Graph View visualizes the knowledge network
- YAML frontmatter powers Dataview queries
- The `raw/assets/` folder holds images referenced via `![[image.png]]`

For best results:
- Set Obsidian's attachment folder to `raw/assets/`
- Enable "Wikilinks" in Obsidian settings (usually on by default)
- Install Dataview plugin for queries like `TABLE tags FROM "entities" WHERE contains(tags, "company")`

If using the Obsidian skill alongside this one, set `OBSIDIAN_VAULT_PATH` to the
same directory as the wiki path.

### Obsidian Headless (servers and headless machines)

On machines without a display, use `obsidian-headless` instead of the desktop app.
It syncs vaults via Obsidian Sync without a GUI — perfect for agents running on
servers that write to the wiki while Obsidian desktop reads it on another device.

**Setup:**
```bash
# Requires Node.js 22+
npm install -g obsidian-headless

# Login (requires Obsidian account with Sync subscription)
ob login --email <email> --password '<password>'

# Create a remote vault for the wiki
ob sync-create-remote --name "LLM Wiki"

# Connect the wiki directory to the vault
cd ~/wiki
ob sync-setup --vault "<vault-id>"

# Initial sync
ob sync

# Continuous sync (foreground — use systemd for background)
ob sync --continuous
```

**Continuous background sync via systemd:**
```ini
# ~/.config/systemd/user/obsidian-wiki-sync.service
[Unit]
Description=Obsidian LLM Wiki Sync
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/path/to/ob sync --continuous
WorkingDirectory=/home/user/wiki
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now obsidian-wiki-sync
# Enable linger so sync survives logout:
sudo loginctl enable-linger $USER
```

This lets the agent write to `~/wiki` on a server while you browse the same
vault in Obsidian on your laptop/phone — changes appear within seconds.

## Pitfalls

- **Never modify files in `raw/`** — sources are immutable. Corrections go in wiki pages.
- **Always orient first** — read SCHEMA + index + recent log before any operation in a new session.
  Skipping this causes duplicates and missed cross-references.
- **Always update index.md and log.md** — skipping this makes the wiki degrade. These are the
  navigational backbone.
- **Don't create pages for passing mentions** — follow the Page Thresholds in SCHEMA.md. A name
  appearing once in a footnote doesn't warrant an entity page.
- **Don't create pages without cross-references** — isolated pages are invisible. Every page must
  link to at least 2 other pages.
- **Frontmatter is required** — it enables search, filtering, and staleness detection.
- **Tags must come from the taxonomy** — freeform tags decay into noise. Add new tags to SCHEMA.md
  first, then use them.
- **Keep pages scannable** — a wiki page should be readable in 30 seconds. Split pages over
  200 lines. Move detailed analysis to dedicated deep-dive pages.
- **Ask before mass-updating** — if an ingest would touch 10+ existing pages, confirm
  the scope with the user first.
- **Initialize with a content scan** — before creating directories and schema, check if the
  target path already has markdown files. Users may have a loose collection of notes there.
  Read them, catalog them into the initial index, and preserve their organizational scheme
  alongside the formal structure. Forgetting this step leaves existing knowledge orphaned.
- **Rotate the log** — when log.md exceeds 600 lines, run `python3 ~/.hermes/scripts/wiki_log_rotate.py --commit`
  (never hand-edit shards; the script guarantees whole-section atomicity + idempotency + backup),
  moving the oldest whole sections into
  `log/YYYY-MM-DD.md` shards (shard name = its first section's date; never split a section).
  (The lint step already checks log size — don't duplicate that check.)
- **Handle contradictions explicitly** — don't silently overwrite. Note both claims with dates,
  mark in frontmatter, flag for user review.

## Related Tools

[llm-wiki-compiler](https://github.com/atomicmemory/llm-wiki-compiler) is a Node.js CLI that
compiles sources into a concept wiki with the same Karpathy inspiration. It's Obsidian-compatible,
so users who want a scheduled/CLI-driven compile pipeline can point it at the same vault this
skill maintains. Trade-offs: it owns page generation (replaces the agent's judgment on page
creation) and is tuned for small corpora. Use this skill when you want agent-in-the-loop curation;
use llmwiki when you want batch compile of a source directory.
