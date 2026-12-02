# Shrinking an oversized SKILL.md body without losing a byte

Use when a SKILL.md is close to (or past) `MAX_SKILL_CONTENT_CHARS` and normal edits start failing. Goal: move whole thematic blocks into `references/`, leave a discoverable summary + pointer in the body, and prove machine-checkably that nothing was lost.

Do not start by trimming prose. Trimming loses information silently; relocating is reversible and assertable.

## Step 0 — prove the diagnosis before touching anything

Three independent measurements, in this order:

1. **Size, in characters** — `wc -m <SKILL.md>` (not `-c`; bytes ≠ the enforced metric). Record it as the baseline.
2. **Is the limit what is actually blocking?** Read `_patch_skill` in `tools/skill_manager_tool.py`; if `_validate_content_size` runs on the patched result, then any addition that crosses the line fails regardless of approval state. Compute `baseline + delta` explicitly.
3. **Is a write gate also involved?** Check `skills.write_approval` in `config.yaml`. Both can be true at once: the write gets staged (looks unattended) *and* would have been rejected (would have failed anyway). Fixing only one of them does nothing.

If you cannot reproduce the failure from source or a replayed op, stop — you are guessing at the cause.

## Step 1 — audit the body with a real parser, not grep

- Count real headings from the **JSON AST**: `pandoc SKILL.md -t json` and walk nodes for `t == "Header"`, tallying by level. `pandoc -t native` wraps each `Header` keyword onto its own line, so `grep '^Header'` and `grep '^[[:space:]]*Header'` both return 0 and silently look like “no headings”.
- **Broken code fences corrupt the outline.** An unclosed fence or a stray bare fence swallows following headings, so lines that look like `## Section` are actually code-block content. Symptoms: `grep -c '^## '` over-counts; a naive “next heading of same level” splitter *under-measures* blocks (it stops at fake headings inside code). Always confirm a candidate block’s length against a second method before cutting.
- **Close the arithmetic.** Sum every real section plus the out-of-section remainder (frontmatter, H1, inter-section blanks) and assert it equals `wc -m` exactly. If a “missing” chunk appears, it is an unlisted heading or a fenced pseudo-heading — find it, do not absorb it into “misc”.
- **Fix fences in their own first step.** Repairing an unclosed fence is usually net-negative in characters (delete the stray fence, add the closing one), and it changes every line number below it. Therefore: repair fences first, then re-derive boundaries **from heading text**, never from line numbers.

## Step 2 — choose blocks by identification cost, not by size

Rank candidates by `char gain ÷ identification difficulty`, where difficulty is:

| 1 | implementation detail (commands, code, config walkthroughs) — safe to relocate |
| 2 | cross-cutting rule — keep the rule sentence in the body, relocate only the how |
| 3 | high-frequency lookup table — do not relocate; each lookup would gain a hop |

Difficulty is about *discovery*, not tokens: an agent that does not know the block exists will never follow the pointer. That cost grows faster than the number of blocks, so a large relocation is riskier than a medium one even though its arithmetic looks better.

## Step 3 — rehearse on a copy, never on the production file

```bash
mkdir -p <work>/rehearsal
cp -p <skill>/SKILL.md <work>/rehearsal/SKILL.md.orig
cp -p <skill>/SKILL.md <work>/rehearsal/SKILL.md
cp -Rp <skill>/references <work>/rehearsal/references
```

Record the production baseline (`md5`, `wc -m`, mtime) and re-check it at the end — every stage of this procedure must leave the production file untouched until the approval lands.

Do the entire migration here first, then express it as `operations` and replay those operations against a fresh copy of production; the replayed result must be **byte-identical** to the rehearsal result (`cmp` on the body and on every reference file). That identity check is the strongest available guarantee and it costs one script.

## Step 4 — assertion stack

Build one re-runnable script; non-zero exit on any failure; print `matched/total` per block. These are the checks that actually catch silent loss:

| ID | Assertion | Catches |
|--|--|--|
| A0 | each block’s length in the original == the length recorded when you planned the cut (Δ 0) | boundaries drifted between planning and execution |
| A1 | the block’s original bytes are a **contiguous substring** of the target reference; the only permitted transform (an append heading) is whitelisted in the script | reordering, dropped blank lines, swallowed fence lines |
| A2 | 60-char shingles: `shingles(before) − shingles(after)` are **all** inside the moved spans, `0 outside` | collateral deletion elsewhere in a 100k file — the check most often missing |
| A3 | block text occurs **exactly once** across body ∪ all references | copy-instead-of-move (no space reclaimed), duplicate placement |
| A4 | ≥2 of 3 rare tokens (tokens that occur only inside that block) appear in the body summary | pointer that no searching agent can find |
| A5 | every `references/...` path in the body resolves to an existing, non-empty file | dangling pointers |
| A6 | the pre-migration snapshot of the target reference did **not** contain the block | false green when the text already existed there |
| A7 | `after == before − Σ moved + Σ summaries (+ fence delta)`; print the term-by-term arithmetic | arithmetic drift, “mostly worked” |
| A8 | no numeric literal appears in a summary that was absent from the block | invented parameter values |
| A9 | heading count by level (`before` vs `after`) and dropped headings all accounted for in references; zero unclosed fences at EOF | structural breakage that a diff skim misses |

Summary rules that keep A4 honest and keep the body usable:

- **Keep every numeric parameter in the body summary** — retry counts, timeouts, backoff intervals, thresholds, error codes, cron expressions. They are what makes an agent recognise “this is my situation”.
- Lead with a symptom/scenario sentence, not “see reference”. The reader does not yet know they need it.
- 4–8 lines of markdown, then the pointer.

Also run a **negative control**: delete one line from a reference by hand, confirm the harness FAILS with a non-zero exit, restore. A harness that cannot go red has not been demonstrated.

### Re-running the harness against a patched body (A2 residuals are expected)

A2 is defined against the **surgery baseline**. If the body receives an independent patch *after* the migration
(a later bullet added to a summary, a corrected value), re-running the harness on that patched file WILL report
residuals — and those residuals are an artifact, not content loss.

Mechanism: with shingle length `k`, an insertion at character index `p` invalidates every k-gram straddling it,
i.e. the window `[p − k + 1, p + k − 1]`. Those shingles exist in `before` and not in `after`, so A2 counts them
as “outside the moved spans”. Measured case: `k = 60`, insertion at 581 → 56 residuals, all inside `[522, 580]`,
`0 outside`. Confirmed intact by checking the lines immediately before and after `p` (each `count == 1`).

How to tell artifact from real loss — never loosen the threshold:

1. Verify the lines immediately **before** and **after** the insertion point each occur exactly once in the patched body.
2. Confirm every residual shingle's offset lies inside `[p − k + 1, p + k − 1]`.
3. Re-derive the closure identity (A7) with the patch delta as an explicit term:
   `after == before − Σ moved + Σ summaries + fence delta + patch delta`. If it closes, nothing was lost.

Parameterise the window in the harness (e.g. `--extra-allow <start>:<end>`) and label these runs
“harness vs patched tree”, so a future reader does not mistake an expected red for a regression.

## Step 5 — operation order and batching

Correct order, and why:

1. **Fence repairs** — changes line numbers, so nothing after this may reference line numbers.
2. **Reference writes** (`write_file`) — land content first. Intermediate state is harmless (body still has the text, references have an extra appendix) and no pointer is ever dangling.
3. **Body replacements** (`patch`) — shrink the body, one op per block. Intermediate state is coherent: every pointer already resolves.

A `patch` op may carry `file_path: "SKILL.md"`; `_validate_file_path` explicitly permits that (skill-root exception). Note the side effect: the `_validate_frontmatter` post-check only runs when `file_path` is empty, so patching via `"SKILL.md"` skips it.

Respect `_BATCH_MAX_OPS = 20`: group ops into ≤20 per batch, with the ordering above preserved *within* each batch. A body patch’s `old_string` is state-dependent, so body patches must stay in their original relative order.

## Step 6 — staging a payload too large to emit through a tool call

A migration of tens of kilobytes cannot realistically be passed as `skill_manage(operations=[...])` from the model (the JSON must be emitted token by token). Stage the record directly instead:

- Write `<HERMES_HOME>/pending/skills/<8-hex-id>.json` with exactly the schema from `tools/write_approval.py::stage_write`:
  `{id, subsystem: "skills", action: "batch", summary, origin: "foreground", created_at: <epoch float>, payload: {action: "batch", operations: [...]}}`.
  The id must match the filename stem (`get_pending` resolves by path, not by scanning for a matching `id`).
- **Validate the shape with the real validators first**, using the Hermes runtime interpreter:
  `_validate_batch_ops(ops, None, tool_error)` and `_op_shape_error(action, op)` from `tools.skill_manager_batch` / `tools.skill_manager_tool`. Both are pure.
- This is *staging*, not self-approval: the approve path is unchanged (`get_pending` → `_apply_one` → `apply_skill_pending` → `skill_manage` with the gate bypassed), so every size/shape/frontmatter check and the atomic rollback still run. Say plainly that you wrote the record rather than claiming the tool staged it.
- Importing Hermes internals needs the checkout’s own interpreter (`<hermes-agent checkout>/.venv/bin/python`). A system `python3` may be 3.9 and fail on the `X | Y` type syntax or on a missing dependency — that failure says nothing about the feature being broken.

## Step 7 — approval and post-approve verification

Give the user **one line per batch, in order**, by id:

```
/skills approve <batch-1-id>     # expect: body N → N-δ, references count R → R+k
/skills approve <batch-2-id>     # expect: body → final size
```

Never suggest `approve all`: the queue also holds background-review proposals, often several targeting the same file (two `write_file` ops to one path silently overwrite each other).

After each approval, verify on disk before moving on: `wc -m`, `md5`, reference count, the expected delta; then re-run the A0–A9 harness against the production file and compare it byte-for-byte with the rehearsal output. If the numbers differ, stop and report — do not proceed to the next batch on an unverified intermediate state.

## Pitfalls

1. **Line numbers as anchors.** Any repair or edit above a block shifts every later line. Re-resolve blocks by heading text every time.
2. **`grep '^Header'` on `pandoc -t native`.** Returns 0 because the keyword sits alone on a wrapped line. Use `-t json` + AST walk.
3. **Generous acceptance windows.** A hand-estimated “expected final size ±10k” turns a real mismatch into a pass. Assert the closure identity (A7), not a guessed range; if you must bound, recompute the bound from measured summary sizes.
4. **Summaries that drop numbers.** The relocated detail is easy to re-read; the parameter you needed inline is not. Keep counts, timeouts, intervals, thresholds, codes in the body.
5. **Skipping A2.** A0/A1/A3 all pass while an unrelated paragraph quietly disappears. The shingle-difference check is the only one that covers the rest of the file.
6. **Adjusting a threshold to make a failing check green.** That converts the harness into decoration. Fix the artifact or the assertion’s definition, and say which one changed.
7. **Working on the production file “because it is the same thing”.** It is not: rehearsal lets a failed attempt cost nothing, and it makes the byte-identical replay check possible.
