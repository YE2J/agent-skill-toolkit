---
name: project-evaluation
license: MIT
description: Evaluate third-party open-source projects for installation necessity, tech-stack compatibility, and value to the existing quantitative system. Produces structured multi-dimensional assessments with cross-group summaries.
category: research
triggers:
  - "evaluate project"
  - "安装必要性评估"
  - "项目分析"
  - "借鉴价值评估"
  - "开源项目评估"
---

# Project Evaluation Skill

Use this skill when the user asks you to analyze one or more GitHub (or other) open-source projects for fit, compatibility, and potential adoption within their existing system (especially the `<PROJECT_DIR>/` A-share quantitative framework).

## Tiered Fallback Strategy for Fetching Project Info

When `web_extract` / `web_search` fail (FIRECRAWL_API_KEY unset, Portal Tool Gateway inactive, billing exhausted) and browser tools are unavailable:

### Tier 0: GitHub Search API (project discovery)

Best for **finding projects by keyword** before evaluating any single one. Returns machine-readable JSON with stars, description, language, topics, and license — no HTML parsing needed.

```bash
# Search repos by name/keyword, sorted by stars
curl -sL --connect-timeout 5 --max-time 10 \
  -o /tmp/gh_search.json \
  "https://api.github.com/search/repositories?q=task-router+in:name&sort=stars&order=desc&per_page=10"

# Then browse with read_file:
read_file(path='/tmp/gh_search.json', limit=100)
# Use offsets to scroll through JSON results
```

**Key query parameters:**
- `q=term+in:name` — search in repo name only (most precise)
- `q=term+in:name,description` — search name + description
- `q='"exact-phrase"'` — exact match
- `sort=stars&order=desc` — sort by popularity
- `per_page=10` — max 100 results per page

**GitHub raw README (once you've identified the project):**

### Tier 1: Raw GitHub README via curl
```bash
curl -sL --max-time 10 "https://raw.githubusercontent.com/{owner}/{repo}/main/README.md"
# Fallback to master branch:
curl -sL --max-time 10 "https://raw.githubusercontent.com/{owner}/{repo}/master/README.md"
# For non-Main/master branches:
curl -sL --max-time 10 "https://raw.githubusercontent.com/{owner}/{repo}/refs/heads/{branch}/README.md"
```

### Tier 2: GitHub HTML scraping for page metadata
```bash
curl -sL --max-time 10 "https://github.com/{owner}/{repo}" | grep -i 'description\|readme\|about'
```
Extract the `<meta name="description">` tag for the project description.
From the embedded JSON in the page (inside `<script type="application/json" data-target="react-app.embeddedData">`), extract `tree.items` for repo file listing and `overviewFiles` for rendered README HTML.

### Tier 3: Branch discovery
Try common branches in order: `main`, `master`, check GitHub page for `refInfo.name` in embedded JSON.

### Pitfalls
- **macOS system python3 triggers xcode-select** — importing certain stdlib modules on a machine without Xcode CLI tools causes `xcode-select: error`. This breaks pipe chains like `curl | python3`. **Fix:** use `curl -o /tmp/file.json` to save, then browse with `read_file` or use a virtualenv python instead.
- **macOS grep** lacks `-P` flag — use `grep -E` with basic patterns or `python3` with `re` instead.
- **Security scan** blocks `curl | python3` pipelines on high-risk signals. Redirect to temp files: `curl ... -o /tmp/foo && python3 -c "..."` or approve the pipe via `/approve`.
- **GitHub Search API** unauthenticated rate limit is ~10 req/min, 60 req/hr. For heavy discovery paginate with `&page=N`; for README content use raw.githubusercontent.com instead.
- **Empty README** — fall back to GitHub HTML page's `<meta name="description">` tag or Chinese `README.zh.md` variants.

## Evaluating Third-Party Agent Skills (Skills Hub & GitHub Collections)

Use when the user points at a **skill collection repo** (high-star `awesome-*`, `agentic-*`, `anthropics/skills`, etc.) or asks "这个 skills 库适合我吗".

### Step 1: Probe the Skills Hub CLI FIRST (works even when web/GitHub are down)

The Hermes Skills Hub CLI is a local, network-independent path that aggregates **~88K skills** from three sources: `official` (Nous), `clawhub` (OpenClaw community), and `skills.sh` (an index of GitHub skill repos). Verified working 2026-08 even when web_search and GitHub API both failed:

```bash
hermes skills search <keyword>      # e.g. repo name, topic, partial name ("awesome", "agentic")
hermes skills browse                # full catalog (page 1/4400)
hermes skills inspect <identifier>  # preview a skill WITHOUT installing
hermes skills install <id-or-url>   # install (hub id OR direct https://.../SKILL.md)
hermes skills tap add <repo>        # add an entire GitHub repo as skill source
hermes skills check / update        # refresh outdated hub skills
```

**Key facts:** skills.sh indexes repos AND their individual skills, so a name search returning 0 results does NOT mean the collection is absent from the Hub — the index stores `owner/repo/skill-name` paths, which a name search does not match. Probe the path directly before concluding anything:

```bash
hermes skills inspect <owner>/<repo>/<skill-name>   # frontmatter + body preview, no install
```

One successful `inspect` answers three questions at once: the skill is installable on Hermes, its `compatibility:` line names the CLIs/runtimes it needs, and its `description` shows whether it auto-activates or is explicit-invocation-only (`$skill-name` in Codex/Cursor, which maps to Hermes `/skill-name` — verified in `cli.py::_run_skill_slash_command`). Only when the direct path probe fails is the collection genuinely unindexed — then fall back to raw GitHub (Tier 1).

### Step 1.5: Probe the LOCAL machine before ranking anything

Stars and activity say a project is alive, not that it can run here. Collect the local constraints in one pass and treat them as first-class elimination criteria — a candidate blocked by the environment is **eliminated with its probe line as evidence**, never downgraded to "medium fit":

```bash
docker --version; docker info >/dev/null 2>&1 && echo "daemon: RUNNING" || echo "daemon: ABSENT"
node -v; python3 -V
for c in claude codex cursor opencode; do printf "%s: " $c; which $c 2>/dev/null || echo "-"; done
ls -d ~/.claude ~/.codex 2>/dev/null
grep -oE "^[A-Z_]*API_KEY" ~/.hermes/.env | sort -u    # names only, never values
```

Then read the candidate's own README `Prerequisites` plus the `compatibility:` line of any bundled skill, and apply these gates in order:

| Gate | Blocker signal | Typical victims |
|---|---|---|
| Container-first | README requires Docker/compose and no daemon is present | BI / text-to-SQL platforms that ship a web UI |
| Infra depth | Java + Gradle + CDK + cloud-account provisioning for a local need | enterprise ontology / governance stacks |
| **Foreign LLM backend** | the tool's own LLM calls run through a *local Claude Code / Codex session* or an Anthropic/Vertex key the user does not hold | agent-oriented data-context tools built for coding-agent subscriptions — an OpenAI-compatible key of the user's own does NOT satisfy them |
| Warehouse assumption | "sits on top of your warehouse", dbt/MetricFlow integration, MDX/OLAP | dbt-semantic tools, OLAP cubes |
| Runtime floor | `requires-python` above the system interpreter | modern Python libs on an older system Python — use the Hermes venv interpreter instead of installing another Python |
| Overlap | duplicates an installed capability (memory provider, wiki, document pipeline) | agent-memory projects, note-taking apps |

Two habits that pay off:
- **Grep the README for the backend section, not the feature list.** The line naming LLM/embedding providers decides feasibility for this user's key set; the feature list only decides appeal.
- **Report the probe as the evidence.** "Needs Docker; `docker: command not found`" is a verdict the user can act on — "compatibility concerns" is not.

### Step 2: Suitability framework for skill collections

| Check | Question | Typical result for this user |
|-------|----------|------------------------------|
| 定位错位 | Is it general-purpose while the user's need is vertical? | Collections target EN/dev crowd; A-share/<vendor_c>/TDX/Chinese-ecosystem coverage ≈ 0 |
| 重复度 | Compare against `skills_list` — already-covered classes | Office/doc/dev/quant classes already covered by self-built skills |
| 格式兼容 | Claude Code SKILL.md — check frontmatter + required CLIs | Many require CLIs not installed; verify before install |
| 用法 | Reference vs install | Read as best-practice reference; scenario-driven install only, `inspect` first |
| 预期 | How many are actually worth installing? | Expect ≤5 from any large collection, usually 0–2 |

**Pitfalls**
- NEVER batch-install a whole collection — it pollutes the local skill index and future context.
- NEVER `tap add` a repo without `inspect`ing its skills first.
- High-star ≠ compatible: stars measure popularity among a different audience, not fit with this user's system.
- The user's own battle-tested skills (a-share-*) usually beat community skills for their pipeline; external skills are idea sources, not drop-in replacements.

### Step 3: Install-and-verify loop — the user's keep/delete gate

Evaluation does NOT end at a verdict table. For tools that pass the duplication check (incremental capability) and are low-cost to install, the expected next move is: **install → test with real content → verify → keep or delete**. Verified workflow (OfficeCLI, 2026-08):

1. **Install the fastest path**: `npm install -g <pkg>` (~4s) over `brew install` (hung on index update, timed out at 300s).
2. **Locate the binary**: `npm root -g` → this user's global is `~/.npm-global`, bin NOT on the current session PATH (already in `~/.zshrc` for new shells). Use full path `~/.npm-global/bin/officecli` or `export PATH="$PATH:~/.npm-global/bin"` in-session.
3. **Test with REAL content — Chinese matters**: create PPT with Chinese title/body + A-share stock codes; `officecli view <file> outline` to confirm structure.
4. **Render and SEE the result** (the core differentiator vs blind python-docx):
   - `officecli view <file> html > out.html` → grep the Chinese text to confirm content integrity
   - `officecli view <file> screenshot -o out.png` → then `vision_analyze` the PNG for 中文清晰度/乱码/排版/配色
5. **Install the tool's SKILL.md into Hermes** so future sessions auto-use it:
   ```bash
   curl -sL <SKILL_URL> -o /tmp/skill.md   # -L follows 301 (e.g. officecli.ai/SKILL.md → cloudflare redirect)
   mkdir -p ~/.hermes/skills/<name> && cp /tmp/skill.md ~/.hermes/skills/<name>/SKILL.md
   ```
   Verify frontmatter has `name:` + `description:` (Hermes-compatible standard). Note: URL-installed skills are user-owned — patch via `hermes curator adopt` if they need fixes.
6. **Report verdict**: keep (verified) or delete (failed) — matches the user's "没用的直接删" rule. Offer to remove test artifacts or keep them for the user to inspect.

**Session evidence (2026-08):** agentic-awesome-skills (44.5K★, 2003 skills, Claude Code/Codex-oriented, no finance category) → reference-only; RKiding/Awesome-finance-skills (2.7K★, alphaear-* series, akshare/yfinance duplicates user's Tushare/DC stack, alphaear-news the only incremental one) → user declined install; iOfficeAI/OfficeCLI (26K★, single binary, HTML→PNG render loop) → installed & verified. Full detail: `references/community-skill-repos-and-officecli-2026-08.md`.

### Step 4: Platform-shipped skill packs — runnability audit before any porting

Use when the user points at skills a *platform* pushed into a local agent directory and asks "can these run on Hermes / on this machine". These are not community skills: they were built for the platform's own runtime (typically a Linux container with injected credentials), so adoption is a **porting decision, never an install one**.

First locate them on disk — these packs live outside the Hermes skill tree, so `skills_list` and `hermes skills search` will never show them (Coze desktop lands them in `~/.coze/agents/<agent_id>/hermes-home/skills/`).

**Audit in this order — each step is cheaper than the last and can end the question on its own:**

| # | Probe | Decisive signal |
|---|-------|-----------------|
| 1 | `file <binary>` on every shipped binary or compiled module | `ELF 64-bit ... x86-64` or `*.cpython-*-linux-gnu.so` = will never load on macOS, no matter what else you fix |
| 2 | `ls -la` that binary; `grep -rnE "TOKEN\|CREDENTIAL\|COZE_\|MCP_"` the scripts | platform-injected credential names → nothing the user can install to satisfy them |
| 3 | Resolve + TLS-probe the data host (`socket.getaddrinfo`, then one request) | resolves but TLS handshake times out = platform-internal host, unreachable from here |
| 4 | Read the pack's own dependency/env-var table in its SKILL.md | it names the runtime and the credential variable — trust it over inference |
| 5 | If a candidate's library call fails, re-run the SAME URL with a bare `requests` call | library-specific failure = fixable, source is alive; dead host = not survivable |

**Then actually run the one or two candidates that survived** on real input before reporting. A candidate that is plain Python against a public data source is the only kind worth installing dependencies for.

**Report as a per-skill verdict table** — verdict plus the hard evidence on which it rests (the `file` output line, the absent env var, the probe result). Never collapse the whole pack into one "works / doesn't work": the verdict is per skill and the blocking layer must be named. Close with 2-3 options (port one skill, port the methodology, leave it platform-side) and a recommendation — the user picks.

**Porting principle: the methodology is portable, the data layer is not.** SKILL.md carries the analysis framework, indicator definitions, thresholds and report structure; the scripts are only a pipe built on a channel the user does not have. Price the work as "rewrite the data layer against local sources, keep the methodology", and map each external skill to the local capability able to feed it. Say it plainly — the user is deciding whether to re-buy analytics they already own.

Depth (probe commands, verdict template, substitution-mapping table): `references/platform-skill-pack-portability.md`.

## Local Model Feasibility & Benchmark Claims (decision models, open-weight LLMs)

Use when the user asks whether a **model** can run locally, or whether one model is better than another ("X 能用在本地吗", "X 的效果好像不够 Y 好"). Distinct from the repo evaluation above: the deliverable here is a *measured* verdict on capability + local cost, not an install decision.

Order of work:

1. **Official model vs community recreation — never the same weights.** A closed, API-only model and an "开源平替" published days later are different artifacts; `pip install <pkg>` gives you the recreation, not the original. Attribution travels with every number you report — benchmark figures do not transfer between the two.
2. **Probe the weights before installing** — `curl -s "https://huggingface.co/api/models/<owner>/<name>?blobs=true" -o /tmp/m.json`, then read it with `read_file`: summed `siblings[].size` = download size, `cardData.license` = license. A model family usually ships several checkpoints (base / multilingual / task-tuned) on **different backbones with very different quality** — name the checkpoint with every result.
3. **Run it locally and report measured numbers, never inferred ones**: 下载体积、权重加载耗时、冷启动首条、预热后 p50、常驻 RSS。Sample RSS from a parent process with `ps -o rss=` — `resource.getrusage` returns a meaningless huge value on macOS. On Apple Silicon run **both** `device="cpu"` and `device="mps"`: MPS wins warm latency but loses the cold first call (graph compile), CPU is the reverse; a single device's numbers misrepresent the machine. Scratch venv via `uv venv <dir> --python 3.12` — model SDKs commonly require ≥3.10 while the macOS system `python3` is 3.9.
4. **Then judge the benchmark honestly** — rules below.
5. **Presentation**: verdict table + numbered options with a 「我的倾向」 column (recommendation first), explicit default, one object per step.

### Benchmark-honesty rules (this is where the analysis goes wrong)

- **A small self-authored test set proves nothing.** Eight hand-written cases with obvious keywords can score 75% on a model whose standard-benchmark zero-shot score sits *below the majority-class baseline*. Always state n and who labelled it, and compute the majority-class baseline before praising any small model.
- **Headline accuracy usually belongs to a checkpoint fine-tuned on the benchmark's own training split.** Separate zero-shot base from fine-tuned; if the number came from that training split, it is not a zero-shot result and must be labelled as such.
- **Quote hard-label accuracy together with soft accuracy and ECE (calibration error, lower better).** A model can win hard labels and lose both of the others — that combination is what decides confidence-gated production use.
- **Type-safe ≠ accurate.** A constrained output space guarantees no *invalid* option, never a correct one.
- **Retract your own number openly when a third-party benchmark contradicts it**, and name why it was not comparable (sample size, task difficulty, wrong provenance for the figure you called "official").
- Zero-shot base checkpoints of small decision models are routinely unusable (below majority-class). "Must be fine-tuned on your own data, or cascaded behind a bigger model" is the honest verdict — not "works locally".

### Gated official access

Fetch the site and read the actual gate (waitlist / "signups paused" banner) before implying an API key is obtainable, and status-check every link you hand over — `curl -s -o /dev/null -w "%{http_code}" -L <url>`; a 403 on a console app and a 405 on a POST-only API route are expected, **not** broken links. When access is gated, deliver the queue path (official site + community channel) plus a silent watcher job rather than a manual re-check.

Detail, commands and the distilled case data: `references/decision-models-and-open-weights.md`.

### Step 5: 带 MCP 服务 / 自带 agent skill 的工具（「能不能用在 Hermes 上」）

判据七条，缺一条就不算「能用」，每条都要有实测输出：

| # | 判据 | 怎么验 |
|---|------|--------|
| 1 | MCP 传输 Hermes 支持 | stdio（`command`+`args`）与 HTTP/SSE（`url`）都可接；很多工具的客户端支持表里已列 `hermes`（`setup --client hermes` 能写 `~/.hermes/config.yaml`）——但**只看「它支持我」不够**，见第 3 条 |
| 2 | 自带 skill 格式兼容 | 仓库里 `.agents/skills/<name>/SKILL.md` 的 frontmatter 有 `name` + `description` 即 Hermes 可加载；带 `references/` 要整目录装 |
| 3 | 本地真跑得起来 | 沙盒装（`npm install --global --prefix <scratch>/ng <pkg>`，不污染 `~/.npm-global`）+ 裸手 MCP 握手拿到 serverInfo 与工具数 |
| 4 | **核心价值不依赖本机没有的平台适配层** | 先定位价值主张的**实现载体**：若卖点靠「宿主注入的 hook 路由 / 上下文改写」实现，而仓库只带**其它宿主**的适配器（per-platform 目录/注册表），则该卖点在本机**静默失效**——工具能跑、但只给打折后的那部分价值。探针：搜仓库的宿主适配器清单，确认目标宿主在不在其中 |
| 5 | **成本按本机实际机制算，不按工具宣传口径** | 上下文占用要按本机真实机制折算：MCP 工具的 schema 进的是**延迟目录**（`tool_search` 按 toolset 判定），不是直接进 prompt；省下来的 token 与宣传数字不是同一口径。同时算上它自己**引入**的 token（工具名 + 描述 + 参数） |
| 6 | 安装副作用面 | 首次运行/postinstall 会不会在本机**留下不属于本机生态的目录**（如只给另一家宿主用的配置目录/插件缓存）？探针：沙盒装完看 HOME 下新增了什么；能在 env 里改数据目录就改到沙盒 |
| 7 | 许可与维护信号 | 许可证是否 OSI 认（ELv2 / BUSL / SSPL **不是**）；近 N 次提交里自动化的比例；单一维护者集中度；上游 issue 区里有没有本机形态的请求（0 = 无适配意愿） |

- **厂商自报的注册命令不可直接采信**：其自动生成的 `npx -y <pkg>@<ver> <subcmd>` 在 bin 不在子进程 PATH 时会以 `sh: <bin>: command not found` 失败（只落 stderr，客户端表现成「连不上」）。交付时给绝对路径方案。
- **能力表按「需不需要外部引擎」分栏报**：同一条目里，纯静态能力（无需引擎）通常开箱可用，依赖反编译器/模拟器/容器的那部分要单独列，并把本机实测缺什么写清楚（`which`/`ls` 结果），不要笼统写「支持 XX」。
- **价值主张要拆成「有载体」与「无载体」两栏**：同一工具里，一部分能力靠 MCP 工具实现（本机可跑），另一部分靠宿主 hook 实现（本机可能失效）。分开列，别把打折后的结果说成全部。
- 接入步骤、三条硬规则（绝对路径 / `--connect-timeout` / 托管 Node ABI）与故障对照表在 `hermes-config-management` 的「接入第三方 MCP 服务」节；探针脚本：该 skill 的 `scripts/mcp_stdio_probe.py`。
- 评估结论表后面至少给一条「装了没用会怎样」的回看判据（例：N 天内工具被调用 0 次 → 卸掉回收工具表），评审类用户偏好见本文末 Presentation rules。
- 判定第 4/5/6 条的探针与命令见 `references/mcp-tool-fit-probe.md`。

### Step 5.5: Hook 依赖型 agent 工具的适配审计（「它的核心卖点靠不靠宿主 hook」）

评估这类工具（Claude Code / Codex / Cursor 系的「上下文优化器」「路由沙箱」）时，**第一问不是「功能多不多」，而是「核心卖点靠不靠宿主 hook」**。这类工具常把「自动把大工具输出改道进沙箱」做成 PreToolUse hook，而 Hermes 的 shell hook 解析器只认**顶层** `action` / `decision`（block / modify / approve，见 `agent/shell_hooks.py::_parse_pre_tool_call`）——Claude Code 风格把结果包在 `hookSpecificOutput: {...}` 里的写法（deny / ask / `additionalContext` / `updatedInput` 全在嵌套层）会被**整包忽略**。所以：注入类与改道类 hook 能力在 Hermes 上默认拿不到，除非另写一个 Hermes 原生 plugin 适配器（真活，通常不值）。

四步审计，顺序不可换：

1. **读它自己的平台支持表**：Hermes 在不在名单里？不在 → 它只能跑 MCP-only 模式，它自带的「有 hook / 无 hook」两档收益表里**只能用无 hook 那档**。**按它自己的表把宣传数字重算，别把有 hook 的那档写进结论。**
2. **算 hook 值不值**：hook 的收益 = 它能改道的那类输出占 token 的比例。若用户的主要 token 压力来自**外部 MCP 工具的大 JSON**（而 hook 只拦 Read / Bash / WebFetch），hook 装得再全也接不到那部分。
3. **重叠矩阵**（决定「装不装」，而不是「好不好」）：把它的每个卖点对到本机已有能力，逐行标 🔴已有 / 🟡部分 / 🟢真空。**只有 🟢 行才值得装**，🟡 行用本机能力替代，🔴 行直接判重复。
4. **只装真空那一行**：MCP 服务用 `mcp_servers.<name>.tools.include`（fnmatch 白名单）只注册那几个工具，别把整包工具全挂上。

| 它常见的卖点 | 本机对应能力 | 判据 |
|---|---|---|
| 沙箱执行、只回 stdout | `execute_code`（沙盒 Python，可调 hermes_tools） | 有 execute_code → 🔴 |
| 网页抓取不进上下文 | `web_extract`（超限截断 + 全文落盘可 read_file 翻页） | 无跨会话 BM25 索引与 URL 缓存 → 🟡 |
| 工具 schema 瘦身 | Hermes `tool_search` 渐进披露（见下） | 🔴 |
| 会话连续性 / 压缩后不丢状态 | `session_search` + state.db FTS5 + memory provider | 🔴 |
| 跨会话 BM25 索引 + URL TTL 缓存 | 无 | 🟢 |

**Hermes 里「MCP schema 体积」≠「常驻 token」**：MCP 工具默认被 `tool_search` 延迟加载（`tools/tool_search.py::is_deferrable_tool_name` — toolset 以 `mcp-` 开头即 deferrable），进 prompt 的只有目录清单里的「名字 + ≤60 字首句」，上限由 `listing_max_tokens` / `threshold_pct` 控。所以「这个 MCP 有 N 个工具、schema 几十 KB」**不是**拒绝安装的理由；真成本是**目录条目膨胀**与模型调用意愿。

细节（探针写法、探针污染清理、仓库健康信号、许可三方交叉核对、结论模板）：`references/mcp-tool-fit-probe.md`。

### Step 5.5: 收益上限先于功能清单——Hook 依赖型工具的价值天花板

MCP 工具的宣传数字（如「省 98% 上下文」）常常**不来自 MCP 协议本身，而来自它为特定宿主实现的 Hook 层**。典型形态：工具在宿主侧装一个 PreToolUse Hook，靠 `hookSpecificOutput.additionalContext` 把大载荷换成摘要再喂给模型——MCP 通道只是它附带的第二入口。

裸 MCP 接入前先问：**这个宣传数字是 MCP 通道带来的，还是 Hook 带来的？**

- 查它的 `hooks/` 目录与适配器文档：收益路径是否绑定某一个宿主（Claude Code / Codex 等）。
- 查宿主是否实现了那条注入路径：Hermes 的 Hook 只支持顶层 `action`/`decision` 的 block/modify，**没有 `additionalContext` 投递路径**——这类工具在 Hermes 上的收益上限因此远低于宣传值。
- 实测取证：`initialize` → `tools/list` 拿工具数与 schema 体积；`doctor` 类工具自报各能力在当前环境的可用性（缺宿主时对应项 FAIL 是预期，不是不合格）。

**不要把「装得上」写成「值得装」**：能连上 ≠ 有价值。按「去掉 Hook 路径后还剩什么」重算收益上限，再与现有原生能力做差集，差集为空就判不装。

### Step 5.6: 评估的收尾是二选一——装成或清干净

评估是一次会留下痕迹的操作：下载源码、装包、拉缓存、跑探针、写脚本、往会话转录与记忆库写结论。**判定「不引入」之后，评估本身必须被撤干净**，否则一次被否决的调研会长期占着本地状态、记忆与转录。

二选一，没有第三态：

| 结论 | 收尾 |
|---|---|
| 值得引入 | 装 → 用真实内容测 → 核验 → 留下（Step 3 的 keep/delete 闸门） |
| 不值得引入 | 按撤痕流程清掉安装、缓存、配置、转录、记忆、日志、快照，并回读验证 |

撤痕的逐层清单、标记选取法、以及「清理器会污染自己」的自污染陷阱，见 `hermes-memory-maintenance` 的 `references/topic-scrub-procedure.md`。**不要写完「不建议引入」就结束**——评估报告本身就是痕迹之一。

### Step 5.7: 清理外部项目时别把宿主自己的同名字段当残留

清理标记若取自外部项目名，可能与宿主自身配置键同名而误伤（实测某一外部项目名与 Hermes 自身配置键重合，清理时误命中 5 行）。先在「其它会话 + 宿主自身配置」上验 0 命中，再动手；过宽的通用前缀会命中无关会话的正常内容（实测 11 行）。

## Read the README, then deliver an opinion — do not install yet

When the user asks whether a project suits them, the expected deliverable is **an assessment with a verdict, before anything is installed**. The user decides deployment afterwards.

### Hard rule: 「能不能用」＝只读，不落地（2026-11-11 用户纠正）

When the user asks **"能不能用在 Hermes 上 / 能不能用 / 能不能跑"** about a GitHub project, the answer is produced by **reading, not by executing**. Do NOT clone the repo, do NOT run its scripts, do NOT install its dependencies, do NOT copy it into a skill directory — **before** the user has seen the key findings and said yes.

The failure mode this rule exists to prevent (actually happened 2026-11-11): the user asked "先快速检查能不能用在 Hermes Agent 上"; the agent cloned `anthropics/skills` into scratch, ran its Python scripts, ran a headless Hermes one-shot, and copied it into a sandbox HERMES_HOME — then reported. The verdict was fine; the **process was wrong**: the user was asked whether to proceed and was answered with work already done, so the "要拉取下来运行吗" decision was never actually theirs.

Order of operations:

| Step | Allowed | Not allowed before approval |
|---|---|---|
| 1 | Read README / docs via `web_extract` or `raw.githubusercontent.com` | `git clone`, `pip install`, `npm i`, running any repo script |
| 2 | Report the 3–5 facts that decide the verdict (what it is, what it needs, what it replaces, what it assumes) | silently downloading the source "to look inside" |
| 3 | Give the verdict + numbered options (推荐第一) + ask | picking an option on the user's behalf |
| 4 | **Only after approval:** clone into scratch, run the probes, report measured numbers | — |

What is always allowed without approval, because it touches nothing outside this machine's own files: reading this repo's own Hermes source, reading local config, `which`/`ls`/`python3 -V` probes of the local environment, and checking what's already installed locally.

If the user says "先快速检查" — that is a request for a **fast read**, not a licence to run the project. "快速" describes the pace of the read, not permission to execute.

### Trace hygiene: an unauthorized evaluation is still a trace

Cloning into scratch, copying into a sandbox `HERMES_HOME`, or writing probe scripts leaves state behind even when the answer was "能用". When the evaluation ends without the user approving adoption, remove the scratch clone / sandbox / probe artifacts, and say that you removed them — see Step 5.6 (评估的收尾是二选一) below.

Sequence:

1. **Read the project's own README** (not just its GitHub metadata) — for each candidate, fetch the raw README and pull the lines that decide feasibility: prerequisites, backend/provider requirements, what it actually replaces, whether it is a framework or a library.
2. **Cross-check the project's own claims against your machine** — the README says what the project intends; the local probe says whether it can run here. Where they disagree, the local probe wins.
3. **Deliver: per-project verdict + a clear "no third-party project is needed" answer when that is the truth.**

That last point is the one most easily missed. A high-star candidate list invites the conclusion "install one of these" even when the real finding is that the defect is local and the cheapest fix is a patch in your own code. Saying so is a valid, and often the correct, verdict — and it is what the user needs in order to decide. Always name the failing layer before ranking external options, so the ranking has a target.

**Distinguish "this project cannot help" from "this project is not needed".** They lead to different recommendations: the first still needs a replacement, the second needs a local fix. Collapsing them into "don't install it" leaves the user's actual problem unsolved.

Also: when the candidate list is long, do not present it as a table of dozens. Shortlist to the actionable tier with a one-line-each rejection table for the rest, so the user sees the field was covered without reading 100 rows.

## Structured Evaluation Dimensions

For each project, produce a consistent assessment across these dimensions:

| Dimension | Description |
|-----------|-------------|
| **功能 (Functionality)** | Core features, what it does |
| **技术栈 (Tech Stack)** | Language, frameworks, databases, data sources |
| **兼容性 (Compatibility)** | How well it aligns with the user's existing system (SQLite vs ClickHouse, Tushare vs akshare, self-implemented vs heavy framework) |
| **借鉴点 (Worthwhile Aspects)** | Specific techniques, designs, or code worth borrowing |
| **安装必要性 (Installation Necessity)** | Low / Medium / High with explicit reasoning |
| **推荐度 (Recommendation)** | ⭐ rating + one-line justification |

## Cross-Group Summary

After evaluating all projects, produce a summary table:

- **最有安装价值的项目** — the one that fills the biggest data/feature gap
- **最值得借鉴思路的项目** — the one whose design philosophy best matches user preferences
- **各项目一句话评价** — concise per-project verdict
- **对当前核心需求的回应** — connect findings back to the user's stated goal (e.g. profit, risk, factor mining)

### Presentation rules (this user)

- **Cap the actionable tier at ~3 candidates.** A broad sweep returns 100+ repos; the answer is a shortlist plus a one-line-each rejection table (so the user can see the whole field was covered), never a dump of the raw sweep.
- **Every candidate table carries a 「我的倾向」 column** (🟢/🟡/🔴 + one clause), with the recommendation in the first row.
- **Next steps are numbered, one object at a time, recommendation first**, closed with an explicit default ("默认按①执行；无回复即不动手") and the promise of a 3-step plan before any install. Bundling several installs into one approval is a redo.
- **Label verdicts by evidence source and name the untested.** Distinguish "judged from README/API metadata" from "installed and run this session"; if nothing ran, say so in one line. Never let a metadata-based elimination read as a test result.
- When the honest answer is "your gap is not this category of project", say it and price the self-built alternative (a local file or skill) alongside the install options — often the cheapest real fix.

## Reference Files

- `references/hermes-skills-hub-and-collections.md` — Skills Hub CLI discovery path + third-party skill collection evaluation notes (verified 2026-08: Hub works when web/GitHub down, 88K skills, sources official/clawhub/skills.sh)
- `references/community-skill-repos-and-officecli-2026-08.md` — 3-repo evaluation verdicts (agentic-awesome-skills / Awesome-finance-skills / OfficeCLI) + OfficeCLI verified install-and-test commands
- `references/platform-skill-pack-portability.md` — runnability audit for platform-shipped skill packs (Coze desktop agent and similar): probe commands, per-skill verdict template, methodology-vs-data-layer split, local-substitute mapping
- `references/mcp-tool-fit-probe.md` — **第三方 MCP 工具「能跑 ≠ 能发挥价值」的四层探针**：宿主适配层缺失导致卖点静默失效、token 成本按本机延迟目录机制折算、安装副作用面、许可与维护信号
- `references/ontology-semantic-layer-landscape.md` — the ontology / semantic-layer / knowledge-graph category: three buckets, the elimination rules (Docker, foreign LLM backend, warehouse assumption, overlap), and the verdict shape for this user
- `scripts/gh_repo_sweep.py` — multi-query GitHub sweep with dedupe + star/activity gates (`--detail owner/repo` for the per-repo metadata pass); run it instead of hand-rolling curl per query
- `references/decision-models-and-open-weights.md` — evaluating "decision model" (System One) families and open-weight recreations: HF weight probe, local scratch-venv run recipe, the benchmark-honesty checks, cascade deployment shape, report template
- `references/mcp-tool-fit-probe.md` — auditing a hook-dependent third-party agent tool / MCP server for Hermes fit: hook-contract vs Hermes parser, 重叠矩阵, 只装真空那一行, 探针脚本与探针污染清理, 仓库健康与许可信号
