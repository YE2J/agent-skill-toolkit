# Draining a large approval queue

For a queue of dozens+ proposals, where each one needs a verdict. The per-op verdict table lives in `pending-approval-landing.md`; this file covers how to turn verdicts into an ordered, reviewable plan.

## The shape of the job

A queue drain has four distinct phases and they fail differently. Keep them separate.

| phase | output | failure mode if skipped |
|---|---|---|
| 1. survey | per-op verdict for every op | approving blind → whole batches roll back, contents silently lost |
| 2. plan | ordered batch list + conflict list + sync matrix | a plan built on stale counts misses ops that arrived after it |
| 3. approve | one batch at a time, verified | firing a run of batches → no way to tell where a mid-run failure left things |
| 4. sync | copies landed and hash-verified | editing only the default copy → the worker that was meant to be constrained never sees the rule |

## Phase 1 — survey every op, read-only

Never mutate during the survey. Resolve each op's target file (default tree → <private-backup-mirror> → profile copies) and classify it. For `patch`/`edit` the key is the anchor; for `write_file` the key is a **hash of the body**.

Anchor check: `old_string in cur` (present → applyable, absent → anchor drift). Body check for `write_file`: same path + different body = **path conflict**, not a duplicate. Duplicate only when the body hash matches.

Conflict detection needs more than exact-anchor equality. Two proposals conflict when:

- identical `old_string` (same paragraph, two versions), **or**
- one proposal's `old_string` is contained in another's `old_string` or `new_string` — the newer rewrite quotes the original sentence inside a larger block, so after the newer lands the older's anchor **still matches** and it will overwrite the newer content.

The second case is the one that bites: it looks like a clean apply right up until it clobbers newer work. Containment ⇒ mutually exclusive, pick deliberately.

## Phase 2 — order the batches

Ordering rules, in priority order:

1. **Anchor containment** — when one op's `old_string` strictly contains another's on the same file, the longer anchor goes **first**. Approving the shorter one first consumes the shared text, so the longer one's anchor is unfindable and its whole batch dies with it.
2. **Op class** — pure-addition ops (`write_file` to an absent path, `create` with valid frontmatter) first. They cannot damage existing content, so they are the safest thing to land while you validate the rest of the plan.
3. **Within a batch** — group by target skill+file so a batch is internally coherent.

Cap each batch at `_BATCH_MAX_OPS = 20` ops. Split by **intermediate-state safety**, not by a fixed count: a batch that must move a section out of `SKILL.md` into `references/` should add the reference file first and trim the body second — a mid-batch failure then leaves "an extra file" rather than "a dangling pointer".

## Phase 2b — merge fragments into one batch

One logical change often arrives as several separate proposals (e.g. a `create` plus its `write_file` references plus its `patch` follow-ups). Applied separately they fail individually: the `create` needs its references to exist, and the `patch` needs the file the `create` makes. Merge them into **one** batch whose op order is create → writes → patches, then verify the merged batch replays cleanly before asking for approval.

The merge must preserve every op's verbatim `old_string`/`new_string` — do not paraphrase during a merge, or the anchor silently stops matching.

## Phase 2c — the multi-home sync matrix

A skill edit lands in the default tree but is read from **each profile's own copy**. For every affected skill, decide per copy — see `pending-approval-landing.md` §4 for the M1/M2/M3 table. Build the matrix before approving, because the sync decision sometimes changes which batch order is safe (a copy that has diverged needs its own replay, not a file copy).

Compute the matrix by hashing every copy, not by assuming equality: copies drift silently, and a whole-directory sync onto a diverged copy deletes files you never audited.

## Phase 3 — approve one batch, verify, repeat

Batch-internal atomicity does **not** extend across batches. Approve one, verify it landed on disk (hash + content grep), then start the next. If a batch fails, everything before it is still applied — that is the expected shape, not a rollback of the run.

## Phase 4 — DoD

The drain is done when all of these hold:

- [ ] every proposal in the queue has a verdict (APPLY / DUP / ANCHOR-MISS / CREATE / PATH-CONFLICT / SUPERSEDED) recorded against the **current** queue, not a snapshot from earlier
- [ ] every approved op's content is verified present on disk (hash or unique-phrase grep), not inferred from "the queue shrank"
- [ ] every affected copy (default + <private-backup-mirror> + each profile) is synced per the matrix and hash-verified
- [ ] rejected proposals' content is recoverable from the pre-approval backup
- [ ] the queue-growth control is in place (throttle knob + threshold watchdog), otherwise the next session starts from a higher number than this one finished at

## The queue does not pause while you work

Background review keeps adding proposals during the drain. Every count in a plan goes stale within minutes. Re-derive the plan immediately before each approval batch, and treat the drain as a loop — plan a slice, approve it, re-derive, repeat — rather than as a single planning pass.
