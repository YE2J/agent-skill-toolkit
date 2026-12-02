# Decision Models ("System One") & Open-Weight Recreations

Concise depth for the "can model X run locally / is X better than Y" class. Companion rules live in SKILL.md § Local Model Feasibility & Benchmark Claims.

## What this class of model is

A decision model takes a `state` (string / JSON / list of strings) plus typed *questions*, and returns numbers — never generated text. Three primitives, shared across implementations:

| Primitive | Returns | Typical use |
|---|---|---|
| `choice` | selected option + probability per option + confidence | routing, intent, tool selection |
| `score` | probability-weighted score on an ordinal rubric | urgency, severity, risk |
| `noul` / `boolean` | P(true) | yes/no gates, jailbreak / spam detection |

All questions in one call are evaluated in parallel against the same state, so adding questions barely changes latency. Two design consequences worth stating to the user: outputs are **type-safe but not necessarily correct**, and the `confidence` field is the whole point — it is what turns a decision into a three-way branch (auto-act / escalate to a bigger model / human review).

## Two artifacts that must not be conflated

| Artifact | Nature | What "local" means |
|---|---|---|
| Official flagship (closed, API-only) | weights withheld, early-access/waitlist gating, per-token pricing, no customer fine-tuning | ❌ cannot run locally at all |
| Community open-weight recreation | Apache-2.0 (or similar), `pip install <pkg>`, weights on Hugging Face, own fine-tuning notebook | ✅ runs locally; a *recreation*, not the original weights |

A recreation appearing days after a closed launch is normal in this class, and its numbers belong to it alone. Check the license and the checkpoint list before saying anything about reproducibility.

## Probe the weights (no install needed)

```bash
for m in <owner>/<base> <owner>/<multilingual> <owner>/<task-tuned>; do
  curl -s "https://huggingface.co/api/models/$m?blobs=true" -o /tmp/m.json
  # read_file /tmp/m.json: sum siblings[].size for the download footprint,
  # cardData.license for the license, and note which backbone each checkpoint uses
 done
```

Family shape seen in practice: one backbone per checkpoint with materially different context windows and parameters (a base encoder vs a multilingual encoder vs a task-tuned head), so "the model's accuracy" is an under-specified question until the checkpoint is named.

## Local run recipe (macOS / Apple Silicon)

```bash
uv venv <scratch>/<model>-env --python 3.12      # system python3 may be < 3.10; SDKs usually require ≥3.10
source <scratch>/<model>-env/bin/activate
uv pip install <pkg>                              # verify: print torch version + mps availability
```

Minimal probe script pattern — print a per-case line and the aggregates, so every claim in the report traces to a line of output:

```python
from <pkg> import Agent                     # device chosen by env var: cpu vs mps
agent = Agent(repo_id, device=os.environ["DEV"])
# time the load, then loop cases: predict(state, questions) -> answers[q]["choice"], ["confidence"], ["probabilities"]
# report: load time, cold first call, p50/min/max of the warm calls, accuracy vs expected
```

Measure resident memory by sampling a *child* process from a parent, not in-process:

```python
# parent: subprocess.Popen(child) that loads + predicts then sleeps; sample with:
#   ps -o rss= -p <pid>            -> KB on macOS; divide by 1048576 for GB
# resource.getrusage(...).ru_maxrss on macOS returns a meaningless huge number — do not report it
```

Run the same script with `DEV=cpu` and `DEV=mps` and report both columns. Observed shape (a ~320M-parameter encoder decision model on an M4 / 16 GB): CPU = fast cold first call, slower warm; MPS = slow cold first call (graph compile), faster warm, and roughly half the resident memory. Only the MPS row is misleading and only the CPU row is too.

## Benchmark checks before believing any accuracy number

1. **Which checkpoint, and was it fine-tuned on the benchmark's training split?** A headline hard-label score is routinely from a checkpoint trained on that split; the zero-shot base checkpoints of the same family can land *below the majority-class baseline*.
2. **Compute the majority-class baseline** for the task at hand and quote it next to the model's score. "Below always-picking-the-most-common-label" is a verdict, not a nuance.
3. **Read soft accuracy and calibration error (ECE), not hard labels alone.** Published third-party comparisons of this class have shown one model winning hard-label accuracy while losing both distribution-aware accuracy and calibration — the latter two are what confidence-gated routing depends on.
4. **Treat published comparisons as unpaired unless proven otherwise.** Different sample sizes, different label counts, and one side being a vendor's own eval set all break the comparison. Say "independent but unpaired" rather than implying a controlled head-to-head.
5. **Do not let a self-authored mini test set become the headline.** If one is used at all, print n, who labelled it, and the triviality of the task next to the number.

## The deployment shape that actually works locally

Not "local small model replaces the big one", but a **cascade**: local decision model answers everything cheaply, and requests whose `confidence` falls under a threshold escalate to a big model (or to a human). Published third-party measurements of this class put a cascade at parity with the expensive closed model on accuracy while still being markedly faster. Design the threshold on your own data, and treat `confidence` (calibrated) as the gate — not any auxiliary "act" probability field, which can sit at ~1.0 regardless of correctness.

Pre-first-use caveats to hand the user with any local recommendation: the first inference after load can be >1 s even when steady state is milliseconds — warm it before serving; multilingual checkpoints can be systematically over-confident on Chinese input relative to English, so a higher auto-approve threshold is needed there; and a yes/no primitive on some checkpoints compresses probabilities toward the middle, so express binary decisions as a two-option `choice` instead.

## Report template

| Section | Content |
|---|---|
| 一句话结论 | can / cannot run locally, and what the locally-runnable artifact actually is |
| 路径对比表 | official vs recreation vs other community ports — 能本地吗 + evidence column |
| 实测表 | per device: download size, load time, cold call, warm p50, resident RSS |
| 效果表 | hard label / soft accuracy / ECE with the checkpoint named, plus the majority-class baseline |
| 下一步 | numbered options, recommendation first, 「我的倾向」 column, explicit default |
