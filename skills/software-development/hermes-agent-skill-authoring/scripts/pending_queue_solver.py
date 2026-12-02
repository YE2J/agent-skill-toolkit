#!/usr/bin/env python3
"""Read-only solver for the skill write-approval queue.

Classifies every pending proposal against the real disk, elects one keeper per
competing group, derives an execution order from anchor containment, and
replays the plan in memory with the same matcher the approve path uses.

Read-only: it never writes to ~/.hermes/skills or ~/.hermes/pending. It only
prints a plan, and with --json it writes that plan to the path you name.

Run with the Hermes checkout's own interpreter (it imports tools.fuzzy_match):

    cd ~/.hermes/hermes-agent && venv/bin/python <this file>
    cd ~/.hermes/hermes-agent && venv/bin/python <this file> --json /tmp/plan.json

Exit code is always 0; the plan itself reports what is unexecutable.
"""
from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import heapq
import json
import os
import re
import sys

HERMES_HOME = os.path.expanduser("~/.hermes")
PENDING = os.path.join(HERMES_HOME, "pending", "skills")
SKILLS = os.path.join(HERMES_HOME, "skills")

sys.path.insert(0, os.path.join(HERMES_HOME, "hermes-agent"))
from tools.fuzzy_match import fuzzy_find_and_replace  # noqa: E402

# verdict -> rank (lower is better); a clean rank makes an op a keeper candidate.
RANK = {
    "CREATE_OK": 0, "WRITE_OK": 0, "PATCH_OK": 0,
    "ALREADY_ON_DISK": 3, "ANCHOR_MISSING": 2, "SKILL_NOT_FOUND": 2,
}
# verdicts that can never land, whatever the matcher does with them
UNEXECUTABLE = ("ANCHOR_MISSING", "SKILL_NOT_FOUND", "ALREADY_ON_DISK")


def load_disk():
    """Map (skill, relpath) -> text for every file under the default skills tree."""
    disk = {}
    for dp, _dns, fns in os.walk(SKILLS):
        if "SKILL.md" not in fns:
            continue
        name = os.path.basename(dp)
        for root, _d, files in os.walk(dp):
            for f in files:
                p = os.path.join(root, f)
                try:
                    disk[(name, os.path.relpath(p, dp))] = open(
                        p, encoding="utf-8-sig", errors="replace").read()
                except OSError:
                    pass
    return disk


def load_queue():
    """Read every pending record; flatten batch payloads into individual ops."""
    recs = []
    for fp in sorted(glob.glob(os.path.join(PENDING, "*.json"))):
        try:
            d = json.load(open(fp, encoding="utf-8-sig"))
        except Exception:
            continue
        payload = d.get("payload") or {}
        ops = payload.get("operations") if payload.get("action") == "batch" else [payload]
        inherited = None
        m = re.search(r"on ([A-Za-z0-9_\-]+)$", d.get("summary") or "")
        if m:
            inherited = m.group(1)
        for i, op in enumerate(ops or []):
            op = dict(op)
            op["_name"] = op.get("name") or inherited
            recs.append({
                "pid": d.get("id"), "created": d.get("created_at", 0),
                "origin": d.get("origin"), "op": op, "idx": i,
            })
    return recs


def verdict(disk, r):
    op = r["op"]
    nm = op.get("_name")
    rel = op.get("file_path") or "SKILL.md"
    act = op.get("action")
    if not nm:
        return "SKILL_NOT_FOUND"
    cur = disk.get((nm, rel))
    if act == "create":
        return "CREATE_OK" if (nm, "SKILL.md") not in disk else "ALREADY_ON_DISK"
    if act == "write_file":
        new = op.get("file_content") or ""
        return "WRITE_OK" if cur != new else "ALREADY_ON_DISK"
    if cur is None:
        return "SKILL_NOT_FOUND"
    old = op.get("old_string") or ""
    if not old:
        return "ANCHOR_MISSING"
    n = cur.count(old)
    if n == 1:
        return "PATCH_OK"
    if n > 1:
        return f"AMBIGUOUS_x{n}"
    feat = (op.get("new_string") or "").strip()[-60:]
    return "ALREADY_ON_DISK" if (len(feat) > 20 and feat in cur) else "ANCHOR_MISSING"


def group_key(r):
    """(skill, action, file, signature).

    For write_file the old_string is empty, so keying on it would put two
    DIFFERENT bodies for one path in the same group and silently discard the
    non-keeper. Key those by content hash instead.
    """
    op = r["op"]
    if op.get("action") == "write_file":
        sig = "sha:" + hashlib.sha256(
            (op.get("file_content") or "").encode()).hexdigest()[:16]
    else:
        sig = (op.get("old_string") or "")[:300]
    return (op.get("_name"), op.get("action"),
            op.get("file_path") or "SKILL.md", sig)


def apply_op(disk, op):
    """Apply one op to `disk`; returns (ok, message). Never raises."""
    nm = op.get("_name")
    act = op.get("action")
    rel = op.get("file_path") or "SKILL.md"
    if act == "create":
        disk[(nm, "SKILL.md")] = op.get("content") or ""
        return True, "create"
    if act == "write_file":
        disk[(nm, rel)] = op.get("file_content") or ""
        return True, "write"
    if act == "patch":
        cur = disk.get((nm, rel))
        if cur is None:
            return False, "target-missing"
        new, count, _strategy, err = fuzzy_find_and_replace(
            cur, op.get("old_string") or "", str(op.get("new_string") or ""),
            bool(op.get("replace_all")))
        if err or count == 0:
            return False, f"anchor-miss(count={count})"
        disk[(nm, rel)] = new
        return True, "patch"
    return False, f"unsupported-action({act})"


def solve():
    disk0 = load_disk()
    recs = load_queue()
    by_batch = collections.defaultdict(list)
    for r in recs:
        by_batch[r["pid"]].append(r)

    # --- group and elect a keeper per group ---------------------------------
    groups = collections.defaultdict(list)
    for r in recs:
        r["_key"] = group_key(r)
        groups[r["_key"]].append(r)
    keeper = {}
    for key, items in groups.items():
        for r in items:
            r["_verdict"] = verdict(disk0, r)
        best = min(RANK.get(r["_verdict"], 9) for r in items)
        cands = [r for r in items if RANK.get(r["_verdict"], 9) == best]
        keeper[key] = max(cands, key=lambda r: (r.get("created") or 0))["pid"]
    for r in recs:
        r["_keeper"] = keeper[r["_key"]]
        r["_is_keeper"] = r["pid"] == keeper[r["_key"]]
        r["_group_size"] = len(groups[r["_key"]])

    # --- order: containment edges ------------------------------------------
    # If A's old_string strictly contains B's old_string on the same file,
    # A must land first (B's anchor survives inside A's rewrite).
    edges = collections.defaultdict(set)
    by_file = collections.defaultdict(list)
    for r in recs:
        if r["op"].get("action") == "patch" and r["op"].get("old_string"):
            by_file[(r["op"]["_name"],
                     r["op"].get("file_path") or "SKILL.md")].append(r)
    for _key, rs in by_file.items():
        for a in rs:
            for b in rs:
                if a["pid"] == b["pid"]:
                    continue
                oa = a["op"]["old_string"]
                ob = b["op"]["old_string"]
                if oa != ob and oa.startswith(ob):
                    edges[a["pid"]].add(b["pid"])
    indeg = {p: 0 for p in by_batch}
    for _b, afters in edges.items():
        for a in afters:
            indeg[a] += 1

    def created(pid):
        return min(r.get("created") or 0 for r in by_batch[pid])

    heap = [(created(p), p) for p in by_batch if indeg[p] == 0]
    heapq.heapify(heap)
    order = []
    while heap:
        _, pid = heapq.heappop(heap)
        order.append(pid)
        for after in sorted(edges.get(pid, ())):
            indeg[after] -= 1
            if indeg[after] == 0:
                heapq.heappush(heap, (created(after), after))
    for pid in by_batch:            # any cycle leftovers, oldest first
        if pid not in order:
            order.append(pid)

    # --- decide keep/drop per op -------------------------------------------
    disk = dict(disk0)
    plan = {}
    for pid in order:
        keep, drop = [], []
        for r in by_batch[pid]:
            loser = (r["_group_size"] > 1 and not r["_is_keeper"])
            snapshot = dict(disk)
            ok, msg = apply_op(disk, r["op"])
            v = r["_verdict"]
            if v.startswith("AMBIGUOUS") or v in UNEXECUTABLE:
                ok, msg = False, v
            if loser:
                # A dropped op never lands, so it must not change the disk that
                # later ops are judged against: roll the simulation back.
                disk.clear()
                disk.update(snapshot)
            item = {
                "idx": r["idx"], "action": r["op"].get("action"),
                "file": r["op"].get("file_path") or "SKILL.md",
                "verdict": r["_verdict"], "keeper": r["_is_keeper"],
                "group_size": r["_group_size"], "ok": ok,
                "reason": ("duplicate-group-loser" if loser
                           else ("" if ok else msg)),
            }
            (keep if (ok and not loser) else drop).append(item)
        plan[pid] = {"keep": keep, "drop": drop}

    # Replay only the kept ops, in order: zero failures => the order works.
    disk = dict(disk0)
    replay_failures = []
    for pid in order:
        for item in plan[pid]["keep"]:
            r = by_batch[pid][item["idx"]]
            ok, msg = apply_op(disk, r["op"])
            if not ok:
                replay_failures.append({"pid": pid, "idx": item["idx"], "msg": msg})

    whole = [p for p in order if len(plan[p]["keep"]) == len(by_batch[p])]
    split = [p for p in order
             if 0 < len(plan[p]["keep"]) < len(by_batch[p])]
    dropped = [p for p in order if not plan[p]["keep"]]

    # --- slice by risk: net-new files first --------------------------------
    def is_net_new(r):
        op = r["op"]
        nm = op["_name"]
        rel = op.get("file_path") or "SKILL.md"
        if op.get("action") == "create":
            return (nm, "SKILL.md") not in disk0
        if op.get("action") == "write_file":
            return (nm, rel) not in disk0
        return False

    net_new = [p for p in order
               if all(is_net_new(r) for r in by_batch[p])]
    slice1 = [p for p in net_new if len(plan[p]["keep"]) == len(by_batch[p])]

    return {
        "order": order, "plan": plan, "by_batch": by_batch,
        "whole": whole, "split": split, "dropped": dropped,
        "slice1_net_new": slice1,
        "replay_failures": replay_failures,
        "total_batches": len(by_batch),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", metavar="PATH",
                    help="also write the plan as JSON to PATH")
    args = ap.parse_args()

    s = solve()
    print(f"batches={s['total_batches']}  whole={len(s['whole'])}  "
          f"split={len(s['split'])}  drop={len(s['dropped'])}  "
          f"slice1(net-new)={len(s['slice1_net_new'])}")
    if s["replay_failures"]:
        print(f"REPLAY FAILURES: {len(s['replay_failures'])}")
        for f in s["replay_failures"][:10]:
            print(f"  {f['pid']} op{f['idx']}: {f['msg']}")
    else:
        print("replay: 0 failures (order is executable)")

    if args.json:
        out = {
            "order": s["order"], "whole": s["whole"], "split": s["split"],
            "dropped": s["dropped"], "slice1_net_new": s["slice1_net_new"],
            "replay_failures": s["replay_failures"],
            "plan": s["plan"],
            "verdicts": {
                pid: {
                    "skills": sorted({r["op"]["_name"] for r in rs}),
                    "verdicts": [r["_verdict"] for r in rs],
                    "n": len(rs),
                    "created": min(r.get("created") or 0 for r in rs),
                }
                for pid, rs in s["by_batch"].items()
            },
        }
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        print(f"wrote {args.json}")


if __name__ == "__main__":
    main()
