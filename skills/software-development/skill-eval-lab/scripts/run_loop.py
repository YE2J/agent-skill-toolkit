#!~/.hermes/hermes-agent/venv/bin/python3
"""Run the evaluate-and-improve loop for a Hermes skill description.

Adapted from the upstream skill-creator loop. What is preserved verbatim in
spirit (and is the whole point of the script):

  * the stratified train/test split of the eval set -- the optimiser only
    ever sees the train half, the test half is the honest score;
  * the best iteration is chosen by the TEST score, not the train score, so
    a description that merely memorised the train set cannot win;
  * the test scores are blinded before the history is handed to the
    improving model, so it cannot optimise against the held-out set.

What changed: the model is reached through a direct provider call and the
candidate skill is advertised through Hermes' own skills-index renderer
(both handled by the two companion scripts).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_common import (  # noqa: E402
    DEFAULT_API_KEY_NAME,
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_TIMEOUT,
    clip_description,
)
from improve_description import improve_description  # noqa: E402
from run_trigger_eval import evaluate_description, pick_distractors, resolve_candidate  # noqa: E402

SKILL_ROOT = Path(__file__).resolve().parent.parent


def _load_generate_html():
    """Import the sibling report generator (same directory, not a package)."""
    try:
        from generate_report import generate_html  # type: ignore

        return generate_html
    except Exception as exc:  # pragma: no cover - defensive
        print(f"Warning: HTML report unavailable ({exc})", file=sys.stderr)
        return None


# --------------------------------------------------------------------------
# Train/test split (stratified by should_trigger)
# --------------------------------------------------------------------------
def split_eval_set(
    eval_set: list[dict[str, Any]], holdout: float, seed: int = 42
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split the eval set into train and test sets, stratified by should_trigger."""
    random.seed(seed)

    trigger = [e for e in eval_set if e["should_trigger"]]
    no_trigger = [e for e in eval_set if not e["should_trigger"]]

    random.shuffle(trigger)
    random.shuffle(no_trigger)

    n_trigger_test = max(1, int(len(trigger) * holdout))
    n_no_trigger_test = max(1, int(len(no_trigger) * holdout))

    test_set = trigger[:n_trigger_test] + no_trigger[:n_no_trigger_test]
    train_set = trigger[n_trigger_test:] + no_trigger[n_no_trigger_test:]

    return train_set, test_set


# --------------------------------------------------------------------------
# The loop
# --------------------------------------------------------------------------
def run_loop(
    eval_set: list[dict[str, Any]],
    skill_path: str | None,
    skill_name: str | None,
    description_override: str | None,
    num_workers: int,
    timeout: int,
    max_iterations: int,
    runs_per_query: int,
    trigger_threshold: float,
    holdout: float,
    model: str,
    verbose: bool,
    live_report_path: Path | None = None,
    log_dir: Path | None = None,
    base_url: str = DEFAULT_BASE_URL,
    api_key_env: str = DEFAULT_API_KEY_NAME,
    temperature: float = 1.0,
    raw_description: bool = False,
    distractors: int = 5,
) -> dict[str, Any]:
    """Run the eval + improvement loop and return the best description found."""
    candidate = resolve_candidate(skill_name, skill_path, description_override, raw_description)
    name = candidate["name"]
    original_description = candidate["description"]
    current_description = original_description

    # Split into train/test if holdout > 0
    if holdout > 0:
        train_set, test_set = split_eval_set(eval_set, holdout)
        if verbose:
            print(
                f"Split: {len(train_set)} train, {len(test_set)} test (holdout={holdout})",
                file=sys.stderr,
            )
    else:
        train_set = eval_set
        test_set = []

    competitor_skills = pick_distractors(name, distractors)

    history: list[dict[str, Any]] = []
    exit_reason = "unknown"

    for iteration in range(1, max_iterations + 1):
        if verbose:
            print(f"\n{'=' * 60}", file=sys.stderr)
            print(f"Iteration {iteration}/{max_iterations}", file=sys.stderr)
            print(f"Description: {current_description}", file=sys.stderr)
            print(f"{'=' * 60}", file=sys.stderr)

        # Evaluate train + test together in one batch for parallelism
        all_queries = train_set + test_set
        t0 = time.time()
        # Advertise the description exactly as the production index would: the
        # candidate row carries the (clipped) description under test.
        iteration_candidate = {
            **candidate,
            "description": current_description,
            "injected_description": (
                current_description
                if candidate["raw_description"]
                else clip_description(current_description)
            ),
        }
        all_results = evaluate_description(
            all_queries,
            iteration_candidate,
            competitor_skills,
            with_candidate=True,
            runs_per_query=runs_per_query,
            num_workers=num_workers,
            timeout=timeout,
            trigger_threshold=trigger_threshold,
            model=model,
            base_url=base_url,
            api_key_env=api_key_env,
            temperature=temperature,
        )
        eval_elapsed = time.time() - t0

        # Split results back into train/test by matching queries
        train_queries_set = {q["query"] for q in train_set}
        train_result_list = [r for r in all_results["results"] if r["query"] in train_queries_set]
        test_result_list = [r for r in all_results["results"] if r["query"] not in train_queries_set]

        train_passed = sum(1 for r in train_result_list if r["pass"])
        train_total = len(train_result_list)
        train_summary = {
            "passed": train_passed,
            "failed": train_total - train_passed,
            "total": train_total,
        }
        train_results = {"results": train_result_list, "summary": train_summary}

        if test_set:
            test_passed = sum(1 for r in test_result_list if r["pass"])
            test_total = len(test_result_list)
            test_summary = {
                "passed": test_passed,
                "failed": test_total - test_passed,
                "total": test_total,
            }
            test_results = {"results": test_result_list, "summary": test_summary}
        else:
            test_results = None
            test_summary = None

        history.append(
            {
                "iteration": iteration,
                "description": current_description,
                "train_passed": train_summary["passed"],
                "train_failed": train_summary["failed"],
                "train_total": train_summary["total"],
                "train_results": train_results["results"],
                "test_passed": test_summary["passed"] if test_summary else None,
                "test_failed": test_summary["failed"] if test_summary else None,
                "test_total": test_summary["total"] if test_summary else None,
                "test_results": test_results["results"] if test_results else None,
                # For backward compat with the report generator
                "passed": train_summary["passed"],
                "failed": train_summary["failed"],
                "total": train_summary["total"],
                "results": train_results["results"],
            }
        )

        # Write live report if path provided
        if live_report_path:
            partial_output = {
                "original_description": original_description,
                "best_description": current_description,
                "best_score": "in progress",
                "iterations_run": len(history),
                "holdout": holdout,
                "train_size": len(train_set),
                "test_size": len(test_set),
                "history": history,
            }
            generate_html = _load_generate_html()
            if generate_html is not None:
                live_report_path.write_text(
                    generate_html(partial_output, auto_refresh=True, skill_name=name),
                    encoding="utf-8",
                )

        if verbose:

            def print_eval_stats(label, results, elapsed):
                pos = [r for r in results if r["should_trigger"]]
                neg = [r for r in results if not r["should_trigger"]]
                tp = sum(r["triggers"] for r in pos)
                pos_runs = sum(r["runs"] for r in pos)
                fn = pos_runs - tp
                fp = sum(r["triggers"] for r in neg)
                neg_runs = sum(r["runs"] for r in neg)
                tn = neg_runs - fp
                total = tp + tn + fp + fn
                precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
                recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
                accuracy = (tp + tn) / total if total > 0 else 0.0
                print(
                    f"{label}: {tp + tn}/{total} correct, precision={precision:.0%} "
                    f"recall={recall:.0%} accuracy={accuracy:.0%} ({elapsed:.1f}s)",
                    file=sys.stderr,
                )
                for r in results:
                    status = "PASS" if r["pass"] else "FAIL"
                    rate_str = f"{r['triggers']}/{r['runs']}"
                    print(
                        f"  [{status}] rate={rate_str} expected={r['should_trigger']}: "
                        f"{r['query'][:60]}",
                        file=sys.stderr,
                    )

            print_eval_stats("Train", train_results["results"], eval_elapsed)
            if test_summary:
                print_eval_stats("Test ", test_results["results"], 0)

        if train_summary["failed"] == 0:
            exit_reason = f"all_passed (iteration {iteration})"
            if verbose:
                print(f"\nAll train queries passed on iteration {iteration}!", file=sys.stderr)
            break

        if iteration == max_iterations:
            exit_reason = f"max_iterations ({max_iterations})"
            if verbose:
                print(f"\nMax iterations reached ({max_iterations}).", file=sys.stderr)
            break

        # Improve the description based on train results
        if verbose:
            print("\nImproving description...", file=sys.stderr)

        t0 = time.time()
        # Strip test scores from history so the improving model can't see them
        blinded_history = [
            {k: v for k, v in h.items() if not k.startswith("test_")} for h in history
        ]
        new_description = improve_description(
            skill_name=name,
            skill_content=_skill_content(candidate, skill_path),
            current_description=current_description,
            eval_results=train_results,
            history=blinded_history,
            model=model,
            log_dir=log_dir,
            iteration=iteration,
            base_url=base_url,
            api_key_env=api_key_env,
        )
        improve_elapsed = time.time() - t0

        if verbose:
            print(f"Proposed ({improve_elapsed:.1f}s): {new_description}", file=sys.stderr)

        current_description = new_description

    # Find the best iteration by TEST score (or train if no test set).
    # This is the only guard against overfitting the train half.
    if test_set:
        best = max(history, key=lambda h: h["test_passed"] or 0)
        best_score = f"{best['test_passed']}/{best['test_total']}"
    else:
        best = max(history, key=lambda h: h["train_passed"])
        best_score = f"{best['train_passed']}/{best['train_total']}"

    if verbose:
        print(f"\nExit reason: {exit_reason}", file=sys.stderr)
        print(f"Best score: {best_score} (iteration {best['iteration']})", file=sys.stderr)

    return {
        "exit_reason": exit_reason,
        "skill_name": name,
        "original_description": original_description,
        "best_description": best["description"],
        "best_score": best_score,
        "best_train_score": f"{best['train_passed']}/{best['train_total']}",
        "best_test_score": f"{best['test_passed']}/{best['test_total']}" if test_set else None,
        "final_description": current_description,
        "iterations_run": len(history),
        "holdout": holdout,
        "train_size": len(train_set),
        "test_size": len(test_set),
        "history": history,
        "description_limit": 60,
        "notes": (
            "Descriptions are scored by direct provider calls with only the skills index in "
            "context; a live session also injects the full tool set, memory and session "
            "history, so these numbers are a lower bound on the real trigger rate."
        ),
    }


def _skill_content(candidate: dict[str, Any], skill_path: str | None) -> str:
    """The SKILL.md body, used as context for the improving model."""
    from eval_common import parse_skill_md

    if skill_path:
        _name, _description, content = parse_skill_md(Path(skill_path))
        return content
    located = candidate.get("path")
    if located:
        try:
            _name, _description, content = parse_skill_md(Path(located))
            return content
        except Exception:
            pass
    return candidate.get("description", "")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Run the eval + improve loop")
    parser.add_argument("--eval-set", required=True, help="Path to eval set JSON file")
    parser.add_argument("--skill-path", default=None, help="Path to a skill directory holding SKILL.md")
    parser.add_argument("--skill-name", default=None, help="Name of the installed skill under test")
    parser.add_argument("--description", default=None, help="Override starting description")
    parser.add_argument("--num-workers", type=int, default=10, help="Number of parallel workers")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="Timeout per query in seconds")
    parser.add_argument("--max-iterations", type=int, default=5, help="Max improvement iterations")
    parser.add_argument("--runs-per-query", type=int, default=3, help="Number of runs per query")
    parser.add_argument("--trigger-threshold", type=float, default=0.5, help="Trigger rate threshold")
    parser.add_argument(
        "--holdout", type=float, default=0.4, help="Fraction of eval set to hold out for testing (0 to disable)"
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Model for improvement")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="OpenAI-compatible base URL")
    parser.add_argument(
        "--api-key-env", default=DEFAULT_API_KEY_NAME, help="Environment variable holding the API key"
    )
    parser.add_argument("--temperature", type=float, default=1.0, help="Sampling temperature")
    parser.add_argument(
        "--raw-description",
        action="store_true",
        help="Advertise descriptions unclipped (default: clipped to the 60-character index limit)",
    )
    parser.add_argument(
        "--distractors",
        type=int,
        default=5,
        help="Number of other installed skills to put in the index alongside the candidate",
    )
    parser.add_argument("--verbose", action="store_true", help="Print progress to stderr")
    parser.add_argument(
        "--report",
        default="none",
        help="Write an HTML report to this path ('none' to disable)",
    )
    parser.add_argument(
        "--results-dir",
        default=None,
        help="Save all outputs (results.json, report.html, log.txt) to a timestamped subdirectory here",
    )
    args = parser.parse_args()

    from eval_common import load_eval_set

    eval_set = load_eval_set(Path(args.eval_set))
    if not (args.skill_path or args.skill_name):
        print("Error: one of --skill-path or --skill-name is required", file=sys.stderr)
        sys.exit(1)
    if args.skill_path and not (Path(args.skill_path) / "SKILL.md").exists():
        print(f"Error: No SKILL.md found at {args.skill_path}", file=sys.stderr)
        sys.exit(1)

    live_report_path = Path(args.report) if args.report != "none" else None
    if live_report_path is not None:
        live_report_path.parent.mkdir(parents=True, exist_ok=True)
        live_report_path.write_text(
            "<html><body><h1>Starting optimization loop...</h1>"
            "<meta http-equiv='refresh' content='5'></body></html>",
            encoding="utf-8",
        )

    if args.results_dir:
        timestamp = time.strftime("%Y-%m-%d_%H%M%S")
        results_dir = Path(args.results_dir) / timestamp
        results_dir.mkdir(parents=True, exist_ok=True)
    else:
        results_dir = None

    log_dir = results_dir / "logs" if results_dir else None

    output = run_loop(
        eval_set=eval_set,
        skill_path=args.skill_path,
        skill_name=args.skill_name,
        description_override=args.description,
        num_workers=args.num_workers,
        timeout=args.timeout,
        max_iterations=args.max_iterations,
        runs_per_query=args.runs_per_query,
        trigger_threshold=args.trigger_threshold,
        holdout=args.holdout,
        model=args.model,
        verbose=args.verbose,
        live_report_path=live_report_path,
        log_dir=log_dir,
        base_url=args.base_url,
        api_key_env=args.api_key_env,
        temperature=args.temperature,
        raw_description=args.raw_description,
        distractors=args.distractors,
    )

    json_output = json.dumps(output, indent=2, ensure_ascii=False)
    print(json_output)
    if results_dir:
        (results_dir / "results.json").write_text(json_output, encoding="utf-8")

    if live_report_path is not None:
        generate_html = _load_generate_html()
        if generate_html is not None:
            live_report_path.write_text(
                generate_html(output, auto_refresh=False), encoding="utf-8"
            )
            print(f"\nReport: {live_report_path}", file=sys.stderr)

    if results_dir and live_report_path is not None:
        generate_html = _load_generate_html()
        if generate_html is not None:
            (results_dir / "report.html").write_text(
                generate_html(output, auto_refresh=False), encoding="utf-8"
            )

    if results_dir:
        print(f"Results saved to: {results_dir}", file=sys.stderr)


if __name__ == "__main__":
    main()
