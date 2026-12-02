#!/usr/bin/env python3
"""Execute a pending skill-write queue in bulk, with per-batch verification.

Applies proposals through the official channel, consumes each record, and
verifies the result on disk. Every batch is verified before the next one starts
(batch-internal atomicity does not extend across batches).

    cd <hermes-agent checkout> && venv/bin/python <skill>/scripts/pending_batch_apply.py --dry-run
    cd <hermes-agent checkout> && venv/bin/python <skill>/scripts/pending_batch_apply.py --apply

Needs the Hermes checkout importable (for `tools.fuzzy_match`) and its own venv
interpreter -- a system python3 may be too old or missing `ruamel.yaml`.

SAFETY
  * The pending directory MUST be backed up before the first apply: both the
    apply and the discard path unlink the record, nothing is archived.
  * --apply writes to ~/.hermes/skills. --dry-run (default) writes nothing.
  * Ops whose anchor cannot be found on disk are dropped from their batch
    rather than failing the batch; they are reported so the caller can decide
    whether to re-stage them.

See references/pending-batch-executor.md for the reasoning behind each step.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import sys

CHECKOUT = os.environ.get("HERMES_AGENT_CHECKOUT") or os.path.expanduser(
    "~/.hermes/hermes-agent")
if CHECKOUT not in sys.path:
    sys.path.insert(0, CHECKOUT)

from tools.fuzzy_match import fuzzy_find_and_replace  # noqa: E402
from tools import write_approval as wa  # noqa: E402

HERMES_HOME = os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes")
SKILLS_ROOT = os.path.join(HERMES_HOME, "skills")
PENDING = os.path.join(HERMES_HOME, "pending", "skills")

INHERIT_RE = re.compile(r"on ([A-Za-z0-9_\-]+)$")
MAX_BATCH_OPS = 20


# ------------------------------------------------------------------ disk model
def skill_dirs(root):
    """name -> list of directories holding that skill's SKILL.md."""
    out = collections.defaultdict(list)
    for dirpath, _dirnames, filenames in os.walk(root):
        if "SKILL.md" in filenames:
            out[os.path.basename(dirpath)].append(dirpath)
    return out


def read(path):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def snapshot(root):
    """(skill, relpath) -> FILE TEXT for every file under the skills tree.

    The text matters: the matcher matches against content, so a rehearsal that
    stores hashes reports 0 hits for every patch. Read the same bytes the apply
    path will read.
    """
    disk = {}
    for name, dirs in skill_dirs(root).items():
        for base in dirs:
            for dirpath, _dirnames, filenames in os.walk(base):
                for filename in filenames:
                    full = os.path.join(dirpath, filename)
                    disk[(name, os.path.relpath(full, base))] = read(full)
    return disk


def sha(path):
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None


# ------------------------------------------------------------------ queue load
def load_queue():
    """-> list of batches: {pid, created, summary, ops:[...]}"""
    batches = []
    if not os.path.isdir(PENDING):
        return batches
    for filename in sorted(os.listdir(PENDING)):
        if not filename.endswith(".json"):
            continue
        record = json.loads(read(os.path.join(PENDING, filename)) or "{}")
        payload = record.get("payload") or {}
        raw_ops = (payload.get("operations")
                   if payload.get("action") == "batch" else [payload])
        match = INHERIT_RE.search(record.get("summary") or "")
        inherited = match.group(1) if match else None
        ops = []
        for op in raw_ops or []:
            ops.append({
                "action": op.get("action"),
                # A pending op may omit `name`; the record summary carries it.
                "name": op.get("name") or inherited,
                "file": op.get("file_path") or "SKILL.md",
                "old": op.get("old_string") or "",
                "new": op.get("new_string") or "",
                "content": op.get("content") or "",
                "file_content": op.get("file_content") or "",
                "raw": op,
            })
        batches.append({
            "pid": record.get("id") or filename[:-5],
            "created": record.get("created_at") or 0,
            "summary": record.get("summary") or "",
            "ops": ops,
        })
    return batches


# ------------------------------------------------------------------ preflight
def preflight(op, disk):
    """Can this op land as-is? -> (ok, reason).

    Rehearsal parity: this resolves the op's OWN file_path and matches against
    file TEXT, exactly as the apply path will. A mismatch here produces false
    anchor misses and silently drops executable work.
    """
    action, name, rel = op["action"], op["name"], op["file"]
    if not name:
        return False, "no skill name"
    if action == "create":
        if (name, "SKILL.md") in disk:
            return False, "skill already exists"
        return True, "create"
    if action == "write_file":
        current = disk.get((name, rel))
        if current is None:
            return True, "new file"
        if current == op["file_content"]:
            return False, "identical to disk"
        return True, "overwrite"
    if action != "patch":
        return False, f"unsupported action {action}"
    current = disk.get((name, rel))
    if current is None:
        return False, f"no {rel} under {name}"
    if op["old"] == op["new"]:
        return False, "dead op (old == new)"
    if not op["old"]:
        return False, "no old_string"
    hits = current.count(op["old"])
    if hits == 0:
        return False, "anchor not found"
    if hits > 1:
        return False, f"ambiguous anchor ({hits} hits)"
    return True, "patch"


def apply_to_disk(op, disk):
    """Apply one op to the in-memory disk. -> (ok, message)"""
    action, name, rel = op["action"], op["name"], op["file"]
    if action == "create":
        disk[(name, "SKILL.md")] = op["content"]
        return True, "created"
    if action == "write_file":
        disk[(name, rel)] = op["file_content"]
        return True, "written"
    if action == "patch":
        current = disk.get((name, rel))
        if current is None:
            return False, "target missing"
        folded, count, _strategy, error = fuzzy_find_and_replace(
            current, op["old"], op["new"], False)
        if error or count == 0:
            return False, f"anchor miss ({count}) {error or ''}".strip()
        disk[(name, rel)] = folded
        return True, f"patched x{count}"
    return False, f"unsupported action {action}"


def expected_shas(ops, disk_before):
    """Map (skill, rel) -> sha the file must have after the ops land."""
    disk = dict(disk_before)
    out = {}
    for op in ops:
        action, name, rel = op["action"], op["name"], op["file"]
        if action == "create":
            out[(name, "SKILL.md")] = hashlib.sha256(
                op["content"].encode()).hexdigest()
            disk[(name, "SKILL.md")] = op["content"]
        elif action == "write_file":
            out[(name, rel)] = hashlib.sha256(
                op["file_content"].encode()).hexdigest()
            disk[(name, rel)] = op["file_content"]
        elif action == "patch":
            current = disk.get((name, rel), "")
            folded, count, _s, error = fuzzy_find_and_replace(
                current, op["old"], op["new"], False)
            if error or count == 0:
                continue
            out[(name, rel)] = hashlib.sha256(folded.encode()).hexdigest()
            disk[(name, rel)] = folded
    return out


def verify_on_disk(expect, dirs):
    """-> (ok, [problems]) checked against the REAL files."""
    problems = []
    for (name, rel), want in expect.items():
        bases = dirs.get(name) or []
        if not bases:
            problems.append(f"{name}: skill dir not found")
            continue
        path = os.path.join(bases[0], rel)
        got = sha(path)
        if got is None:
            problems.append(f"{name}/{rel}: missing on disk")
        elif got != want:
            problems.append(f"{name}/{rel}: sha mismatch")
    return (not problems), problems


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true",
                    help="actually write (default is a dry run)")
    ap.add_argument("--limit", type=int, default=0,
                    help="stop after N batches (0 = all)")
    args = ap.parse_args()

    batches = load_queue()
    if not batches:
        print("pending queue is empty")
        return 0

    dirs = skill_dirs(SKILLS_ROOT)
    disk = snapshot(SKILLS_ROOT)

    # Preflight every batch against the CURRENT disk; drop ops that cannot land
    # instead of letting them roll the whole batch back.
    plans = []
    for batch in batches:
        keep, dropped = [], []
        for op in batch["ops"]:
            ok, reason = preflight(op, disk)
            if ok:
                keep.append(op)
            else:
                dropped.append((op, reason))
        plans.append({"batch": batch, "keep": keep, "dropped": dropped})

    runnable = [p for p in plans if p["keep"]]
    print(f"pending batches: {len(batches)}   runnable: {len(runnable)}   "
          f"fully blocked: {len(plans) - len(runnable)}")
    for plan in plans:
        if not plan["keep"]:
            reasons = "; ".join(r for _o, r in plan["dropped"])[:100]
            print(f"  BLOCKED {plan['batch']['pid']}  {reasons}")
        elif plan["dropped"]:
            print(f"  PARTIAL {plan['batch']['pid']}  keep={len(plan['keep'])} "
                  f"drop={len(plan['dropped'])}  "
                  + "; ".join(r for _o, r in plan["dropped"])[:80])
        if len(plan["keep"]) > MAX_BATCH_OPS:
            print(f"  OVER-LIMIT {plan['batch']['pid']}  {len(plan['keep'])} ops "
                  f"(validator cap {MAX_BATCH_OPS})")

    if not args.apply:
        print("\ndry run -- nothing written. Re-run with --apply to execute.")
        return 0

    from tools.skill_manager_tool import apply_skill_pending

    applied = failed = 0
    for plan in runnable:
        if args.limit and applied >= args.limit:
            break
        batch, keep = plan["batch"], plan["keep"]
        want = expected_shas(keep, disk)
        payload = {"action": "batch",
                   "operations": [op["raw"] for op in keep]}
        try:
            res = json.loads(apply_skill_pending(payload))
        except Exception as exc:                       # noqa: BLE001
            print(f"  EXC {batch['pid']}  {exc}")
            failed += 1
            continue
        if not res.get("success"):
            print(f"  FAIL {batch['pid']}  {str(res.get('error'))[:120]}")
            failed += 1
            continue
        # Applying does NOT consume the record -- the approve handler discards
        # it as a separate step. Without this the record survives, the queue
        # count never drops, and a re-run applies the same batch again.
        if not wa.discard_pending(wa.SKILLS, batch["pid"]):
            print(f"  DISCARD-FAIL {batch['pid']}  content landed but the "
                  f"record is still queued -- remove it by hand before re-running")
            failed += 1
            continue
        dirs = skill_dirs(SKILLS_ROOT)
        ok, problems = verify_on_disk(want, dirs)
        if not ok:
            print(f"  VERIFY-FAIL {batch['pid']}  " + "; ".join(problems)[:150])
            failed += 1
            continue
        applied += 1
        print(f"  OK {batch['pid']}  {len(keep)} ops  {batch['summary'][:56]}")
        # Refresh the rehearsal disk so the next batch is judged against reality.
        disk = snapshot(SKILLS_ROOT)

    print(f"\napplied {applied} batches, {failed} failed")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
