# Platform-Skill-Pack Portability Audit

Companion to Step 4 of SKILL.md. Use when a platform (Coze desktop agent, a Claude/desktop-agent skill directory, any vendor "skill pack") has pushed skills into a local directory and the question is "can we run these here?".

## 1. Locate the pack

Platform packs live OUTSIDE the Hermes skill tree — `skills_list`, `hermes skills search` and `hermes skills inspect` cannot see them. Find them on disk first.

| Platform | Typical location |
|----------|------------------|
| Coze desktop agent | `~/.coze/agents/<agent_id>/hermes-home/skills/` |
| Coze CLI installs | `~/.coze/cli/.skill-lock.json` lists what was installed |
| Platform runtime config | `~/.coze/agents/<agent_id>/config.json` (`patToken`, `cozeIdentity`), `~/.coze/bridge/agent-env.json` |

Enumerate each skill's shape before judging: `SKILL.md` + `scripts/`, `bin/`, `references/` — the implementation kind decides the verdict.

## 2. Probe commands (run in this order)

```shell
# (1) architecture — cheapest decisive test; ends the question for native code
file <skill>/bin/*  <skill>/scripts/*.so
#   ELF 64-bit ... x86-64                → Linux binary, cannot execute on macOS
#   *.cpython-313-x86_64-linux-gnu.so   → Linux CPython extension, cannot import on macOS
ls -la <skill>/bin/*        # missing +x is a second, independent blocker

# (2) platform-injected credentials — presence of these NAMES = not satisfiable locally
grep -rnE "COZE_[A-Z_]*(TOKEN|KEY|CREDENTIAL)|MCP_|COZE_SKILL_ID" <skill>/scripts <skill>/SKILL.md | head

# wrapper scripts reveal how the platform injects env into the skill (e.g. an import of
grep -rn "import coze_workload_identity\|loads skill env" <skill>/bin

# (3) data-host reachability
python3 -c "import socket;print(socket.getaddrinfo('data.example-platform.com',443))"
# resolves → then a real request; TLS handshake timeout = platform-internal host

# (4) the pack's own dependency table (authoritative — read it, don't infer)
sed -n '/依赖\|dependency\|环境变量\|Environment/,+12p' <skill>/SKILL.md
```

Reading credentials safely: print **key names and lengths only** (walk the JSON and mask any key matching `key|token|secret|password|credential`). Never echo a platform token into the transcript, and never reuse one as a local credential without the user's explicit go-ahead.

## 3. The three-layer barrier model

| Layer | Blocker | Fixable locally? |
|-------|---------|:---:|
| Runtime/binary | `ELF x86-64`, `.cpython-*-linux-gnu.so`, missing +x | ❌ (would need a Linux container/VM) |
| Credential | platform-injected env (`COZE_*`, `*_MCP_TOKEN`, gateway keys) | ❌ — no local value exists |
| Network | data host resolves but TLS times out (internal DNS) | ❌ |
| Dependency | plain Python + a public data source (`akshare`, `requests`, <vendor_d>) | ✅ install and run |

Report per skill, naming the layer. "The skill doesn't work" is the wrong verdict sentence; "blocked at the binary layer" is the right one — the second tells the user the methodology may still be worth porting.

## 4. Verdict table template

| Skill | Runs locally? | Blocking layer | Hard evidence | Local substitute |
|-------|:---:|-------|-------|-------|
| <name> | ❌ / ⚠️ / ✅ | binary / credential / network / — | `file` line, missing env var, probe result | local table / skill that replaces the data layer |

Close with options, recommendation first:
1. Port the one skills that survived, verified on real input.
2. Port the methodology of the rest (data layer rewritten against local sources).
3. Leave the pack platform-side; do not rebuild duplicative analytics.

## 5. Substitution mapping — worked example (generic)

把「外部平台 skill 包」映射到「本地可跑的替代物」，用一张表说清三列：**实现形态 / 数据来源 / 本地替代**。

| 外部 skill | 实现形态 | 数据来源 | 本地替代的数据层 |
|------------|----------|----------|------------------|
| 数据聚合技能 A | Python + 网关 | 平台内网（凭据绑定） | 官方 API + 自建 SQLite |
| 数据查询技能 B | **Go ELF x86-64 二进制** | 数据服务商网关 | 官方 API / 自建 `<price_table>` |
| 研报摘要技能 C | Python + **Linux `.so`** | 第三方 MCP（`VENDOR_*_MCP_*`） | 官方 API 的 `report_*` / `research_report` |
| 热度分析技能 D | Python + **Linux `.so`** | 第三方 MCP | 本地轮动表（`<sector_member_table>` + 资金流） |
| 信号分析技能 E | Python + requests | 第三方站点 + `VENDOR_*_MCP_TOKEN` | 自建信号面板 + 资金流表 |
| 多维分析技能 F/G/H | Python + requests | 同上 | 自建信号面板；基本面表；停牌/涨跌停表 |
| 纯 Python 分析技能 I | **pure Python + 公开库** | 公开 | 无需替代 —— 直接装、直接跑 |

**结论的形状（可复用）**：这个包的**价值在每个 `SKILL.md` 里的方法论**
（估值框架、筛选维度、风险雷达维度），**不在它的脚本**——脚本只是平台侧的数据管道。
移植时该做的是「搬方法论、重写数据层」，而不是「搬脚本」。

## 6. Pitfalls

1. **`file` first, credentials second.** A Linux binary or Linux-python `.so` is unloadable on macOS; diagnosing credentials before architecture wastes the whole audit.
2. **A library error is not a dead data source.** When a dependency's call fails (`ConnectionError`/`RemoteDisconnected`), immediately re-run the *same URL* with a bare `requests` call. Same URL succeeding = the library's request fingerprint/params are at fault and the skill is portable with a patch; the hand-rolled call failing too = the host really is blocked. Report the distinction — it changes the verdict from ❌ to ⚠️.
3. **Partial availability is the normal case for multi-source libraries.** When one interface of a library fails, probe two or three unrelated interfaces of the same library before judging it; a library whose other endpoints work is usable, and the fix is per-interface (alternate upstream/source), not "library broken".
4. **Never install a whole pack's dependencies before the audit.** Only the pure-Python-on-public-data candidate earns an install; installing first and auditing later buries the verdict in a broken env.
5. **`timeout` does not exist on macOS.** Wrap long probes in `subprocess.run(..., timeout=N)` from Python instead of shelling out to a `timeout` binary.
