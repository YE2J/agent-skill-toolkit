---
name: hermes-agent-skill-authoring
description: "Author in-repo SKILL.md: frontmatter, validator, structure."
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [skills, authoring, hermes-agent, conventions, skill-md]
    related_skills: [skill-eval-lab, task-intake]
---
> **Attribution**: 本 skill 基于 Hermes Agent 官方 optional skill `hermes-agent-skill-authoring`
> (MIT, Copyright (c) 2025 Nous Research) 大幅扩展而来。官方原始版本为通用写作规范；
> 本仓版本新增了「写入审批闸」「待批队列排程」「批量执行器」「超大 body 手术」等章节与配套脚本。
> 原始版权声明与许可条款见同目录 `LICENSE.upstream`。


# Authoring Hermes-Agent Skills (in-repo)

## Overview

There are two places a SKILL.md can live:

1. **User-local:** `~/.hermes/skills/<maybe-category>/<name>/SKILL.md` — personal, not shared. Created via `skill_manage(action='create')`. ⚠️ This path is only the **default profile's** copy: every other profile (`~/.hermes/profiles/<name>/skills/…`) keeps **its own** copy, and a dispatched worker loads the copy under its own profile. `scripts/skill_sync_monthly.py` **only copies skills that are missing and never updates an existing one**, so editing the default copy does NOT propagate. See “Skill edits must reach every profile copy”.
2. **In-repo (this skill is about this case):** `/home/bb/hermes-agent/skills/<category>/<name>/SKILL.md` — committed, shipped with the package. Use `write_file` + `git add`. `skill_manage(action='create')` does NOT target this tree.

## When to Use

- User asks you to add a skill "in this branch / repo / commit"
- You're committing a reusable workflow that should ship with hermes-agent
- You're editing an existing skill under `/home/bb/hermes-agent/skills/` (use `patch` for small edits, `write_file` for rewrites; `skill_manage` still works for patch on in-repo skills, but not for `create`)

## Required Frontmatter

Source of truth: `tools/skill_manager_tool.py::_validate_frontmatter`. Hard requirements:

- Starts with `---` as the first bytes (no leading blank line).
- Closes with `\n---\n` before the body.
- Parses as a YAML mapping.
- `name` field present.
- **新建 skill 的 description 上限是 60 字符**（`skill_manage(action=create)` 的运行时校验，2026-10-17 实测：98 字符被拒，报 “new skills must fit the 60-char system-prompt budget”，且**整批原子回滚**——4 个 op 一起失效、pending 文件留在队列里像是“没批”）。别把 1024（仓库内 validator 的 `MAX_DESCRIPTION_LENGTH`）当成这个上限：两者是不同拦截点。写法：一句 triggers + 一句行为，末尾句号；细节全部下沉到正文。
- `description` field present, ≤ **1024 chars** (`MAX_DESCRIPTION_LENGTH`) — 仅指仓库内 `SKILL.md` 的 validator；经由 `skill_manage` 新建走上面的 60 字符预算。
- Non-empty body after the closing `---`.

Peer-matched shape used by every skill under `skills/software-development/`:

```yaml
---
name: my-skill-name               # lowercase, hyphens, ≤64 chars (MAX_NAME_LENGTH)
description: Use when <trigger>. <one-line behavior>.
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [short, descriptive, tags]
    related_skills: [other-skill, another-skill]
---
```

`version` / `author` / `license` / `metadata` are NOT enforced by the validator, but every peer has them — omit and your skill sticks out.

## Size Limits

- Description: ≤ 1024 chars (enforced).
- Full SKILL.md: ≤ 100,000 chars (`MAX_SKILL_CONTENT_CHARS`, `tools/skill_manager_tool.py:110`; enforced by `_validate_content_size` at `:182`).
- Peer skills in `software-development/` sit at **8-14k chars**. Aim for that range. If you're pushing past 20k, split into `references/*.md` and reference them from SKILL.md.

**Measure the size the way the validator does — two traps each yield a wrong number that then drives a wrong verdict:**

- **BSD/macOS `wc -m -c <file>` prints ONE number, not two.** `-c` wins, so you get **bytes** and read it as characters: a 65,372-char body shows 71,713, and you conclude a write landed somewhere it didn't (or that the file is bigger than it is). Run them as separate commands: `wc -m < f` and `wc -c < f`.
- **`pandoc -t native | grep -c '^Header'` returns 0 on a real document** — the native writer folds `Header` and its level onto separate lines, so an anchored grep misses every heading and "0 unclosed fences / 0 headings" looks like a clean bill of health. Count structure from the AST instead: `pandoc f -t json` and walk the tree for `{"t": "Header"}` (bucket by `c[0]` for the level) and `{"t": "CodeBlock"}`. The same walk proves fence integrity: an unclosed fence shows up as a `CodeBlock` swallowing headings that should be `Header`.

**The limit is checked on the RESULT of a patch, not only on create/edit.** `_patch_skill` runs `_validate_content_size(new_content)` *after* matching (`skill_manager_tool.py:543`), so a one-paragraph addition to a near-limit body fails at apply time: `SKILL.md content is 100,276 characters (limit: 100,000)`. Two operational consequences:

- A near-limit skill cannot grow **at all** — not even by one line. Reclaim headroom before writing; the surgery recipe is `references/oversized-body-surgery.md`.
- A rejection does **not** delete the staged proposal (`_approve` discards only on success), so the write stays in the queue and looks like “never approved”. Never conclude “the approve didn’t run” from that alone: diff `wc -m` + `md5` against the pre-approve baseline and trace the failure chain first. The failure text is `Failed: <id>: <reason>` inside the `/skills approve` output, which is chat-only and not persisted — reproduce it from source paths instead of asking the user to recall it.

## Size limits apply to batches as well as files

`_BATCH_MAX_OPS = 20` (`tools/skill_manager_batch.py:16`): a multi-op `skill_manage` batch with more than 20 operations is rejected outright, before any op runs. Plan a large migration as several batches whose order is independently correct. Batches are atomic (snapshot + rollback of every touched skill), so a failed batch leaves nothing half-applied — but a *succeeded* batch is not undone by a later failure, so sequence them so every intermediate state is coherent (see the surgery recipe’s ordering rule: fences → references → body).

## Skill writes are proposals when the gate is on

When `skills.write_approval: true` (in `config.yaml`), **every** skill write from **any** origin is staged instead of applied. See `references/write-approval-gate.md` for the queue mechanics, the approve/reject commands, and how to hand-check a proposal before the user approves it.

Consequence for this skill’s own workflow: the edits described here are **proposals**, not applied changes. Report the staged id and the expected on-disk delta; never claim the skill was updated until the approval was applied and verified on disk.

A queue with dozens of proposals is a **stream**, not a list: the background reviewer stages new entries after every conversation turn, so the inventory you started from is stale by the time you finish. Re-snapshot before producing an approve block, collapse proposals that share an anchor, and write the triage to a task file — a review that spans turns is unreadable in chat. See `references/pending-approval-landing.md`, section “Triage at scale”.

### Throttling the producer

The queue grows because `background_review` fires after every conversation turn
and `curator` fires weekly; both stage through this same gate. Two config keys
bound the rate:

| key | effect |
|---|---|
| `skills.creation_nudge_interval` | how many tool iterations accumulate before a skill review fires (default 10, so raising it lowers the proposal rate) |
| `auxiliary.background_review.enabled` | `false` stops automatic reviews entirely; an explicit `/refine` still works because it is a user action, not an automatic one |

Set them with `hermes config set <key> <value>`. Neither is a substitute for
draining the queue — they only slow the inflow.

## Peer-Matched Structure

Every in-repo skill follows roughly:

```
# <Title>

## Overview
One or two paragraphs: what and why.

## When to Use
- Bulleted triggers
- "Don't use for:" counter-triggers

## <Topic sections specific to the skill>
- Quick-reference tables are common
- Code blocks with exact commands
- Hermes-specific recipes (tests via scripts/run_tests.sh, ui-tui paths, etc.)

## Common Pitfalls
Numbered list of mistakes and their fixes.

## Verification Checklist
- [ ] Checkbox list of post-action verifications

## One-Shot Recipes (optional)
Named scenarios → concrete command sequences.
```

Not every section is mandatory, but `Overview` + `When to Use` + actionable body + pitfalls are the minimum for the skill to feel like a peer.

## Directory Placement

```
skills/<category>/<skill-name>/SKILL.md
```

Categories currently in repo (confirm with `ls skills/`): `autonomous-ai-agents`, `creative`, `data-science`, `devops`, `dogfood`, `email`, `gaming`, `github`, `leisure`, `mcp`, `media`, `mlops/*`, `note-taking`, `productivity`, `red-teaming`, `research`, `smart-home`, `social-media`, `software-development`.

Pick the closest existing category. Don't invent new top-level categories casually.

## Workflow

1. **Survey peers** in the target category:
   ```
   ls skills/<category>/
   ```
   Read 2-3 peer SKILL.md files to match tone and structure.
2. **Check validator constraints** in `tools/skill_manager_tool.py` if unsure.
3. **Draft** with `write_file` to `skills/<category>/<name>/SKILL.md`.
4. **Validate locally**:
   ```python
   import yaml, re, pathlib
   content = pathlib.Path("skills/<category>/<name>/SKILL.md").read_text()
   assert content.startswith("---")
   m = re.search(r'\n---\s*\n', content[3:])
   fm = yaml.safe_load(content[3:m.start()+3])
   assert "name" in fm and "description" in fm
   assert len(fm["description"]) <= 1024
   assert len(content) <= 100_000
   ```
5. **Git add + commit** on the active branch.
6. **Note:** the CURRENT session's skill loader is cached — `skill_view` / `skills_list` will not see the new skill until a new session. This is expected, not a bug.

## Cross-Referencing Other Skills

`metadata.hermes.related_skills` unions both trees (`skills/` in-repo and `~/.hermes/skills/`) at load time. You CAN reference a user-local skill from an in-repo skill, but it won't resolve for other users who clone the repo fresh. Prefer referencing only in-repo skills from in-repo skills. If a frequently-referenced skill lives only in `~/.hermes/skills/`, consider promoting it to the repo.

## Importing Third-Party Skills (User-Local)

When importing a collection of pre-made skills from an external source (e.g., a GitHub repo of Claude Code / Cursor / Hermes format skills):

### Workflow

1. **Get raw SKILL.md content** via `web_extract(urls=[raw_url])` — uses cloud backend, works when `git clone` can't reach the host. Pattern: `https://raw.githubusercontent.com/<org>/<repo>/<branch>/skills/<skill-name>/SKILL.md`.

2. **Create each skill**: `skill_manage(action='create', name='<name>', content=content, category='<umbrella>')`. Category groups skills under `~/.hermes/skills/<category>/<name>/`.

3. **Write supporting files** (e.g. `workflows/*.md`) directly with `write_file` to `~/.hermes/skills/<category>/<name>/<path>`. Do NOT use `skill_manage(action='write_file')` for `workflows/` — it only allows `references/`, `templates/`, `scripts/`, `assets/`.

4. **Batch import**: for 10+ skills, use `execute_code` to loop. Download SKILL.md in batches via `web_extract(urls=[...])` (max 5 URLs). Create with `skill_manage`. Watch the 50 tool-call limit.

### Pitfalls

- YAML descriptions with colons break parsing: wrap in quotes `description: "long text: with colons"`.
- `skill_manage write_file` rejects paths like `workflows/foo.md`. Write to disk directly with `write_file`.
- When `git clone` fails, use `web_extract` on `raw.githubusercontent.com` URLs or `api.github.com` for dir listings.
- 50+ files exceed one `execute_code` run — split into multiple executions.

## Editing Existing In-Repo Skills

- **Small fix (typo, added pitfall, tightened trigger):** `skill_manage(action='patch', name=..., old_string=..., new_string=...)` works fine on in-repo skills.
- **Major rewrite:** `write_file` the whole SKILL.md. `skill_manage(action='edit')` also works but requires supplying the full new content.
- **Adding supporting files:** `write_file` to `skills/<category>/<name>/references/<file>.md`, `templates/<file>`, or `scripts/<file>`. `skill_manage(action='write_file')` also works and enforces the references/templates/scripts/assets subdir allowlist.
- **Always commit** the edit — in-repo skills are source, not runtime state.

## Skill edits must reach every profile copy

A user-local skill is **multi-homed**: the default tree, `<private-backup-mirror>`, and one copy per profile (`architect`, `qa-engineer`, `security-ops`, `solution-strategist`, `data-engineer`, `orchestrator`, …). A kanban-dispatched worker reads the copy under **its own** profile — so a discipline written only into `~/.hermes/skills/…` is **invisible to the very worker it was meant to constrain**. `skill_sync_monthly.py` copies only *missing* skills (`if s not in dst_skills`) and never updates an existing one, so never rely on it to propagate an edit.

Recipe:

```bash
# 1) enumerate every copy — expect default + <private-backup-mirror> + one per profile
find ~/.hermes -path '*/skills/*/<skill>/SKILL.md' | sort
```

2. **Back up every copy first** (`~/.hermes/tasks/backups/<purpose>/`), then edit, then hash-verify: only the copies you touched should change hash.
3. **Copies drift — and a copy may own files the default tree does not.** Profile copies are forks, not stale mirrors: one may hold `references/`, `templates/`, or an `eval/` fixture tree the default copy lacks. A blanket `rsync`/`cp` over a copy therefore **deletes that copy's own content** — the damage lands in the worker profile, not the default tree, and the worker is the one that then reads a skill with files missing. Hash each copy's files against the default tree first, then pick one mode per copy: **whole-file copy** when every file matches, **add-only** when the copy owns extra files, **replay the patch** when the copy's copy of the changed file already differs (then the copy legitimately still differs afterwards — verify the new text is present, not that the hashes match). A skill that exists only in the default tree is **not** pushed into profiles: profile skill sets are deliberately different subsets, and adding one changes that worker's tool surface.

   Pick an insertion anchor that exists in **every** copy, and assert per-file rather than globally:

```python
for p in copies:
    t = open(p, encoding="utf-8").read()
    if MARK in t:
        continue                              # idempotent re-run
    assert t.count(ANCHOR) == 1, p            # per-file hit count, not a global one
    open(p, "w", encoding="utf-8").write(t.replace(ANCHOR, SECTION + ANCHOR, 1))
```

4. **Insert additively** (never rewrite the whole file) so a diff shows only your added lines, and skip any file already carrying the marker.
5. **Verify as the consumer sees it:** `grep -c '<marker>'` must be exactly `1` in **every** copy, and each file's frontmatter must still start at byte 0 (`content.startswith("---")`). Print one line per file (hash before → after) so the evidence names the copies you actually changed.

6. **A profile copy can be a superset.** Some profile copies carry files the default tree does not have (evaluation harnesses, extra `references/`, `templates/`, local scripts). A whole-directory copy in either direction deletes them, and a deletion never shows up in a diff that only lists added files. Sync **per file, per mode**: copy the whole skill only when that copy is byte-identical to the default; otherwise add just the new files, and where the default's `SKILL.md` changed, replay the same old→new edit onto the copy instead of overwriting it. Assert after the sync that the intended new content is present in the copy **and** every file that existed only in the copy is still there.

6. **A profile copy can be a superset.** Some profile copies carry files the default tree does not have (evaluation harnesses, extra `references/`, `templates/`, local scripts). A whole-directory copy in either direction deletes them, and a deletion never shows up in a diff that only lists added files. Sync **per file, per mode**: copy the whole skill only when that copy is byte-identical to the default; otherwise add just the new files, and where the default's `SKILL.md` changed, replay the same old→new edit onto the copy instead of overwriting it. Assert after the sync that the intended new content is present in the copy **and** every file that existed only in the copy is still there.

6. **A profile copy can be a superset.** Some profile copies carry files the default tree does not have (evaluation harnesses, extra `references/`, `templates/`, local scripts). A whole-directory copy in either direction deletes them, and a deletion never shows up in a diff that only lists added files. Sync **per file, per mode**: copy the whole skill only when that copy is byte-identical to the default; otherwise add just the new files, and where the default's `SKILL.md` changed, replay the same old→new edit onto the copy instead of overwriting it. Assert after the sync that the intended new content is present in the copy **and** every file that existed only in the copy is still there.
6. **Pick a sync mode per copy, not one mode for all.** Byte-identical copies can take the whole directory; a copy that owns extra files (its own `references/`, `templates/`, `eval/`) takes only the changed files; a copy whose content genuinely diverged needs the change replayed against its own text. Copying a whole directory over a diverged copy deletes files you never audited and silently replaces a worker's tool surface. The decision table lives in `references/pending-approval-landing.md` §4.
6. **Pick a sync mode per copy, not one mode for all.** Byte-identical copies can take the whole directory; a copy that owns extra files (its own `references/`, `templates/`, `eval/`) takes only the changed files; a copy whose content genuinely diverged needs the change replayed against its own text. Copying a whole directory over a diverged copy deletes files you never audited and silently replaces a worker's tool surface. The decision table lives in `references/pending-approval-landing.md` §4.

## Landing writes through the approval queue

When `skills.write_approval: true`, `skill_manage` **does not write** — it stages a proposal at `~/.hermes/pending/skills/<id>.json`. The proposal is applied by the user's `/skills approve <id>`. There is **no** `/skills reject`-equivalent for the agent to call, but `apply_skill_pending()` is importable and **does land the write** — use it only when the user has authorized landing that specific proposal in-conversation (see `references/pending-approval-landing.md` §4b). Dos and don'ts:

0. **Copy the whole pending directory out before the first approve or reject.** Both paths end in `discard_pending` → `path.unlink()`: a rejected proposal is deleted, and so is an **approved** one once it lands — nothing is renamed into an archive file. Anything you may need again (to diff, to re-stage, to roll back) must be copied to the task's backup folder in one `cp -a` **before** the first approval of the session.

1. **`/skills approve` can fail silently.** The pending file stays in the queue, which looks identical to "the user never approved". Never conclude "not approved" from the queue — get the **real** error by replaying the proposal with the same function the slash command calls:

   ```bash
   cd ~/.hermes/hermes-agent && ~/.hermes/hermes-agent/venv/bin/python3 -c "
   import json,sys; sys.path.insert(0,'.')
   from tools.skill_manager_tool import apply_skill_pending
   d=json.load(open('~/.hermes/pending/skills/<ID>.json'))
   print(apply_skill_pending(d['payload'])[:900])"
   ```

   The replay returns the validator message verbatim (size limit, description budget, missing anchor). Fix the payload, replay again, then remove the record from `pending/skills/`: a successful approve unlinks it, a hand replay does not.

2. **A batch is atomic.** One failing op rolls back every op in the batch, so a 5-op proposal with 1 bad anchor lands **nothing** — and the other 4 ops' content is silently lost. Triage op-by-op before asking for approval; never report "4 of 5 landed" without per-op evidence.

3. **Verify by content, never by queue state.** After approval, grep the new text in every copy; a consumed JSON alone does not prove the write.

4. **Triage verdicts and the exact-match recipe** live in `references/pending-approval-landing.md` — use it to classify each op as APPLY / DUP / ANCHOR-MISS / CREATE / PATH-CONFLICT / SUPERSEDED and to produce the copy-paste approve block (one line per id + one-line reason each).

   **Applying a proposal does not consume it.** The approve handler is two calls: `apply_skill_pending` (performs the write) then `discard_pending` (removes the record). A hand-applied batch that skips the discard leaves the record queued — the queue count never drops, which reads as "nothing landed" even though the file changed, and a re-run applies the same batch again on top. When you apply agent-side, call `wa.discard_pending(wa.SKILLS, pid)` yourself after each success. Verify by content on disk, never by the queue count shrinking.

   **Executing a queue in bulk** (agent-side apply + discard + verify, in slices) is covered by `references/pending-batch-executor.md`; `scripts/pending_batch_apply.py` does the apply/discard/verify loop and is dry-run by default.

   For a queue of dozens or more, use `references/queue-drain-planner.md` — it covers batch ordering (anchor containment first, pure-addition ops first), fragment merging, the multi-home sync matrix, and the DoD checklist. A solver script that computes the plan (per-op verdicts, merge batches, replay against disk) is worth keeping as a re-runnable script rather than hand-typing the analysis each time; if one exists on the machine, re-run it before each approval slice instead of reusing its earlier output — the queue moves while you work. For a queue of tens or more, `references/pending-queue-drain.md` adds the drain procedure (grouping, keeper election, containment ordering, risk-ordered slices, per-mode copy sync) and `scripts/pending_queue_solver.py` computes the whole plan read-only. For a queue of tens or more, `references/pending-queue-drain.md` gives the full drain procedure (grouping, keeper election, containment ordering, risk-ordered slices, per-mode copy sync) and `scripts/pending_queue_solver.py` computes the whole plan read-only. For a queue of tens or more, `references/pending-queue-drain.md` gives the full drain procedure (grouping, keeper election, containment ordering, risk-ordered slices, per-mode copy sync) and `scripts/pending_queue_solver.py` computes the whole plan read-only. For a queue of tens or more, `references/pending-queue-drain.md` gives the full drain procedure (grouping, keeper election, containment ordering, risk-ordered slices, per-mode copy sync) and `scripts/pending_queue_solver.py` computes the whole plan read-only. For a queue of dozens, that file’s “Triage at scale” section adds the verdicts `ALREADY-LANDED` and `FRAGMENT`, the anchor-collapse key, and the snapshot discipline.

   For a queue of dozens or more, use `references/queue-drain-planner.md` — it covers batch ordering (anchor containment first, pure-addition ops first), fragment merging, the multi-home sync matrix, and the DoD checklist. A solver script that computes the plan (per-op verdicts, merge batches, replay against disk) is worth keeping as a re-runnable script rather than hand-typing the analysis each time; if one exists on the machine, re-run it before each approval slice instead of reusing its earlier output — the queue moves while you work.

5. **Pitfall — prefix comparison fakes a duplicate.** Checking `new_string[:60] in current` reports "already applied" whenever the op's new text *starts with* its old text, which is the normal shape of an appended bullet. Compare the **whole** `new_string`, and treat a hit as DUP only when `new_string in current` and `old_string not in current` agree.

6. **Pitfall — patching a numbered list can silently renumber or drop a rule.** When the anchor is a numbered item's opening (`old_string` = `"18. **标题**…"`), the patch's `new_string` must re-emit that same number and body verbatim; writing the new items with numbers and then the original item under a *different* number leaves a **gap** in the sequence (e.g. 1–17 then 19–22) that no validator catches — the rule is still there, just renumbered past its slot, and a reader counting items sees a missing rule. Two-part defense: (a) in the op itself, keep the untouched original item's number and body byte-identical and place new numbers before it, so the sequence stays contiguous; (b) after approval, verify contiguity mechanically rather than by eye — extract the leading numbers and assert they form 1..N with no gaps or duplicates. A gap means the anchor text was a numbered item's opening and the number was consumed by the replace.

7. **A skill at ~99% of the 100k limit cannot accept any addition.** Fix the size first (move a section to `references/`, leave a summary + pointer) — do not shorten the new content to squeeze it in.

7. **Bucket proposals by `(skill, file_path)` before ordering them — the overlap kinds need opposite answers.** The background reviewer routinely turns one session into several proposals, and how their anchors overlap decides what to do:
   - **identical `old_string`** → only one can land; the second's anchor is gone and, being atomic, it fails wholesale → **pick one**.
   - **one `old_string` is a strict *superset* of the other** (the longer contains the shorter verbatim) → **both can land**, but only in one order: apply the **longer anchor first**. The shorter patch rewrites the very text the longer one still needs, so in the other order the longer anchor is destroyed and its whole batch rolls back.
   - **one `old_string` sits inside the other's `new_string`** → truly exclusive → pick one.

   Report each bucket with a one-line reason, never the raw queue.

8. **Anchor survival is not evidence of safety.** Within one competing group the keeper's `new_string` often *contains* the loser's `old_string` (the keeper rewrote the paragraph into a larger block that still quotes it), so after the keeper lands the loser's anchor still matches and the loser applies on top, clobbering the newer text. Pick the keeper by content completeness plus recency, then drop every sibling in that group **even when it would still apply**. For `write_file` proposals the group key is the file path and the comparison is the *content*: two different bodies for one path conflict, two identical bodies are a harmless duplicate.

9. **Order by anchor containment.** When two ops on the same `(skill, file)` have anchors where one strictly contains the other, the containing op must land first — the contained anchor survives inside the larger rewrite. Derive the order as a dependency graph and apply it topologically; a queue applied in plain creation order will fail the contained op.

10. **Neither approve nor reject archives the record.** Both paths end in `path.unlink()` — there is no `.applied-` copy anywhere in the current code. Back up `~/.hermes/pending/skills/` (plus a sha list) before the first approve/reject of a session: after it the proposal text is unrecoverable, and the two `.applied-<date>` files you may find in that directory are historical artifacts of an older build, not something the tool still does.

11. **Drain a large queue in risk-ordered slices, not one giant block.** The cheapest first slice is the set of proposals that only *add* a file to a path that does not exist yet (net-new `write_file`, `create` of an absent skill): they cannot clobber anything, need no anchor reasoning, and each is verifiable by sha alone. Execute that slice end to end — back up, apply, verify sha, sync the copies, mirror — before touching the risky slices. Re-derive the plan before each slice: the producer keeps adding proposals while you work, so any table you wrote earlier is stale.
7. **Competing proposals: pick one per group, and drop the losers even when they would still apply.** The background reviewer routinely turns one session into several proposals; when two of them rewrite the same paragraph, only one can land. Bucket pending proposals by `(skill, file_path)` and compare anchors: identical `old_string`, or one proposal's `old_string` sitting inside another's `old_string`/`new_string`, means **pick one**. Choose the keeper by content completeness plus recency, then drop every sibling in that group — **including ones whose anchor still matches after the keeper lands**, because the keeper's `new_string` often contains the loser's `old_string` (the keeper rewrote the paragraph into a larger block that still quotes it), so the loser applies on top and clobbers the newer text. "It would still apply" is not evidence that it is safe to apply. For `write_file` proposals the group key is the file path and the comparison is the *content*: two different bodies for one path conflict, two identical bodies are a harmless duplicate. Report the bucket with a one-line reason each, never the raw queue.

8. **Order by anchor containment.** When two ops on the same `(skill, file)` have anchors where one strictly contains the other, the containing op must land first — the contained anchor survives inside the larger rewrite. Derive the order as a dependency graph and apply it topologically; a queue applied in plain creation order will fail the contained op.

9. **A rehearsal must feed the matcher the same bytes the apply path will read.** A rehearsal that reports "anchor miss" for an op you can land by hand is a broken rehearsal, not a drifted anchor — check what the rehearsal actually read before believing it. Three ways to break parity, each producing false misses: caching a hash instead of the file text, resolving the skill's `SKILL.md` when the op targets `references/<file>.md`, and letting `op["name"]` stay `None` (pending ops inherit the skill name from the record summary's `… on <skill>` suffix). Symmetrically, when the apply path rejects an op the rehearsal accepted, the payload you handed it is not the payload you rehearsed — diff the two rather than editing the proposal. See `references/pending-batch-executor.md` §Rehearsal parity.

10. **Compare version-bearing content against all three sources.** A proposal that swaps a model id, a port, a limit, or an API path carries both sides: `old_string` is what it retires, `new_string` is what it installs. `old − new` is the retired set; `new − disk` is **not** a staleness signal — a proposal installing a *newer* id has `new − disk` non-empty while being a genuine upgrade, and dropping it as "stale" discards the upgrade. Judge each side against disk separately: `new` already on disk ⇒ stale; `old` still on disk ⇒ it would replace something live. Any two-sided diff will eventually discard an upgrade.

10. **Drain a large queue in risk-ordered slices, not one giant block.** The cheapest first slice is the set of proposals that only *add* a file to a path that does not exist yet (net-new `write_file`, `create` of an absent skill): they cannot clobber anything, need no anchor reasoning, and each is verifiable by sha alone. Execute that slice end to end — back up, apply, verify sha, sync the copies, mirror — before touching the risky slices. Re-derive the plan before each slice: the producer keeps adding proposals while you work, so any table you wrote earlier is stale.

11. **Rejecting an atomic batch throws away its good ops — salvage first.** A 4-op proposal carrying one duplicate still rolls back as a unit, so `/skills reject` also discards the 3 ops you wanted. Copy the keepers into a fresh proposal (same `old_string`/`new_string` verbatim) *before* recommending the reject, then tell the user the salvage lives under the new id. Same trap in reverse: never approve two proposals whose `write_file` targets are the same path — the later one silently overwrites the earlier.

9. **A new skill's create and its supporting files arrive as SEPARATE proposals.** The background reviewer emits one proposal per operation, so a skill needing `SKILL.md` + `scripts/x.py` + `references/y.md` can span 3–5 pending ids. Approving any single one lands a hollow shell (a SKILL.md pointing at files that were never written, or scripts with no skill to run them). Before asking for approval, **detect the fragments and merge them into one batch** — check every proposal whose `create`/`write_file` names a skill that does not yet exist on disk, then confirm each of that skill's support files is also staged.

10. **A queue of dozens of proposals is a missing arbitration step, not dozens of decisions.** The curator's background reviewer runs on a fixed interval (`curator.interval_hours`, default 168) and only *proposes*; with `skills.write_approval: true` nothing lands until a human arbitrates — so the queue grows monotonically. When the backlog is large, the correct output is a **bucketed verdict table** (keep / merge / drop, with the reason), not an approve-block of every id. Fix the root cause too: either arbitrate the backlog, lengthen the interval, or stop proposing until the queue drains.

9. **A superseded proposal's anchor can still hit after the newer one lands — "the anchor matched" is not proof it is safe.** When a reviewer rewrites a paragraph into a *larger* one that still quotes the original sentence, the newer proposal's `new_string` **contains** the older proposal's `old_string`. Land the newer one first and the older one's anchor still matches, so it applies cleanly and **overwrites the newer text with the older version**. Two proposals sharing an anchor are mutually exclusive regardless of which one is newer: drop the older by default, and let anchor-hit alone never decide it.

10. **Two `write_file` proposals for the same path with different bodies are a path conflict, not a duplicate pair.** `write_file` carries no `old_string`, so bucketing by `(skill, file_path, old_string[:300])` lumps two *different* documents into one group and makes the newer look like a redundant copy of the older — which then gets dropped and its content is lost. Key `write_file` groups by a **hash of the body**, then surface same-path pairs with different bodies as a conflict for the user to choose.

11. **When one proposal's `old_string` strictly contains another's on the same file, the longer anchor goes first.** Approving the shorter one first consumes the shared text, leaving the longer one's anchor unfindable — and since a batch is atomic, the longer proposal's other ops die with it. Order by anchor containment, not by timestamp.

12. **Clear a large queue in op-class slices, not skill slices.** The lowest-risk slice is "ops that can only ADD a file that does not exist yet" (`write_file` to an absent path, plus `create` ops whose frontmatter passes validation) — no existing text is touched, so a failure cannot corrupt anything and every landed op is pure gain. Approve and verify that slice end-to-end first, then move to the next class. Ordering by skill instead leaves one bad batch blocking unrelated skills.

13. **Survey → runbook → wait for the user's word → approve.** For a queue big enough to need planning, deliver a read-only survey and a written plan (batch order, per-batch verdict, conflicts, sync matrix, rollback, DoD) and **approve nothing** until the user has read it and said so. Approval is the user's keystroke; the agent's job is to make the plan reviewable, not to push the buttons faster. Keep the plan's own numbers live — a count frozen in a handoff note is stale by the time the user replies, so re-derive before acting.

    **One approval covers the plan's mechanical execution — do not come back with a per-item list.** After the user approves the plan, the agent executes it: apply the batches, consume the records, verify each batch on disk, sync the copies, push the mirror, and report the counts. The user is not asked to approve each batch, and re-presenting the queue as a list of approve-lines wastes the authorization they just gave. Come back only for a **content judgement the user owns** — two different documents competing for one path, or a drifted anchor whose replacement text is genuinely new. Everything else (duplicates, losers, superseded copies, ops whose anchor is simply gone) is the agent's mechanical work. When the user asks "do I have to approve these one by one?", the answer is no — that is the point of executing the plan.

14. **One batch, one verification.** Batch-internal ops are atomic (any op fails → the whole batch rolls back) but **batches are not atomic with each other** — a succeeded batch is not undone by a later batch's failure. So approve one batch, verify it landed (hash/content on disk), then start the next. Never fire a run of batches and verify at the end: a mid-run failure leaves earlier batches applied and later ones untouched, with no record of where the line was.

9. **Read BOTH ends of a proposal's strings before judging what it will do to structure.** An `old_string` that is nothing but a heading reads like it will orphan that section's body; in practice the well-built proposal has already re-appended the heading at the **end** of its `new_string`, making it a clean prepend (new section first, heading restored, original bullets still parented). Skim `new_string[:200]` *and* `new_string[-200:]` before declaring structural damage — otherwise you spend a round inventing a "fix" (and deleting your own re-proposal) for a proposal that was already correct. Applies to any patch claim: a verdict needs the whole string, never a prefix. Cheap proof when unsure: apply both op strings with plain `str.replace` to a `/tmp` copy and check the heading count and the surviving bullets.

## Writing rules that survive (fact vs. rule)

A skill line is read later as a **standing rule**. Three failure modes turn a one-time observation into a rule that misleads, each with a cheap fix:

| Failure | Shape it takes | Fix |
|---|---|---|
| **Conditional fact written as a universal one** | "只读连接用 `mode=ro` 会失败" — true only when the DB has no WAL sidecar | Put the condition in the same sentence: "…当 `-wal`/`-shm` 不存在时会失败；有 sidecar 时可用" |
| **Snapshot statistic pasted in as durable content** | exact row counts, coverage totals, per-item averages | Write the **query** that yields the number, not the number — counts decay daily and a stale figure becomes a false rule |
| **Unresolved experiment phrased as a prohibition** | a single-sample mismatch written as "不得声称与外部平台对齐" | Mark it `未定案／样本不足` and state what evidence would settle it |

Rule of thumb: if a sentence reads like a spec (`必须` / `禁止` / `一律`), the evidence behind it must be more than one observation on one sample. Otherwise write it as an observation **with its conditions attached**. Same discipline applies to memory entries — the gate is the same.

## Common Pitfalls

1. **Using `skill_manage(action='create')` for an in-repo skill.** It writes to `~/.hermes/skills/`, not the repo tree. Use `write_file` for in-repo creation.

2. **Leading whitespace before `---`.** The validator checks `content.startswith("---")`; any leading blank line or BOM fails validation.

3. **Description too generic.** Peer descriptions start with "Use when ..." and describe the *trigger class*, not the one task. "Use when debugging X" > "Debug X".

4. **Forgetting the author/license/metadata block.** Not validator-enforced, but every peer has it; omitting makes the skill look half-finished.

5. **Writing a skill that duplicates a peer.** Before creating, `ls skills/<category>/` and open 2-3 peers. Prefer extending an existing skill to creating a narrow sibling.

6. **Expecting the current session to see the new skill.** It won't. The skill loader is initialized at session start. Verify in a fresh session or via `skill_view` using the exact path.

7. **Linking to skills that don't exist in-repo.** `related_skills: [some-user-local-skill]` works for you but breaks for other clones. Prefer only in-repo links.

## Verification Checklist

- [ ] File is at `skills/<category>/<name>/SKILL.md` (not in `~/.hermes/skills/`)
- [ ] Frontmatter starts at byte 0 with `---`, closes with `\n---\n`
- [ ] `name`, `description`, `version`, `author`, `license`, `metadata.hermes.{tags, related_skills}` all present
- [ ] Name ≤ 64 chars, lowercase + hyphens
- [ ] Description ≤ 1024 chars and starts with "Use when ..."
- [ ] Total file ≤ 100,000 chars (aim for 8-15k)
- [ ] **Before ANY patch, do the arithmetic**: `wc -m` the body, then require `current + len(new) − len(old) ≤ 100000`. Past **90,000** characters, sink a whole block into `references/` **first** — a near-cap body fails on a one-line addition, and the failure surfaces at apply time, not at plan time. (The daily gate warns at 80,000 and errors at 92,000; the procedure is `references/oversized-body-surgery.md`.)
- [ ] Structure: `# Title` → `## Overview` → `## When to Use` → body → `## Common Pitfalls` → `## Verification Checklist`
- [ ] `related_skills` references resolve in-repo (or are explicitly OK to be user-local)
- [ ] `git add skills/<category>/<name>/ && git commit` completed on the intended branch
