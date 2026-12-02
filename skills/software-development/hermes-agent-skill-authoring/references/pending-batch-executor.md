# Executing a pending approval queue in bulk

The triage references (`pending-approval-landing.md`, `pending-queue-drain.md`,
`queue-drain-planner.md`) decide *what* to do with each proposal. This file covers
*how to execute* a large queue mechanically — the layer between "the plan says
approve 40 proposals" and "40 proposals are landed and verified".

Companion: `scripts/pending_apply_plan.py` (read-only planner that emits the
exact op payloads to apply and the ids to discard).

## The apply/discard pair

The slash command's handler is two calls, not one:

```python
ok, msg, result = _apply_one(subsystem, rec, memory_store)  # -> apply_skill_pending(payload)
if ok:
    wa.discard_pending(subsystem, rec["id"])                  # <- separate step
```

`apply_skill_pending` performs the write and **does not touch the pending
record**. A hand-applied batch therefore leaves the record in place unless you
discard it yourself.

**Why it matters:** an unconsumed record makes the queue count fail to drop,
which reads as "nothing landed" even though the file changed — and a re-run
applies the same batch a second time on top of the first. The tell is a file
whose content already contains the new text while its proposal is still queued.

Hand-applying one proposal is fine; hand-applying a queue without discarding
each id is not. Either drive the queue through the slash command, or, when the
agent is authorized to apply, call both halves:

```python
from tools import write_approval as wa
res = json.loads(apply_skill_pending(payload))
if res.get("success"):
    wa.discard_pending(wa.SKILLS, pid)
```

## Rehearsal parity

A rehearsal exists to predict what the apply path will do. It only predicts
anything if it feeds the matcher **the same bytes the apply path will read**.
Three ways to break parity, each producing false "anchor miss" verdicts:

| rehearsal bug | symptom | fix |
|---|---|---|
| the in-memory tree stores a hash, not the content | every patch reports 0 hits | store the file text; the matcher matches against text |
| the rehearsal reads `SKILL.md` but the op targets `references/<file>.md` | ops on reference files always miss | resolve the op's own `file_path` |
| `op["name"]` is `None` and never inherited | "target skill not found" for a skill that exists | pending records inherit the skill name from the record `summary`'s `… on <skill>` suffix; ops may omit it |

The symmetric failure is more dangerous: the apply path rejects an op the
rehearsal accepted. That means the payload handed to the apply path is not the
payload that was rehearsed — diff the two, do not "fix" the proposal.

**Rule of thumb:** when the rehearsal and a manual one-off test disagree, the
rehearsal is the suspect. A drifted anchor does not half-apply.

## Version-bearing content needs three-way comparison

A proposal that swaps a model id, a port, a limit, or an API path carries both
sides: `old_string` is what it retires, `new_string` is what it installs.

- `old − new` = the set being retired.
- `new − disk` = **not** a regression signal. A proposal that installs a
  *newer* id has `new − disk` non-empty while being a genuine upgrade; treating
  non-empty as "stale" discards the upgrade.

Judge each side against the disk separately: `new` already on disk ⇒ the
proposal is stale; `old` still on disk ⇒ the proposal would replace something
live. Only a proposal where neither holds is a plain addition.

Any heuristic that diffs two of the three sides will eventually discard an
upgrade. Report the three sets; let the comparison decide.

## Relocating a drifted anchor

A drifted anchor sometimes has a recoverable shape: the paragraph was rewritten
around it, so part of the old text still exists. Two techniques:

1. **Longest surviving run** — the longest contiguous run of the old text's
   lines that still appears verbatim on disk is a usable substitute anchor.
2. **Section merge** — locate the heading the old text belonged to, take that
   whole section as the anchor, and re-emit the section with the new content
   added.

Both are fine for *planning* (deciding what the proposal really wants). Neither
can be handed to the apply path as a hand-assembled `old_string`: the apply
path's matcher applies its own boundary normalisation and rejects a spliced
anchor with "could not find a match". To land relocated content, re-stage the
op with the on-disk text as its `old_string` — which changes the proposal, so it
needs the user's sign-off like any other content change.

## Mirrors differ from the default tree by design

The <private-backup-mirror> mirror is sanitized: secrets are replaced with placeholders, so
its sha for a file containing a token will never equal the default tree's sha.
A mirror-vs-default sha comparison that reports those as "out of sync" will
send you chasing a difference that is the mirror working correctly — and may
trigger a pointless re-push. Compare the mirror against **itself** (previous
push) for drift, and treat a redaction-only difference as expected.

## Executing the loop

1. Back up `~/.hermes/pending/skills/` before the first apply of the session —
   both apply and discard unlink the record.
2. Derive the plan from the **current** queue, not a snapshot; the producer
   keeps adding while you work.
3. Apply one batch, discard its id, verify the content on disk, then the next
   batch. Batch-internal atomicity does not extend across batches.
4. Re-derive the plan between batches; ids from an earlier plan may no longer
   exist or may have been superseded.
5. Sync the copies per mode (see `pending-approval-landing.md` §4) and push the
   mirror with the backup script alone.

## What still needs the user

One authorization covers the mechanical class of a drain: duplicates, losers,
superseded copies, ops whose anchor is simply gone. Execute those and report
counts. Escalate only proposals whose resolution is a content judgement the
user owns:

- two different documents competing for one path (choose one, or merge),
- a drifted anchor whose replacement text is genuinely new (re-stage, don't drop).

Handing back a per-item approve list for every duplicate defeats the
authorization and burns the user's attention on the mechanical 90%.
