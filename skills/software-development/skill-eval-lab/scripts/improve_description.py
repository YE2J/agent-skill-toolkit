#!~/.hermes/hermes-agent/venv/bin/python3
"""Rewrite a skill description based on trigger-evaluation results.

Adapted from the upstream skill-creator description optimiser. The
structural changes:

  * the model is reached through a direct OpenAI-compatible provider call
    (the upstream version shelled out to an external command line program,
    which does not exist on this machine);
  * the description budget is Hermes' 60-character index limit, not the
    upstream 1-kibibyte budget -- Hermes clips each row of the skills index
    at 60 characters, so anything past that is never read by the model.

Everything else (prompt shape, failure list, history-aware rewriting,
over-budget safety net, transcript logging) follows upstream.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_common import (  # noqa: E402
    DEFAULT_API_KEY_NAME,
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    chat_completion,
    parse_skill_md,
)

# Hermes clips every row of the skills index at 60 characters
# (agent/skill_utils.py: SKILL_PROMPT_DESC_LIMIT). A longer description is
# truncated in the index, so the tail never reaches the model.
DESCRIPTION_LIMIT = 60


# --------------------------------------------------------------------------
# Model call
# --------------------------------------------------------------------------
def _call_model(
    prompt: str,
    model: str = DEFAULT_MODEL,
    timeout: int = 300,
    base_url: str = DEFAULT_BASE_URL,
    api_key_env: str = DEFAULT_API_KEY_NAME,
    temperature: float = 0.7,
) -> str:
    """Send one prompt to the model and return its text response."""
    response = chat_completion(
        [{"role": "user", "content": prompt}],
        model=model,
        base_url=base_url,
        api_key_name=api_key_env,
        timeout=timeout,
        temperature=temperature,
        max_tokens=4000,
        retries=2,
    )
    if not response["ok"]:
        raise RuntimeError(f"provider call failed: {response['error']}")
    return response["message"].get("content") or ""


# --------------------------------------------------------------------------
# Description rewriting
# --------------------------------------------------------------------------
def improve_description(
    skill_name: str,
    skill_content: str,
    current_description: str,
    eval_results: dict[str, Any],
    history: list[dict[str, Any]],
    model: str = DEFAULT_MODEL,
    test_results: dict[str, Any] | None = None,
    log_dir: Path | None = None,
    iteration: int | None = None,
    base_url: str = DEFAULT_BASE_URL,
    api_key_env: str = DEFAULT_API_KEY_NAME,
    timeout: int = 300,
) -> str:
    """Ask the model for a better description based on the eval results."""
    failed_triggers = [
        r for r in eval_results["results"] if r["should_trigger"] and not r["pass"]
    ]
    false_triggers = [
        r for r in eval_results["results"] if not r["should_trigger"] and not r["pass"]
    ]

    train_score = f"{eval_results['summary']['passed']}/{eval_results['summary']['total']}"
    if test_results:
        test_score = f"{test_results['summary']['passed']}/{test_results['summary']['total']}"
        scores_summary = f"Train: {train_score}, Test: {test_score}"
    else:
        scores_summary = f"Train: {train_score}"

    prompt = f"""You are optimizing a skill description for a Hermes skill called "{skill_name}". A "skill" is like a prompt with progressive disclosure -- there's a title and description that the agent sees when deciding whether to use the skill, and if it does use the skill, it reads the .md file which has lots more details and potentially links to other resources in the skill folder like helper files and scripts and additional documentation or examples.

The description appears in the agent's "available_skills" index. When a user sends a query, the agent decides whether to load the skill based solely on the title and on this description. Your goal is to write a description that triggers for relevant queries, and doesn't trigger for irrelevant ones.

Here's the current description:
<current_description>
"{current_description}"
</current_description>

Current scores ({scores_summary}):
<scores_summary>
"""
    if failed_triggers:
        prompt += "FAILED TO TRIGGER (should have triggered but didn't):\n"
        for r in failed_triggers:
            prompt += f'  - "{r["query"]}" (triggered {r["triggers"]}/{r["runs"]} times)\n'
        prompt += "\n"

    if false_triggers:
        prompt += "FALSE TRIGGERS (triggered but shouldn't have):\n"
        for r in false_triggers:
            prompt += f'  - "{r["query"]}" (triggered {r["triggers"]}/{r["runs"]} times)\n'
        prompt += "\n"

    if history:
        prompt += "PREVIOUS ATTEMPTS (do NOT repeat these -- try something structurally different):\n\n"
        for h in history:
            train_s = f"{h.get('train_passed', h.get('passed', 0))}/{h.get('train_total', h.get('total', 0))}"
            test_s = (
                f"{h.get('test_passed', '?')}/{h.get('test_total', '?')}"
                if h.get("test_passed") is not None
                else None
            )
            score_str = f"train={train_s}" + (f", test={test_s}" if test_s else "")
            prompt += f"<attempt {score_str}>\n"
            prompt += f'Description: "{h["description"]}"\n'
            if "results" in h:
                prompt += "Train results:\n"
                for r in h["results"]:
                    status = "PASS" if r["pass"] else "FAIL"
                    prompt += f'  [{status}] "{r["query"][:80]}" (triggered {r["triggers"]}/{r["runs"]})\n'
            if h.get("note"):
                prompt += f'Note: {h["note"]}\n'
            prompt += "</attempt>\n\n"

    prompt += f"""</scores_summary>

Skill content (for context on what the skill does):
<skill_content>
{skill_content}
</skill_content>

Based on the failures, write a new and improved description that is more likely to trigger correctly. When I say "based on the failures", it's a bit of a tricky line to walk because we don't want to overfit to the specific cases you're seeing. So what I DON'T want you to do is produce an ever-expanding list of specific queries that this skill should or shouldn't trigger for. Instead, try to generalize from the failures to broader categories of user intent and situations where this skill would be useful or not useful. The reason for this is twofold:

1. Avoid overfitting
2. The list is injected into ALL queries and there might be a lot of skills, so we don't want to blow too much space on any given description.

Concretely, your description must fit in a hard limit of {DESCRIPTION_LIMIT} characters -- the index truncates every description at that length, so a longer one loses its tail before the agent ever reads it. Write to that budget: aim for roughly {DESCRIPTION_LIMIT} characters at most, which is about 8 to 10 English words or 20 to 25 Chinese characters. Spend the budget on the highest-signal trigger words (the user's intent and the domain nouns they would say) and cut everything else. If you cannot fit the intent in the budget, prefer the broadest, most distinctive trigger words over detail.

Here are some tips that we've found to work well in writing these descriptions:
- The skill should be phrased in the imperative -- "Use when ..." rather than "this skill does"
- The skill description should focus on the user's intent, what they are trying to achieve, vs. the implementation details of how the skill works.
- The description competes with other skills for the agent's attention -- make it distinctive and immediately recognizable.
- If you're getting lots of failures after repeated attempts, change things up. Try different sentence structures or wordings.

I'd encourage you to be creative and mix up the style in different iterations since you'll have multiple opportunities to try different approaches and we'll just grab the highest-scoring one at the end.

Please respond with only the new description text in <new_description> tags, nothing else."""

    text = _call_model(
        prompt, model=model, timeout=timeout, base_url=base_url, api_key_env=api_key_env
    )

    match = re.search(r"<new_description>(.*?)</new_description>", text, re.DOTALL)
    description = match.group(1).strip().strip('"') if match else text.strip().strip('"')

    transcript: dict[str, Any] = {
        "iteration": iteration,
        "prompt": prompt,
        "response": text,
        "parsed_description": description,
        "char_count": len(description),
        "over_limit": len(description) > DESCRIPTION_LIMIT,
        "description_limit": DESCRIPTION_LIMIT,
    }

    # Safety net: the prompt already states the character limit, but if the
    # model blew past it anyway, make one fresh single-turn call that quotes
    # the too-long version and asks for a shorter rewrite.
    if len(description) > DESCRIPTION_LIMIT:
        shorten_prompt = (
            f"{prompt}\n\n"
            f"---\n\n"
            f"A previous attempt produced this description, which at "
            f"{len(description)} characters is over the {DESCRIPTION_LIMIT}-character hard limit:\n\n"
            f'"{description}"\n\n'
            f"Rewrite it to be at most {DESCRIPTION_LIMIT} characters while keeping the most "
            f"important trigger words and intent coverage. Respond with only "
            f"the new description in <new_description> tags."
        )
        shorten_text = _call_model(
            shorten_prompt, model=model, timeout=timeout, base_url=base_url, api_key_env=api_key_env
        )
        match = re.search(r"<new_description>(.*?)</new_description>", shorten_text, re.DOTALL)
        shortened = match.group(1).strip().strip('"') if match else shorten_text.strip().strip('"')

        transcript["rewrite_prompt"] = shorten_prompt
        transcript["rewrite_response"] = shorten_text
        transcript["rewrite_description"] = shortened
        transcript["rewrite_char_count"] = len(shortened)
        description = shortened

    transcript["final_description"] = description

    if log_dir:
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / f"improve_iter_{iteration or 'unknown'}.json"
        log_file.write_text(json.dumps(transcript, indent=2, ensure_ascii=False), encoding="utf-8")

    return description


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Improve a skill description based on eval results"
    )
    parser.add_argument(
        "--eval-results", required=True, help="Path to eval results JSON (from run_trigger_eval.py)"
    )
    parser.add_argument("--skill-path", required=True, help="Path to skill directory")
    parser.add_argument("--history", default=None, help="Path to history JSON (previous attempts)")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Model for improvement")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="OpenAI-compatible base URL")
    parser.add_argument(
        "--api-key-env", default=DEFAULT_API_KEY_NAME, help="Environment variable holding the API key"
    )
    parser.add_argument("--timeout", type=int, default=300, help="Timeout per model call in seconds")
    parser.add_argument("--verbose", action="store_true", help="Print thinking to stderr")
    args = parser.parse_args()

    skill_path = Path(args.skill_path)
    if not (skill_path / "SKILL.md").exists():
        print(f"Error: No SKILL.md found at {skill_path}", file=sys.stderr)
        sys.exit(1)

    eval_results = json.loads(Path(args.eval_results).read_text(encoding="utf-8"))
    history = []
    if args.history:
        history = json.loads(Path(args.history).read_text(encoding="utf-8"))

    name, _description, content = parse_skill_md(skill_path)
    current_description = eval_results["description"]

    if args.verbose:
        print(f"Current: {current_description}", file=sys.stderr)
        print(
            f"Score: {eval_results['summary']['passed']}/{eval_results['summary']['total']}",
            file=sys.stderr,
        )

    new_description = improve_description(
        skill_name=name,
        skill_content=content,
        current_description=current_description,
        eval_results=eval_results,
        history=history,
        model=args.model,
        base_url=args.base_url,
        api_key_env=args.api_key_env,
        timeout=args.timeout,
    )

    if args.verbose:
        print(f"Improved: {new_description}", file=sys.stderr)

    output = {
        "description": new_description,
        "history": history
        + [
            {
                "description": current_description,
                "passed": eval_results["summary"]["passed"],
                "failed": eval_results["summary"]["failed"],
                "total": eval_results["summary"]["total"],
                "results": eval_results["results"],
            }
        ],
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
