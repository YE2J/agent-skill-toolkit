#!~/.hermes/hermes-agent/venv/bin/python3
"""Measure the trigger rate of a Hermes skill description.

Adapted from the upstream skill-creator trigger evaluator. The three
structural changes:

  * the model is reached through a direct OpenAI-compatible provider call
    (the upstream version shelled out to an external command line program,
    which does not exist on this machine);
  * the candidate skill is injected through Hermes' own skills-index
    renderer, so the model sees the same index block the production agent
    sees;
  * a trigger means: the model called the ``skill_view`` tool with the
    candidate skill's name in the ``name`` argument. Loading some *other*
    skill, or listing the skills, is not a trigger.

Two configurations are measured for every eval case:

  with_skill     the candidate skill is advertised in the index;
  without_skill  the candidate skill is absent, everything else is the same.

That gives the A/B baseline: the difference between the two groups is the
marginal contribution of the candidate skill to correct routing. In the
without_skill group a case that *should* trigger cannot trigger (the skill
is not on offer), so that group scores at best the fraction of negative
cases; the with_skill group scores the routing accuracy.

Results are written as JSON to stdout and, in addition, into a workspace
directory laid out for the benchmark aggregator::

    <workspace>/eval-<n>/<config>/run-<k>/grading.json

which is the directory shape ``aggregate_benchmark.py`` consumes.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_common import (  # noqa: E402
    DEFAULT_API_KEY_NAME,
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_TIMEOUT,
    chat_completion,
    clip_description,
    detect_trigger,
    hermes_skill_tools,
    iter_tool_calls,
    list_installed_skills,
    load_eval_set,
    parse_skill_md,
    render_skills_index,
)

CONFIGS = ("with_skill", "without_skill")

# The skill root is the parent of scripts/; the default workspace lives there.
SKILL_ROOT = Path(__file__).resolve().parent.parent


# --------------------------------------------------------------------------
# Trigger verdict
#
# The rule: a trigger is a skill_view tool call whose "name" argument is the
# candidate skill's name. Loading some *other* skill, or calling skills_list,
# is NOT a trigger -- the model may well fire a different skill at an
# unrelated query, and counting that as a trigger would inflate the rate.
# --------------------------------------------------------------------------
def skill_view_calls(calls: list[dict[str, Any]], candidate_name: str) -> list[dict[str, Any]]:
    """The skill_view calls that loaded the candidate skill."""
    matched = []
    for call in calls or []:
        if call.get("name") != "skill_view":
            continue
        arguments = call.get("arguments") or {}
        if arguments.get("name") == candidate_name:
            matched.append(call)
    return matched


def triggered(calls: list[dict[str, Any]], candidate_name: str) -> bool:
    """True when the model loaded the candidate skill."""
    return bool(skill_view_calls(calls, candidate_name))


def _self_check_trigger_rule() -> None:
    """The local rule above and eval_common.detect_trigger must agree.

    eval_common owns the shared helper; this file keeps its own explicit
    copy so the judgement is readable next to the code that uses it. This
    check fails loudly if the two ever drift apart.
    """
    candidate = "candidate-skill"
    payloads = [
        [],
        [{"name": "skill_view", "arguments": {"name": candidate}}],
        [{"name": "skill_view", "arguments": {"name": "other-skill"}}],
        [{"name": "skill_view", "arguments": {}}],
        [{"name": "skills_list", "arguments": {}}],
        [
            {"name": "skills_list", "arguments": {}},
            {"name": "skill_view", "arguments": {"name": "other-skill"}},
            {"name": "skill_view", "arguments": {"name": candidate, "file_path": "references/x.md"}},
        ],
    ]
    for calls in payloads:
        if triggered(calls, candidate) != detect_trigger(calls, candidate):
            raise AssertionError(
                "trigger rule mismatch between run_trigger_eval and eval_common: "
                f"{calls!r}"
            )


# --------------------------------------------------------------------------
# Catalog construction
# --------------------------------------------------------------------------
def resolve_candidate(
    skill_name: str | None,
    skill_path: str | None,
    description_override: str | None,
    raw_description: bool,
) -> dict[str, Any]:
    """Resolve the skill under test: its name and the description to advertise."""
    if skill_path:
        path = Path(skill_path)
        name, description, _content = parse_skill_md(path)
        located = str(path)
    elif skill_name:
        installed = list_installed_skills()
        match = next((s for s in installed if s["name"] == skill_name), None)
        if match is None:
            raise SystemExit(f"Error: no installed skill named {skill_name!r}")
        name = match["name"]
        description = match["description"]
        located = match.get("path", "")
    else:
        raise SystemExit("Error: one of --skill-name or --skill-path is required")

    advertised = description_override if description_override is not None else description
    injected = advertised if raw_description else clip_description(advertised)
    return {
        "name": name,
        "description": advertised,
        "injected_description": injected,
        "raw_description": raw_description,
        "path": located,
    }


def build_catalog(
    candidate: dict[str, Any],
    distractors: list[dict[str, Any]],
    with_candidate: bool,
) -> list[tuple[str, str]]:
    """The (name, description) pairs rendered into the skills index."""
    catalog: list[tuple[str, str]] = []
    if with_candidate:
        catalog.append((candidate["name"], candidate["injected_description"]))
    for skill in distractors:
        if skill["name"] == candidate["name"]:
            continue
        catalog.append((skill["name"], clip_description(skill["description"])))
    return catalog


def pick_distractors(candidate_name: str, count: int) -> list[dict[str, Any]]:
    """Pick real installed skills to compete with the candidate for attention."""
    if count <= 0:
        return []
    picked = []
    for skill in list_installed_skills():
        if skill["name"] == candidate_name:
            continue
        picked.append(skill)
        if len(picked) >= count:
            break
    return picked


# --------------------------------------------------------------------------
# One model call
# --------------------------------------------------------------------------
def ask_once(
    query: str,
    catalog: list[tuple[str, str]],
    candidate_name: str,
    model: str,
    base_url: str,
    api_key_env: str,
    timeout: int,
    temperature: float,
) -> dict[str, Any]:
    """Ask one query with the skills index in the system prompt.

    Returns ``{"triggered": bool, "tool_calls": [...], "error": str|None,
    "elapsed_s": float}``.
    """
    system_prompt = render_skills_index(catalog)
    response = chat_completion(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": query},
        ],
        tools=hermes_skill_tools(),
        model=model,
        base_url=base_url,
        api_key_name=api_key_env,
        timeout=timeout,
        temperature=temperature,
        max_tokens=4000,
        retries=2,
    )
    if not response["ok"]:
        return {
            "triggered": False,
            "tool_calls": [],
            "error": response["error"],
            "elapsed_s": response.get("elapsed_s", 0.0),
        }

    calls = iter_tool_calls(response["message"])
    return {
        "triggered": triggered(calls, candidate_name),
        "tool_calls": calls,
        "error": None,
        "elapsed_s": response.get("elapsed_s", 0.0),
    }


def describe_calls(calls: list[dict[str, Any]]) -> str:
    """Human-readable evidence trail for one model call."""
    if not calls:
        return "no tool calls"
    parts = []
    for call in calls:
        arguments = call.get("arguments") or {}
        rendered = ", ".join(f"{k}={v!r}" for k, v in sorted(arguments.items()))
        parts.append(f"{call.get('name', '')}({rendered})")
    return "; ".join(parts)


# --------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------
def evaluate_config(
    eval_items: list[dict[str, Any]],
    catalog: list[tuple[str, str]],
    candidate_name: str,
    runs_per_query: int,
    num_workers: int,
    timeout: int,
    model: str,
    base_url: str,
    api_key_env: str,
    temperature: float,
) -> dict[str, Any]:
    """Evaluate every case once per repetition and summarise per case."""
    jobs: list[tuple[int, int, dict[str, Any]]] = []
    for case_index, item in enumerate(eval_items):
        for run_index in range(runs_per_query):
            jobs.append((case_index, run_index, item))

    outcomes: dict[int, list[dict[str, Any]]] = {i: [] for i in range(len(eval_items))}

    with ThreadPoolExecutor(max_workers=max(1, num_workers)) as executor:
        futures = {
            executor.submit(
                ask_once,
                item["query"],
                catalog,
                candidate_name,
                model,
                base_url,
                api_key_env,
                timeout,
                temperature,
            ): (case_index, run_index)
            for case_index, run_index, item in jobs
        }
        for future in as_completed(futures):
            case_index, run_index = futures[future]
            try:
                outcome = future.result()
            except Exception as exc:  # pragma: no cover - defensive
                outcome = {
                    "triggered": False,
                    "tool_calls": [],
                    "error": f"{type(exc).__name__}: {exc}"[:300],
                    "elapsed_s": 0.0,
                }
            outcome["run_index"] = run_index
            outcomes[case_index].append(outcome)

    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for case_index, item in enumerate(eval_items):
        runs = sorted(outcomes[case_index], key=lambda o: o["run_index"])
        errored = [r for r in runs if r.get("error")]
        usable = [r for r in runs if not r.get("error")]
        for run in errored:
            errors.append(
                {
                    "query": item["query"],
                    "run": run["run_index"],
                    "error": run["error"],
                }
            )
        if not usable:
            # Every repetition of this case failed: it cannot be scored.
            results.append(
                {
                    "query": item["query"],
                    "should_trigger": item["should_trigger"],
                    "trigger_rate": 0.0,
                    "triggers": 0,
                    "runs": 0,
                    "pass": False,
                    "errored": True,
                    "evidence": describe_calls([]),
                    "runs_detail": [],
                }
            )
            continue

        triggers = sum(1 for r in usable if r["triggered"])
        trigger_rate = triggers / len(usable)
        results.append(
            {
                "query": item["query"],
                "should_trigger": item["should_trigger"],
                "trigger_rate": trigger_rate,
                "triggers": triggers,
                "runs": len(usable),
                "pass": None,  # filled in by apply_threshold()
                "errored": False,
                "evidence": describe_calls(usable[0]["tool_calls"]),
                "runs_detail": [
                    {
                        "run": r["run_index"] + 1,
                        "triggered": bool(r["triggered"]),
                        "error": r.get("error"),
                        "evidence": describe_calls(r["tool_calls"]),
                        "elapsed_s": r.get("elapsed_s", 0.0),
                    }
                    for r in runs
                ],
            }
        )
    return {"results": results, "errors": errors}


def apply_threshold(results: list[dict[str, Any]], trigger_threshold: float) -> dict[str, Any]:
    """Score each case and summarise. A case passes when the trigger rate
    lands on the expected side of the threshold."""
    for result in results:
        if result["errored"]:
            result["pass"] = False
            continue
        if result["should_trigger"]:
            result["pass"] = result["trigger_rate"] >= trigger_threshold
        else:
            result["pass"] = result["trigger_rate"] < trigger_threshold

    scored = [r for r in results if not r["errored"]]
    passed = sum(1 for r in scored if r["pass"])
    total = len(scored)
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": (passed / total) if total else 0.0,
        "errored": len(results) - len(scored),
    }


def evaluate_description(
    eval_items: list[dict[str, Any]],
    candidate: dict[str, Any],
    distractors: list[dict[str, Any]],
    *,
    with_candidate: bool = True,
    runs_per_query: int = 3,
    num_workers: int = 10,
    timeout: int = DEFAULT_TIMEOUT,
    trigger_threshold: float = 0.5,
    model: str = DEFAULT_MODEL,
    base_url: str = DEFAULT_BASE_URL,
    api_key_env: str = DEFAULT_API_KEY_NAME,
    temperature: float = 1.0,
) -> dict[str, Any]:
    """Evaluate one description against one eval set.

    Returns ``{"results": [...], "summary": {...}, "errors": [...],
    "elapsed_s": float}`` -- the shape the improvement loop consumes.
    """
    catalog = build_catalog(candidate, distractors, with_candidate=with_candidate)
    started = time.time()
    group = evaluate_config(
        eval_items=eval_items,
        catalog=catalog,
        candidate_name=candidate["name"],
        runs_per_query=runs_per_query,
        num_workers=num_workers,
        timeout=timeout,
        model=model,
        base_url=base_url,
        api_key_env=api_key_env,
        temperature=temperature,
    )
    group["summary"] = apply_threshold(group["results"], trigger_threshold)
    group["elapsed_s"] = round(time.time() - started, 2)
    group["catalog"] = catalog
    return group


# --------------------------------------------------------------------------
# Workspace output (layout consumed by aggregate_benchmark.py)
# --------------------------------------------------------------------------
def write_workspace(
    workspace: Path,
    eval_items: list[dict[str, Any]],
    groups: dict[str, dict[str, Any]],
    runs_per_query: int,
    meta: dict[str, Any],
) -> None:
    """Write one grading.json per (case, configuration, repetition).

    Each repetition carries its own verdict, so the aggregator sees the real
    spread across repetitions rather than a single averaged number.
    """
    for case_index, item in enumerate(eval_items):
        eval_dir = workspace / f"eval-{case_index}"
        eval_dir.mkdir(parents=True, exist_ok=True)
        (eval_dir / "eval_metadata.json").write_text(
            json.dumps(
                {
                    "eval_id": case_index,
                    "query": item["query"],
                    "should_trigger": item["should_trigger"],
                    "runs_per_query": runs_per_query,
                    **meta,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        for config, group in groups.items():
            result = group["results"][case_index]
            details = result.get("runs_detail") or []
            for run_index in range(1, runs_per_query + 1):
                detail = next((d for d in details if d["run"] == run_index), None)
                if detail is None:
                    triggered = False
                    evidence = "repetition missing"
                    errored = True
                else:
                    triggered = bool(detail["triggered"])
                    evidence = detail["evidence"]
                    errored = bool(detail.get("error"))
                if errored:
                    passes = False
                elif item["should_trigger"]:
                    passes = triggered
                else:
                    passes = not triggered

                grading = {
                    "expectations": [
                        {
                            "text": (
                                f"skill_view called with name={meta['skill_name']!r} "
                                f"for query: {item['query']}"
                            ),
                            "passed": passes,
                            "evidence": evidence,
                        }
                    ],
                    "summary": {
                        "passed": 1 if passes else 0,
                        "failed": 0 if passes else 1,
                        "total": 1,
                        "pass_rate": 1.0 if passes else 0.0,
                    },
                    "execution_metrics": {
                        "total_tool_calls": 0,
                        "total_steps": 1,
                        "errors_encountered": 1 if errored else 0,
                        "output_chars": 0,
                    },
                    "timing": {"total_duration_seconds": (detail or {}).get("elapsed_s", 0.0)},
                    "user_notes_summary": {"uncertainties": [], "needs_review": [], "workarounds": []},
                }
                run_dir = eval_dir / config / f"run-{run_index}"
                run_dir.mkdir(parents=True, exist_ok=True)
                (run_dir / "grading.json").write_text(
                    json.dumps(grading, indent=2, ensure_ascii=False), encoding="utf-8"
                )
                # The review page finds a run by its outputs/ directory and
                # reads the prompt from eval_metadata.json next to it.
                outputs_dir = run_dir / "outputs"
                outputs_dir.mkdir(parents=True, exist_ok=True)
                (run_dir / "eval_metadata.json").write_text(
                    json.dumps(
                        {
                            "eval_id": case_index,
                            "prompt": item["query"],
                            "query": item["query"],
                            "should_trigger": item["should_trigger"],
                            "configuration": config,
                            "run_number": run_index,
                            **meta,
                        },
                        indent=2,
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                (outputs_dir / "trigger_evidence.json").write_text(
                    json.dumps(
                        {
                            "skill_name": meta["skill_name"],
                            "query": item["query"],
                            "should_trigger": item["should_trigger"],
                            "configuration": config,
                            "run_number": run_index,
                            "triggered": triggered,
                            "errored": errored,
                            "evidence": evidence,
                        },
                        indent=2,
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Measure the trigger rate of a Hermes skill description"
    )
    parser.add_argument("--eval-set", required=True, help="Path to eval set JSON file")
    parser.add_argument("--skill-name", default=None, help="Name of the installed skill under test")
    parser.add_argument("--skill-path", default=None, help="Path to a skill directory holding SKILL.md")
    parser.add_argument("--description", default=None, help="Override the description to advertise")
    parser.add_argument(
        "--raw-description",
        action="store_true",
        help="Advertise the description unclipped (default: clipped to the 60-character index limit)",
    )
    parser.add_argument(
        "--distractors",
        type=int,
        default=5,
        help="Number of other installed skills to put in the index alongside the candidate",
    )
    parser.add_argument("--num-workers", type=int, default=10, help="Number of parallel model calls")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="Timeout per model call in seconds")
    parser.add_argument("--runs-per-query", type=int, default=3, help="Number of repetitions per query")
    parser.add_argument("--trigger-threshold", type=float, default=0.5, help="Trigger rate threshold")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Model to call")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="OpenAI-compatible base URL")
    parser.add_argument("--api-key-env", default=DEFAULT_API_KEY_NAME, help="Environment variable holding the API key")
    parser.add_argument(
        "--temperature",
        type=float,
        default=1.0,
        help="Sampling temperature (default 1.0, so repetitions show the model's real spread)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory for the benchmark workspace (default: <skill root>/workspace)",
    )
    parser.add_argument(
        "--no-workspace",
        action="store_true",
        help="Do not write the benchmark workspace, only print JSON",
    )
    parser.add_argument("--verbose", action="store_true", help="Print progress to stderr")
    args = parser.parse_args()

    _self_check_trigger_rule()

    eval_items = load_eval_set(Path(args.eval_set))
    candidate = resolve_candidate(
        args.skill_name, args.skill_path, args.description, args.raw_description
    )
    distractors = pick_distractors(candidate["name"], args.distractors)

    if args.verbose:
        print(f"Skill: {candidate['name']}", file=sys.stderr)
        print(f"Description: {candidate['description']}", file=sys.stderr)
        print(f"Injected: {candidate['injected_description']}", file=sys.stderr)

    groups: dict[str, dict[str, Any]] = {}
    for config in CONFIGS:
        if args.verbose:
            print(f"[{config}] evaluating {len(eval_items)} case(s)", file=sys.stderr)
        group = evaluate_description(
            eval_items,
            candidate,
            distractors,
            with_candidate=(config == "with_skill"),
            runs_per_query=args.runs_per_query,
            num_workers=args.num_workers,
            timeout=args.timeout,
            trigger_threshold=args.trigger_threshold,
            model=args.model,
            base_url=args.base_url,
            api_key_env=args.api_key_env,
            temperature=args.temperature,
        )
        groups[config] = group
        if args.verbose:
            summary = group["summary"]
            print(
                f"[{config}] {summary['passed']}/{summary['total']} passed "
                f"({summary['errored']} errored) in {group['elapsed_s']}s",
                file=sys.stderr,
            )

    with_skill = groups["with_skill"]
    without_skill = groups["without_skill"]
    false_triggers = [
        r for r in with_skill["results"] if not r["should_trigger"] and r["triggers"] > 0
    ]

    output = {
        "skill_name": candidate["name"],
        "description": candidate["description"],
        "injected_description": candidate["injected_description"],
        "eval_set": str(Path(args.eval_set).resolve()),
        "runs_per_query": args.runs_per_query,
        "trigger_threshold": args.trigger_threshold,
        "model": args.model,
        "groups": {
            config: {"results": group["results"], "summary": group["summary"]}
            for config, group in groups.items()
        },
        "results": with_skill["results"],
        "summary": with_skill["summary"],
        "false_triggers": [r["query"] for r in false_triggers],
        "errors": with_skill["errors"] + without_skill["errors"],
        "notes": (
            "with_skill advertises the candidate in the skills index; without_skill omits it "
            "and keeps every other skill identical. The delta between the two pass rates is "
            "the candidate's marginal contribution to correct routing. A direct provider call "
            "does not reproduce the full runtime context of a live session (other tools, "
            "memory, session history), so these numbers are a lower bound."
        ),
    }

    if not args.no_workspace:
        if args.output_dir:
            workspace = Path(args.output_dir).resolve()
        else:
            workspace = SKILL_ROOT / "workspace"
        write_workspace(
            workspace,
            eval_items,
            groups,
            args.runs_per_query,
            {"skill_name": candidate["name"], "model": args.model},
        )
        output["workspace"] = str(workspace)
        if args.verbose:
            print(f"Workspace: {workspace}", file=sys.stderr)

    print(json.dumps(output, indent=2, ensure_ascii=False))

    if output["errors"]:
        print(
            f"Warning: {len(output['errors'])} model call(s) failed; "
            "those repetitions were excluded from the scores.",
            file=sys.stderr,
        )
        raise SystemExit(2)


if __name__ == "__main__":
    main()
