# Draining a large skill-write approval queue

Use when the pending queue holds tens-to-hundreds of proposals and you need an
execution order, not just a verdict list. The per-op verdict table lives in
`references/pending-approval-landing.md` — this file covers what that table
cannot express: which proposals compete, in what order they must land, and in
what slices to execute them. Companion script: `scripts/pending_queue_solver.py`
(read-only; re-runnable).

## The shape of the problem

- Proposals arrive from `background_review` (every turn) and `curator` (weekly),
  so the queue **grows while you drain it**. Any table you wrote earlier is stale
  on arrival — re-derive the plan immediately before each slice.
- A batch is atomic: one failing op rolls the whole batch back. Batch-to-batch
  it is not atomic, so a failure mid-sequence leaves earlier batches applied.
- A rejected or approved record is `unlink()`ed — nothing is archived. Back up
  `~/.hermes/pending/skills/` before the first approve/reject of a session.

## Step 1 — classify each op against the real disk

Apply the verdict table in `references/pending-approval-landing.md` to every op,
resolving the target file first. Two additions matter at scale:

- **Ambiguous anchors.** `old_string` occurring N>1 times in the target is not a
  patch — the matcher refuses it. Treat it as a drop, never as "the first hit".
- **A `create` op is validated with `new_skill=True`,** which enforces the
  60-character description budget. A proposal whose description is 81/87/155
  characters **fails the entire batch** at apply time, even though the same text
  passes the ordinary (≤1024) frontmatter check. Pre-screen every `create` op
  with `_validate_frontmatter(content, new_skill=True)` and compress the
  description (detail moves into the body) before it is ever queued.

**Group key.** Competing proposals are those that touch the same edit. For
`patch` that is `(skill, action, file_path, old_string[:300])`. For `write_file`
the `old_string` is empty, so **key by the content hash instead** — otherwise two
*different* bodies for the same path land in one group and the non-keeper is
silently discarded as a "duplicate".

## Step 2 — elect a keeper per group

Within a group, keep the version that is cleanest and most complete (prefer the
one that supersedes: its `old_string` is the superset). Then drop every sibling
**even when it would still apply** — the keeper's `new_string` often contains
the loser's `old_string`, so after the keeper lands the loser's anchor still
matches and the loser clobbers the newer text. "It would still apply" is not
evidence that it is safe to apply.

When you simulate the plan, a dropped op must **not** influence the verdict of
any later op: roll the simulated disk back after every dropped op, or you will
drop good ops whose anchors the losers happened to break.

## Step 3 — order by anchor containment

If op A's `old_string` strictly contains op B's `old_string` on the same
`(skill, file)`, A must land first: B's anchor survives inside A's rewrite, so
the reverse order fails with a 0-hit anchor. Build the containment edges and
apply them topologically. A queue applied in plain creation order will fail.

## Step 4 — rehearse, then slice by risk

Replay every candidate op against an **in-memory copy** of the skill tree using
`tools.fuzzy_match.fuzzy_find_and_replace` — the same matcher the approve path
runs. A plan whose replay reports zero anchor failures is executable.

Then cut the work into slices, cheapest-risk first:

| slice | contents | why first |
|---|---|---|
| S1 net-new files | `write_file` to an absent path, `create` of an absent skill | cannot clobber anything, needs no anchor reasoning, verifiable by sha alone |
| S2 additive patches | `old_string` present exactly once, new content absent | no conflict with S1 |
| S3 group keepers | one op per competing group, re-staged as its own batch | needs the group work done first |
| S4 drop | everything else | `/skills reject` |

Run S1 end to end — back up, apply, verify sha, sync copies, mirror — before
touching S2+. A slice that lands cleanly proves the pipeline before the risky
slices depend on it.

## Step 5 — per-batch verification

After each batch: assert the target file's sha matches the value you predicted
in the rehearsal, and confirm the ledger (`~/.hermes/skills/.curator_ledger.jsonl`)
gained a row. A batch that returned success but did not change the file is not
applied.

## Step 6 — sync the copies by mode, not wholesale

Profile copies are physically independent and **frequently diverged** — they may
carry files the default tree lacks (eval harnesses, extra `references/`,
`templates/`). Choose per skill:

| mode | condition | action |
|---|---|---|
| M1 whole copy | the copy is byte-identical to the default pre-change | copy the changed files over |
| M2 add only | the copy diverged, change only adds files | copy just the new files; never touch its `SKILL.md` |
| M3 replay | the copy diverged, change rewrites `SKILL.md` | replay the same old→new edit onto the copy |

Never `rsync`/`cp -r` a skill over a diverged copy: it deletes the copy's own
files, and a deletion never shows up in a diff that only lists added files.
A skill absent from a profile stays absent — syncing it there would change that
worker's tool surface.

The <private-backup-mirror> mirror is the exception: it is a sanitized full copy of the
default tree, refreshed by the backup script alone (never by hand — hand-copying
re-introduces literal secrets). Verify the remote HEAD equals the local HEAD
after the push; the script's exit code does not prove the push landed.

## Step 7 — report the residue

State what is still queued, why each remaining proposal is blocked (bad
frontmatter, anchor conflict, path collision), and what decision you need.
Do not report the queue as "handled" when proposals remain — it is only handled
when every record has a destination.
