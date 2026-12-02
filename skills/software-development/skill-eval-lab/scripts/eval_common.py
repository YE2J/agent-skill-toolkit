#!~/.hermes/hermes-agent/venv/bin/python3
"""Shared helpers for the skill-eval-lab scripts (Hermes-adapted).

Upstream shipped a utils.py that only parsed SKILL.md frontmatter, plus a
run_eval.py that shelled out to an external model CLI. Hermes already has
both pieces:

  * ``agent.skill_utils.parse_frontmatter``       -- YAML frontmatter parser
  * ``agent.prompt_builder._render_skills_index`` -- the exact skills index the
                                                    agent sees in production

so this module reuses them instead of re-implementing, and adds the two
things Hermes does not ship: a direct OpenAI-compatible provider call, and
the trigger verdict for Hermes' ``skill_view`` tool.

Nothing here shells out to another program, and no API key is ever printed
or written to a file.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Iterable

# --------------------------------------------------------------------------
# Hermes tool names (must match the registered names in tools/skills_tool.py)
# --------------------------------------------------------------------------
SKILL_VIEW_TOOL_NAME = "skill_view"
SKILLS_LIST_TOOL_NAME = "skills_list"

# --------------------------------------------------------------------------
# Provider defaults. DeepSeek is the OpenAI-compatible endpoint the reference
# probe (step7_probe.py) verified end-to-end: two queries, two verdicts.
# --------------------------------------------------------------------------
DEFAULT_API_KEY_NAME = "DEEPSEEK_API_KEY"
DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-v4-flash"
DEFAULT_TIMEOUT = 60

# Fallback copies of Hermes' own tool schemas, used only when the Hermes
# package cannot be imported (so the scripts still run elsewhere).
_FALLBACK_SKILL_VIEW_SCHEMA = {
    "name": "skill_view",
    "description": (
        "Load a skill's SKILL.md, or one of its linked references, templates or scripts. "
        "The first call returns SKILL.md plus a 'linked_files' dict; call again with "
        "file_path to read one."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": (
                    "The skill name (use skills_list to see available skills). "
                    "For plugin-provided skills, use the qualified form 'plugin:skill'."
                ),
            },
            "file_path": {
                "type": "string",
                "description": (
                    "OPTIONAL: Path to a linked file within the skill "
                    "(e.g., 'references/api.md', 'templates/config.yaml', "
                    "'scripts/validate.py'). Omit to get the main SKILL.md content."
                ),
            },
        },
        "required": ["name"],
    },
}

_FALLBACK_SKILLS_LIST_SCHEMA = {
    "name": "skills_list",
    "description": "List available skills (name + description). Use skill_view(name) to load full content.",
    "parameters": {
        "type": "object",
        "properties": {
            "category": {
                "type": "string",
                "description": "Optional category filter to narrow results",
            }
        },
        "required": [],
    },
}


# --------------------------------------------------------------------------
# Make Hermes' own modules importable.
#
# ``agent`` is installed as an editable package, but the top-level
# ``hermes_yaml`` module lives in the repository root and is therefore NOT on
# sys.path. Without it, agent.prompt_builder fails to import and the skills
# index renderer is unavailable -- so put the repository root on sys.path
# before importing anything from Hermes.
# --------------------------------------------------------------------------
def hermes_repo_root() -> Path | None:
    """Locate the Hermes repository root (the directory holding hermes_yaml.py)."""
    candidates: list[Path] = []
    try:
        import agent  # type: ignore

        candidates.append(Path(agent.__file__).resolve().parent.parent)
    except Exception:  # pragma: no cover - Hermes not installed
        pass
    home = os.environ.get("HERMES_HOME")
    if home:
        candidates.append(Path(home) / "hermes-agent")
    candidates.append(Path.home() / ".hermes" / "hermes-agent")
    for candidate in candidates:
        if (candidate / "hermes_yaml.py").exists():
            return candidate
    return None


def ensure_hermes_on_path() -> Path | None:
    """Put the Hermes repository root on sys.path so ``hermes_yaml`` resolves."""
    root = hermes_repo_root()
    if root is not None and str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root


ensure_hermes_on_path()


# --------------------------------------------------------------------------
# SKILL.md parsing
# --------------------------------------------------------------------------
def parse_skill_md(skill_path: Path) -> tuple[str, str, str]:
    """Parse a SKILL.md file, returning ``(name, description, full_content)``.

    Uses Hermes' own frontmatter parser (agent.skill_utils.parse_frontmatter)
    instead of hand-rolling another one.
    """
    from agent.skill_utils import parse_frontmatter  # noqa: PLC0415

    skill_path = Path(skill_path)
    skill_file = skill_path / "SKILL.md" if skill_path.is_dir() else skill_path
    content = skill_file.read_text(encoding="utf-8-sig")
    frontmatter, _body = parse_frontmatter(content)
    if not frontmatter:
        raise ValueError(f"{skill_file} has no YAML frontmatter")
    name = str(frontmatter.get("name") or "").strip()
    description = str(frontmatter.get("description") or "").strip()
    if not name:
        raise ValueError(f"{skill_file} frontmatter has no 'name' field")
    return name, description, content


def clip_description(description: str) -> str:
    """Clip a description the way Hermes clips the skills index (60 chars).

    Hermes truncates each index row at SKILL_PROMPT_DESC_LIMIT, so the model
    only ever sees the clipped text. Evaluating the clipped text keeps the
    measurement aligned with production.
    """
    from agent.skill_utils import clip_skill_description  # noqa: PLC0415

    return clip_skill_description(description)


def _skill_roots() -> list[Path]:
    """Every skill directory Hermes searches, most specific first."""
    roots: list[Path] = []
    try:
        from agent.skill_utils import get_all_skills_dirs  # noqa: PLC0415

        roots.extend(Path(d) for d in get_all_skills_dirs())
    except Exception:
        pass
    home = os.environ.get("HERMES_HOME")
    if home:
        roots.append(Path(home) / "skills")
    # The default profile's skills dir: the active profile's own dir may not
    # carry every skill that is installed on the machine.
    roots.append(Path.home() / ".hermes" / "skills")
    seen: set[Path] = set()
    unique = []
    for root in roots:
        if root not in seen and root.is_dir():
            seen.add(root)
            unique.append(root)
    return unique


def _scan_skill_files() -> list[Path]:
    """Every SKILL.md Hermes would index, across all skill roots."""
    files: list[Path] = []
    try:
        from agent.skill_utils import iter_skill_index_files  # noqa: PLC0415

        for root in _skill_roots():
            files.extend(Path(f) for f in iter_skill_index_files(root, "SKILL.md"))
        return files
    except Exception:
        pass
    for root in _skill_roots():
        files.extend(sorted(root.rglob("SKILL.md")))
    return files


def _skill_path_map() -> dict[str, Path]:
    """name -> skill directory, built in one pass over the skill roots."""
    mapping: dict[str, Path] = {}
    for skill_file in _scan_skill_files():
        if skill_file.parent in mapping.values():
            continue
        try:
            skill_name, _description, _content = parse_skill_md(skill_file.parent)
        except Exception:
            continue
        if skill_name and skill_name not in mapping:
            mapping[skill_name] = skill_file.parent
    return mapping


def find_skill_by_name(name: str) -> dict[str, Any] | None:
    """Look up an installed skill by name -> {"name", "description", "category", "path"}.

    Prefers Hermes' own discovery (tools.skills_tool.find_all_skills) and
    falls back to scanning the skill directories for a matching SKILL.md.
    """
    try:
        from tools.skills_tool import find_all_skills  # noqa: PLC0415

        for entry in find_all_skills():
            if entry.get("name") == name:
                located = _skill_path_map().get(name)
                return {
                    "name": entry.get("name", name),
                    "description": entry.get("description", ""),
                    "category": entry.get("category", ""),
                    "path": str(located) if located else "",
                }
    except Exception:
        pass

    for skill_file in _scan_skill_files():
        try:
            skill_name, description, _content = parse_skill_md(skill_file.parent)
        except Exception:
            continue
        if skill_name == name:
            return {
                "name": skill_name,
                "description": description,
                "category": skill_file.parent.parent.name,
                "path": str(skill_file.parent),
            }
    return None


def list_installed_skills(limit: int | None = None) -> list[dict[str, Any]]:
    """List installed skills (name + description), sorted by name.

    The active profile's catalog comes first; skills that only exist in
    another profile's directory are appended so they can still be picked as
    a candidate or as a distractor.
    """
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    paths = _skill_path_map()
    try:
        from tools.skills_tool import find_all_skills  # noqa: PLC0415

        for entry in find_all_skills():
            name = entry.get("name", "")
            if not name or name in seen:
                continue
            seen.add(name)
            located = paths.get(name)
            entries.append(
                {
                    "name": name,
                    "description": entry.get("description", ""),
                    "category": entry.get("category", ""),
                    "path": str(located) if located else "",
                }
            )
    except Exception:
        pass

    for skill_name, skill_dir in paths.items():
        if skill_name in seen:
            continue
        try:
            _name, description, _content = parse_skill_md(skill_dir)
        except Exception:
            continue
        seen.add(skill_name)
        entries.append(
            {
                "name": skill_name,
                "description": description,
                "category": skill_dir.parent.name,
                "path": str(skill_dir),
            }
        )

    entries.sort(key=lambda e: e["name"])
    return entries[:limit] if limit else entries


# --------------------------------------------------------------------------
# Skills index rendering (production-parity)
# --------------------------------------------------------------------------
def render_skills_index(
    catalog: Iterable[tuple[str, str]],
    category: str = "general",
    available_tools: Iterable[str] | None = None,
) -> str:
    """Render the skills index exactly the way the Hermes agent prompt does.

    *catalog* is an iterable of ``(skill_name, description)`` pairs. The
    rendered text comes from Hermes' own ``_render_skills_index`` -- the
    header and the available_skills block are never assembled by hand, so
    there is no risk of a duplicated header.
    """
    from agent.prompt_builder import _render_skills_index  # noqa: PLC0415

    entries = [(str(name), str(description or "")) for name, description in catalog]
    skills_by_category = {category: entries} if entries else {}
    tools = set(available_tools) if available_tools is not None else {
        SKILLS_LIST_TOOL_NAME,
        SKILL_VIEW_TOOL_NAME,
        "terminal",
    }
    return _render_skills_index(skills_by_category, frozenset(), tools, ())


def hermes_skill_tools() -> list[dict[str, Any]]:
    """The skills_list + skill_view tool schemas, in OpenAI function format.

    Read from Hermes' own registry when available so the names and parameter
    keys always match the agent's registered tools.
    """
    schemas = []
    try:
        from tools.skills_tool import SKILLS_LIST_SCHEMA, SKILL_VIEW_SCHEMA  # noqa: PLC0415

        schemas = [SKILLS_LIST_SCHEMA, SKILL_VIEW_SCHEMA]
    except Exception:
        schemas = [_FALLBACK_SKILLS_LIST_SCHEMA, _FALLBACK_SKILL_VIEW_SCHEMA]

    tools = []
    for schema in schemas:
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": schema["name"],
                    "description": schema.get("description", ""),
                    "parameters": schema.get("parameters", {"type": "object", "properties": {}}),
                },
            }
        )
    return tools


# --------------------------------------------------------------------------
# Trigger verdict
# --------------------------------------------------------------------------
def iter_tool_calls(message: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalise an OpenAI-compatible assistant message into tool calls.

    Returns a list of ``{"name": str, "arguments": dict}``.
    """
    calls: list[dict[str, Any]] = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        raw_arguments = function.get("arguments") or "{}"
        if isinstance(raw_arguments, dict):
            arguments = raw_arguments
        else:
            try:
                arguments = json.loads(raw_arguments)
            except (TypeError, ValueError):
                arguments = {}
        if not isinstance(arguments, dict):
            arguments = {}
        calls.append({"name": function.get("name", ""), "arguments": arguments})
    return calls


def candidate_view_calls(calls: Iterable[dict[str, Any]], candidate_name: str) -> list[dict[str, Any]]:
    """Tool calls that loaded the candidate skill (skill_view with name == candidate).

    A skill_view call for a *different* skill, or a skills_list call, does not
    match -- loading some other skill is not a trigger.
    """
    matches = []
    for call in calls or []:
        if call.get("name") != SKILL_VIEW_TOOL_NAME:
            continue
        arguments = call.get("arguments") or {}
        if arguments.get("name") == candidate_name:
            matches.append(call)
    return matches


def detect_trigger(calls: Iterable[dict[str, Any]], candidate_name: str) -> bool:
    """True when the model loaded the candidate skill.

    The verdict is exactly: the skill_view tool was called with the
    candidate's name. Any other skill_view call, or a skills_list call, is
    not a trigger.
    """
    return bool(candidate_view_calls(calls, candidate_name))


# --------------------------------------------------------------------------
# Provider access (direct OpenAI-compatible HTTP call)
# --------------------------------------------------------------------------
def env_file_candidates() -> list[Path]:
    """Hermes .env files, most specific first."""
    paths: list[Path] = []
    home = os.environ.get("HERMES_HOME")
    if home:
        paths.append(Path(home) / ".env")
    paths.append(Path.home() / ".hermes" / ".env")
    paths.append(Path.cwd() / ".env")
    return paths


def load_env(paths: Iterable[Path] | None = None) -> dict[str, str]:
    """Read a .env file into a dict. Values are never printed."""
    env: dict[str, str] = {}
    for path in paths if paths is not None else env_file_candidates():
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    return env


def resolve_api_key(name: str = DEFAULT_API_KEY_NAME) -> str | None:
    """Find an API key by environment-variable name (process env, then .env)."""
    value = os.environ.get(name)
    if value:
        return value
    return load_env().get(name)


def chat_completion(
    messages: list[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None = None,
    model: str = DEFAULT_MODEL,
    base_url: str = DEFAULT_BASE_URL,
    api_key: str | None = None,
    api_key_name: str = DEFAULT_API_KEY_NAME,
    timeout: int = DEFAULT_TIMEOUT,
    temperature: float = 0.0,
    max_tokens: int = 800,
    retries: int = 1,
) -> dict[str, Any]:
    """Call an OpenAI-compatible /chat/completions endpoint.

    Returns ``{"ok": bool, "error": str|None, "message": {...}, "usage": {...},
    "elapsed_s": float}``. The API key is never included in the result.

    Some providers bill reasoning tokens against ``max_tokens``; a reasoning
    model can then spend the whole budget on reasoning and return an empty
    message. When that happens the call is retried with a larger budget
    instead of silently yielding an empty answer.
    """
    if api_key is None:
        api_key = resolve_api_key(api_key_name)
    if not api_key:
        return {"ok": False, "error": f"missing API key {api_key_name}", "message": {}, "usage": {}}

    url = base_url.rstrip("/") + "/chat/completions"

    last_error = "unknown error"
    budget = max_tokens
    attempts_left = retries + 1
    while attempts_left > 0:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": budget,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        )

        started = time.time()
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
            message = (data.get("choices") or [{}])[0].get("message") or {}
            has_content = bool((message.get("content") or "").strip())
            has_tool_calls = bool(message.get("tool_calls"))
            if not has_content and not has_tool_calls:
                # The budget went to reasoning tokens and nothing came back.
                last_error = "empty completion (token budget consumed by reasoning)"
                budget *= 3
                attempts_left -= 1
                if attempts_left > 0:
                    continue
                return {
                    "ok": False,
                    "error": last_error,
                    "message": message,
                    "usage": data.get("usage") or {},
                    "elapsed_s": round(time.time() - started, 2),
                }
            return {
                "ok": True,
                "error": None,
                "message": message,
                "usage": data.get("usage") or {},
                "elapsed_s": round(time.time() - started, 2),
            }
        except urllib.error.HTTPError as exc:  # pragma: no cover - network path
            body = ""
            try:
                body = exc.read().decode("utf-8", "replace")[:300]
            except Exception:
                body = ""
            last_error = f"HTTP {exc.code}: {body}"
            if exc.code < 500 and exc.code not in (408, 429):
                break
        except Exception as exc:  # pragma: no cover - network path
            last_error = str(exc)[:300]
        attempts_left -= 1
        if attempts_left > 0:
            time.sleep(1.5 * (retries - attempts_left + 1))

    return {"ok": False, "error": last_error, "message": {}, "usage": {}, "elapsed_s": 0.0}


# --------------------------------------------------------------------------
# Eval-set loading
# --------------------------------------------------------------------------
def load_eval_set(path: Path) -> list[dict[str, Any]]:
    """Load an eval set and normalise it to a list of dicts.

    Accepts a bare list, or a dict with a ``cases`` / ``evals`` / ``queries``
    key. Each item needs a query text (``prompt`` or ``query``) and a
    ``should_trigger`` boolean.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        for key in ("cases", "evals", "queries", "items", "tests"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            raise ValueError("eval set object has no 'cases'/'evals'/'queries' list")
    if not isinstance(data, list):
        raise ValueError("eval set must be a list of cases or an object containing one")

    items: list[dict[str, Any]] = []
    for index, raw in enumerate(data):
        if not isinstance(raw, dict):
            raise ValueError(f"eval case #{index} is not an object")
        query = raw.get("prompt") or raw.get("query") or raw.get("text")
        if not query:
            raise ValueError(f"eval case #{index} has no prompt/query text")
        if "should_trigger" not in raw:
            raise ValueError(f"eval case #{index} has no 'should_trigger' flag")
        item = dict(raw)
        item["query"] = str(query)
        item["should_trigger"] = bool(raw["should_trigger"])
        item.setdefault("id", index + 1)
        items.append(item)
    return items


# --------------------------------------------------------------------------
# Tiny CLI so this module is directly runnable (and --help works)
# --------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(
        prog="eval_common.py",
        description="Shared helpers for skill-eval-lab (frontmatter, skills index, provider call, trigger verdict).",
    )
    parser.add_argument(
        "--render-skill-index",
        metavar="SKILL_NAME",
        default=None,
        help="render the production skills index containing only this skill",
    )
    parser.add_argument(
        "--print-tools",
        action="store_true",
        help="print the skills_list + skill_view tool schemas as JSON",
    )
    parser.add_argument(
        "--trigger-verdict",
        nargs=2,
        metavar=("TOOL_NAME", "ARG_NAME"),
        default=None,
        help="print the trigger rule this module implements",
    )
    args = parser.parse_args()

    if args.print_tools:
        print(json.dumps(hermes_skill_tools(), indent=2, ensure_ascii=False))
        return

    if args.trigger_verdict:
        tool_name, arg_name = args.trigger_verdict
        print(
            f"trigger := tool_call.name == {tool_name!r} "
            f"and tool_call.arguments.get({arg_name!r}) == candidate_skill_name"
        )
        return

    if args.render_skill_index:
        skill = find_skill_by_name(args.render_skill_index)
        if skill is None:
            print(f"skill not found: {args.render_skill_index}", file=sys.stderr)
            raise SystemExit(1)
        catalog = [(skill["name"], clip_description(skill["description"]))]
        print(render_skills_index(catalog))
        return

    parser.print_help()


if __name__ == "__main__":
    main()
