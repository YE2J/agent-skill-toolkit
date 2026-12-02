#!/usr/bin/env python3
"""Rehearse a pending skill-write queue in memory, in the order it would be approved.

READ-ONLY: nothing is written. Replays every staged op against an in-memory copy of the
skill tree with the same matcher the approve path uses, so order-dependent failures
surface BEFORE anything is approved.

    cd <hermes-agent checkout> && venv/bin/python <skill>/scripts/rehearse_pending.py
    cd <hermes-agent checkout> && venv/bin/python <skill>/scripts/rehearse_pending.py --json

Needs the Hermes checkout importable (for `tools.fuzzy_match`) and its own venv
interpreter -- a system python3 may be too old or missing the dependency.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys

CHECKOUT = os.environ.get("HERMES_AGENT_CHECKOUT") or os.path.expanduser(
    "~/.hermes/hermes-agent")
if CHECKOUT not in sys.path:
    sys.path.insert(0, CHECKOUT)

from tools.fuzzy_match import fuzzy_find_and_replace  # noqa: E402

HERMES_HOME = os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes")
SKILLS_ROOT = os.path.join(HERMES_HOME, "skills")
PENDING = os.path.join(HERMES_HOME, "pending", "skills")

MAX_BATCH_OPS = 20
INHERIT_RE = re.compile(r"on ([A-Za-z0-9_\-]+)$")


# ---------------------------------------------------------------- disk snapshot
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
    """(skill, relpath) -> file content, for every file under the skills tree."""
    disk = {}
    for name, dirs in skill_dirs(root).items():
        for base in dirs:
            for dirpath, _dirnames, filenames in os.walk(base):
                for filename in filenames:
                    full = os.path.join(dirpath, filename)
                    disk[(name, os.path.relpath(full, base))] = read(full)
    return disk


# ---------------------------------------------------------------- queue loading
def load_queue():
    """-> list of batches: {pid, created, summary, ops:[{action,name,file,old,new,...}]}"""
    batches = []
    if not os.path.isdir(PENDING):
        return batches
    for filename in sorted(os.listdir(PENDING)):
        if not filename.endswith(".json"):
            continue
        path = os.path.join(PENDING, filename)
        try:
            record = json.loads(read(path))
        except (OSError, ValueError):
            continue
        payload = record.get("payload") or {}
        raw_ops = payload.get("operations") if payload.get("action") == "batch" else [payload]
        inherited = None
        match = INHERIT_RE.search(record.get("summary") or "")
        if match:
            inherited = match.group(1)
        ops = []
        for op in raw_ops or []:
            ops.append({
                "action": op.get("action"),
                "name": op.get("name") or inherited,
                "file": op.get("file_path") or "SKILL.md",
                "old": op.get("old_string") or "",
                "new": op.get("new_string") or "",
                "content": op.get("content") or "",
                "file_content": op.get("file_content") or "",
            })
        batches.append({
            "pid": record.get("id") or filename[:-5],
            "created": record.get("created_at") or 0,
            "summary": record.get("summary") or "",
            "ops": ops,
        })
    return batches


# ---------------------------------------------------------------- verdict + apply
def verdict(op, disk):
    """(verdict, detail) for one op against the current disk state."""
    action, name, rel = op["action"], op["name"], op["file"]
    if not name:
        return "SKILL_NOT_FOUND", "no skill name"
    if action == "create":
        if (name, "SKILL.md") in disk:
            return "ALREADY_ON_DISK", "skill exists"
        return "CREATE_OK", ""
    if action == "write_file":
        current = disk.get((name, rel))
        if current is None:
            return "WRITE_OK", "new file"
        return ("ALREADY_ON_DISK", "identical") if current == op["file_content"] else (
            "WRITE_OVERWRITE", "target exists")
    if action != "patch":
        return "UNKNOWN_ACTION", action
    current = disk.get((name, rel))
    if current is None:
        return "SKILL_NOT_FOUND", f"no {rel} under {name}"
    if op["old"] == op["new"]:
        return "DEAD_OP", "old_string == new_string"
    if not op["old"]:
        return "ANCHOR_MISS", "no old_string"
    hits = current.count(op["old"])
    if hits == 1:
        return "PATCH_OK", ""
    if hits > 1:
        return "AMBIGUOUS", f"{hits} hits"
    tail = op["new"].strip()[-60:]
    if len(tail) > 20 and tail in current:
        return "ALREADY_ON_DISK", "content already present"
    return "ANCHOR_MISS", "anchor not found"


def apply_op(op, disk):
    """Apply one op to the in-memory disk. -> (ok, detail)"""
    action, name, rel = op["action"], op["name"], op["file"]
    if action == "create":
        if (name, "SKILL.md") in disk:
            return False, "skill already exists"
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


# ---------------------------------------------------------------- overlaps
def overlaps(batches):
    """-> (conflicts, edges) over patch ops sharing one (skill, file).

    conflicts: [(pid_a, pid_b, reason)] -- mutually exclusive, pick one.
    edges:     [(before, after, reason)] -- before must be approved first.
    """
    by_file = collections.defaultdict(list)
    for batch in batches:
        for op in batch["ops"]:
            if op["action"] == "patch" and op["old"]:
                by_file[(op["name"], op["file"])].append((batch["pid"], op["old"]))
    conflicts, edges = [], []
    for (name, rel), entries in by_file.items():
        for i, (pid_a, old_a) in enumerate(entries):
            for pid_b, old_b in entries[i + 1:]:
                if pid_a == pid_b:
                    continue
                if old_a == old_b:
                    conflicts.append((pid_a, pid_b, f"identical anchor on {name}/{rel}"))
                elif old_a in old_b:
                    edges.append((pid_b, pid_a, f"superset anchor on {name}/{rel}"))
                elif old_b in old_a:
                    edges.append((pid_a, pid_b, f"superset anchor on {name}/{rel}"))
    return conflicts, edges


def order_batches(batches, edges):
    """Topological order over `edges`, oldest-first among independent batches."""
    created = {b["pid"]: b["created"] for b in batches}
    blockers = collections.defaultdict(set)
    for before, after, _reason in edges:
        blockers[after].add(before)
    remaining = {b["pid"] for b in batches}
    ordered = []
    while remaining:
        ready = [p for p in remaining if not (blockers[p] & remaining)]
        if not ready:                      # cycle: fall back to oldest-first
            ready = list(remaining)
        pick = min(ready, key=lambda p: (created[p], p))
        ordered.append(pick)
        remaining.discard(pick)
    return ordered


# ---------------------------------------------------------------- main
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args()

    batches = load_queue()
    if not batches:
        print("pending queue is empty")
        return 0

    disk = snapshot(SKILLS_ROOT)
    conflicts, edges = overlaps(batches)
    order = order_batches(batches, edges)
    by_pid = {b["pid"]: b for b in batches}

    results, failed = [], []
    for pid in order:
        batch = by_pid[pid]
        detail = []
        passed = True
        for index, op in enumerate(batch["ops"]):
            pre = verdict(op, disk)
            ok, message = apply_op(op, disk)
            detail.append({"index": index, "action": op["action"], "name": op["name"],
                           "file": op["file"], "verdict": pre[0], "detail": pre[1],
                           "applied": ok, "result": message})
            if not ok:
                passed = False
        record = {"pid": pid, "summary": batch["summary"], "ops": detail,
                  "passes": passed, "op_count": len(batch["ops"]),
                  "over_limit": len(batch["ops"]) > MAX_BATCH_OPS}
        results.append(record)
        if not passed:
            failed.append(pid)

    if args.json:
        print(json.dumps({"conflicts": conflicts, "edges": edges,
                          "batches": results}, ensure_ascii=False, indent=1))
        return 0

    print(f"pending batches: {len(batches)}")
    print("\n-- mutually exclusive (pick one) --")
    if conflicts:
        for pid_a, pid_b, reason in conflicts:
            print(f"  {pid_a}  vs  {pid_b}   ({reason})")
    else:
        print("  (none)")
    print("\n-- ordering constraints (before -> after) --")
    if edges:
        for before, after, reason in edges:
            print(f"  {before} -> {after}   ({reason})")
    else:
        print("  (none)")
    print("\n-- rehearsal --")
    for record in results:
        flag = "PASS" if record["passes"] else "FAIL"
        if record["over_limit"]:
            flag += f"  (> {MAX_BATCH_OPS} ops: validator rejects outright)"
        print(f"\n{flag}  {record['pid']}  ops={record['op_count']}  {record['summary'][:60]}")
        for op in record["ops"]:
            mark = "ok " if op["applied"] else "!! "
            print(f"    {mark}op{op['index']} {op['action']:10} {op['name']}/{op['file']}"
                  f"  {op['verdict']} {op['result']}")
    print(f"\nbatches that fail as-is: {len(failed)}")
    if failed:
        print("  " + " ".join(failed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
