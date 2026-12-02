# The skill write-approval gate

How skill writes actually land when `skills.write_approval` is on, and what that changes about how you report work.

## State

- Switch: `config.yaml` → `skills.write_approval` (memory has its own: `memory.write_approval`).
- When on, **every** skill write from **any** origin (foreground agent, background review, curator) is staged instead of applied. `evaluate_gate` returns `_staged()` for the whole `skills` subsystem before any origin check.
- Staged records: `~/.hermes/pending/skills/<8-hex>.json`, schema from `tools/write_approval.py::stage_write`:

```json
{"id": "<8hex>", "subsystem": "skills", "action": "batch",
 "summary": "batch(N ops: ...) on <skill>", "origin": "foreground",
 "created_at": 1791987129.08,
 "payload": {"action": "batch", "operations": [ ... ]}}
```

The id must equal the filename stem — `get_pending` resolves by path, not by scanning records for a matching `id`.

## The gate is resolved per profile — read the ACTING profile's config

`write_approval_enabled()` resolves against the **active profile's** config, not a global one. `~/.hermes/config.yaml` and `~/.hermes/profiles/<p>/config.yaml` are separate files with separate values, and the staged queue lives under the acting profile's home (`~/.hermes/pending/…` vs `~/.hermes/profiles/<p>/pending/…`).

Consequence: **the default profile's setting says nothing about a worker profile's behaviour.** A worker profile with `write_approval: false` applies skill writes straight to disk with no approval, while the default profile stages the same write — so "the gate is on, nothing landed" is a claim about ONE profile only.

Before stating that a write was gated or applied, name the profile and check that profile:

```bash
grep -A4 '^skills:' ~/.hermes/config.yaml ~/.hermes/profiles/<p>/config.yaml
ls ~/.hermes/pending/skills/ ~/.hermes/profiles/<p>/pending/skills/ 2>/dev/null | wc -l
```

Profile-local staged records carry `"origin": "background_review"` when they came from the self-improvement fork; foreground proposals carry `"foreground"`. Group the inventory by profile before reporting a count — a total across profiles reads as one gate and hides the fact that one profile is ungated.

## No TTL — the queue only grows

An unapproved proposal neither applies nor expires. Background review keeps adding entries; some target the same file with two `write_file` ops whose payloads overwrite each other. Therefore:

- **Never** `/skills approve all` — it applies the background-review proposals too.
- Approve by id, one at a time, in the order the underlying work requires.
- When reporting state to the user, include the pending count, not just “the gate is working”.

### What actually fills the queue, and the knobs that throttle it

The gate is not the source of growth — it is what makes the growth visible. The source is the **background review fork**: after a turn that used `skill_manage`, the agent re-reads the conversation and proposes skill updates; with the gate on, every proposal stages instead of landing. It also reviews the review conversation, so a session *about* skill governance generates proposals *about* skill governance — a self-feeding loop.

Upstream exposes **no** frequency setting and **no** queue cap: the `auxiliary.background_review` block reads only `provider` / `model` / `base_url` / `api_key` / `timeout` / `max_input_tokens` / `defer` / `defer_max_age_s` / `enabled`. Two levers exist, and only two:

| lever | effect | keeps manual `/refine`? |
|---|---|---|
| `auxiliary.background_review.enabled: false` | stops the automatic review fork entirely | **yes** — an explicit `/refine` carries a focus and skips the enabled check |
| `skills.creation_nudge_interval` | raises how many tool iterations accumulate before a review is triggered; `0` disables skill review | yes |

```bash
hermes config set auxiliary.background_review.enabled false
hermes config set skills.creation_nudge_interval 60
```

Treat "throttle" and "queue cap" as different jobs: throttling slows growth, a cap is a separate alarm you build (count the files, notify past a threshold). Never reach for `skills.write_approval: false` as the fix — it removes the human from every skill write, which is the one thing the gate exists to guarantee.

## Commands (chat only)

| Command | Effect |
|--|--|
| `/skills pending` | list records with ids, origins, summaries |
| `/skills diff <id>` | full diff of a staged proposal |
| `/skills approve <id>` (alias `apply`) | apply one; `all` applies every record |
| `/skills reject <id>` (aliases `deny`, `drop`) | discard |
| `/skills approval off\|on` | toggle the gate |

`hermes skills` has **no** `pending`/`approve` subcommand — verified against `hermes skills --help`. The agent therefore cannot self-approve: hand the exact one line to the user, then verify on disk.

### Nothing is archived — back the queue up before the first approve or reject

Both terminal paths end in the same place: `discard_pending` → `path.unlink()`. A successful approve unlinks the record; a reject unlinks it too. **No rename, no `.applied-` copy, no trash.** A file named `<id>.json.applied-<date>` sitting in the queue is a leftover from an older build — the current code never produces one, so its presence must never be read as "approval archives the record".

Consequence: **copy the whole queue to a dated backup before the first approve or reject of a session.** That copy is the only surviving copy of every proposal you rejected, and the only source for re-staging a salvaged op later. A rejected proposal is otherwise gone for good.

## Why a rejected proposal still looks pending

`_approve` discards a record only when the apply succeeded. On failure it appends to a `Failed:` list and leaves the record in place. The output is chat-only and is not persisted to the session store, so it cannot be recovered later.

So when the file is unchanged and the record still exists, there are exactly two candidate causes — a failed apply, or a never-run approve. Distinguish them from source, not from memory:

1. `wc -m` + `md5` of the target against the pre-approve baseline.
2. Whether the ledger (`~/.hermes/skills/.curator_ledger.jsonl`) gained an entry.
3. Re-derive what the apply would have done: run the `old_string`/`new_string` replacement on a copy in Python and compare the resulting size with the enforced limit. If it exceeds the limit, `_validate_content_size` inside `_patch_skill` rejects it — that is the failure, not the gate.

## Hand-checking a proposal before approving

Pure validators, importable with the checkout’s own interpreter (`<hermes-agent checkout>/.venv/bin/python`; a system `python3` may be 3.9 and fail on `X | Y` syntax or a missing dependency):

```python
from tools import write_approval as wa
from tools.skill_manager_batch import _validate_batch_ops
from tools.skill_manager_tool import _op_shape_error
from tools.registry import tool_error

rec = wa.get_pending('skills', '<id>')
ops = rec['payload']['operations']
assert _validate_batch_ops(ops, None, tool_error)[1] is None
for i, op in enumerate(ops):
    assert not _op_shape_error(op['action'], op), (i, op['action'])
```

For a body/ref migration, go further: replay the ops against a **copy** of the production skill using `tools.fuzzy_match.fuzzy_find_and_replace` and require the result to be byte-identical to the rehearsed artifact. Report that identity check as the basis for asking for approval.

## Staging a large payload yourself

When the operations payload is too large to emit through a tool call, write the record file directly using the schema above, then validate it with the pure validators. This is staging, not self-approval: the approve path still runs `_apply_one` → `apply_skill_pending` → `skill_manage` with all validation and the atomic batch rollback intact. State plainly that you wrote the record rather than claiming the tool staged it.

## Reporting after approval

Verify on disk — size, `md5`, file counts, expected delta — and only then describe the change as applied. A successful `/skills approve` is not the same fact as “the file changed”; read the file.
