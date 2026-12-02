# Evaluating a third-party project against a problem in YOUR OWN stack

Use when the user asks "is there a GitHub project that solves problem X for me?"
where X is a defect or limit inside a system you already own (an agent runtime,
a pipeline, a budget). The generic repo-sweep flow in SKILL.md finds candidates;
this file covers the part that decides whether any of them should be installed.

## Step 1 — Find the root cause in your own source BEFORE ranking candidates

The honest answer to "is there a project that solves this" is frequently **"the
bug is in your code"**. Establish that first, or you will rank libraries against
a symptom they cannot address.

- Read the code path that produces the symptom, not the docs about it.
- Note what is actually **wired into the production path** versus what merely
  exists in the repo. A `grep` that shows the import only under `evals/`,
  `tests/`, or a rarely-invoked CLI is not coverage.
- Name the specific defect (wrong arithmetic, heuristic where an exact value
  exists, a branch that gives up instead of retrying). A named defect is
  actionable; "the library handles it" is not.

Only after this should you decide a dependency is warranted.

## Step 2 — A dependency that is installed but unwired is worse than absent

Presence in the environment proves only that someone installed it. Prove the
call path:

```bash
grep -rn "import <pkg>\|<pkg>\." --include=*.py . | grep -v "^./venv"
```

Then classify each hit: production hot path / CLI / test / eval. If every hit is
in tests or evals, the package is **not** in the serving path — and the report
must say so, because "we have tiktoken installed" reads as coverage when it is
not.

## Step 3 — Measure candidates against an authoritative oracle

Do not rank estimators on their README. Build a small corpus spanning the
content types that actually traverse the path, then score each candidate.

**Corpus design.** Include at least: prose in the target language(s), source
code, a single structured tool payload, and a *batch* of tool rows (the case
that breaks naive estimators). Average error over a mixed corpus hides
per-class failure.

**Oracle.** Prefer the provider's own exact count over any third-party
tokenizer:

- Anthropic-compatible providers: `POST /v1/messages/count_tokens` returns
  `{"input_tokens": N}` and accepts the same `model`/`messages`/`system`/`tools`
  shape as the real call — so it is directly comparable.
- OpenAI-compatible providers: the `usage` block of one live call.
- Otherwise: a local tokenizer from the model's own weights.

**Score.** Signed error per content class, plus mean and mean-absolute error,
plus latency. Per-class rows are the deliverable — an estimator that is
close on prose and catastrophic on tool output fails in production even with a
good average.

## Step 4 — Prefer the provider-native endpoint, and price its latency

If the vendor ships an exact counting endpoint, a local tokenizer built for a
*different* vendor's BPE is wrong by construction — not "approximate", but
systematically mis-scaled for that model's vocabulary.

Latency belongs in the fit table, not a footnote. A network round-trip per
estimate is a real cost in a hot path; report the measured p50 and the
worst case, and let the caller decide whether it fits the budget. A
zero-install exact endpoint and a fast local approximation are different
propositions, not competing implementations of the same thing.

## Step 5 — Map symptoms to the single root cause

An estimator's error is usually **bidirectional**, and the two directions
produce opposite symptoms:

| Direction | Effect | Observable symptom |
|---|---|---|
| overestimates | budget consumed early | compaction fires prematurely, context is discarded before it is needed |
| underestimates | budget appears available | the request overflows and is rejected mid-flight |

When both symptoms appear in the same system, suspect one estimator with both
error directions rather than two unrelated bugs — and say so, because it is
what makes the recommendation credible and testable.

## Step 6 — Report shape

1. Root cause in your own code, with file:line.
2. Candidate table: candidate / what it claims / what it actually fixes here /
   verdict (install, borrow-the-idea, reject) with a one-clause reason.
3. Measurement table (per-class error + latency) for the candidates worth
   comparing.
4. Recommended next step, numbered, one object at a time, with the runbook
   gate before touching the production path.
5. Name what was NOT verified.

## Pitfalls

- **Do not install to evaluate.** If the candidate's fit can be decided by
  reading its README plus the local root cause, no install is needed; an
  install adds a dependency, a version pin, and a failure surface to a
  conclusion you already have.
- **Do not treat "the library exists" as "the library is used".** See Step 2.
- **Do not average away a per-class failure.** A mean absolute error of 25%
  can hide one class at +111%.
- **Do not let a stale mental model survive a source check.** Configuration
  values and code paths drift; re-read them. A previously-held belief about
  which model or component is active is a hypothesis to re-verify, not a fact
  to carry into the report.
- **Do not silently drop an untested candidate.** Say "judged from README"
  versus "measured this session".
