#!/usr/bin/env python3
"""Multi-query GitHub repo sweep for third-party project evaluation.

Why: a single search query gives a narrow slice of a category, and hand-merging
several JSON outputs across calls loses candidates. This runs N queries, dedupes
by full_name, applies the star/activity gates, and prints one ranked table.

Usage:
  python3 gh_repo_sweep.py                        # built-in default query set
  python3 gh_repo_sweep.py --min-stars 400 --max-age-days 150
  python3 gh_repo_sweep.py --queries "topic:ontology sort:stars" "topic:semantic-layer sort:stars"
  python3 gh_repo_sweep.py --detail cube-js/cube Canner/WrenAI

Output: /tmp/gh_repo_sweep.json (full merged set) + a printed shortlist.

Notes:
  * stdlib only (no requests) so it runs on a bare system python.
  * Unauthenticated search API allows ~10 req/min -> sleeps between queries.
  * Set GITHUB_TOKEN / GH_TOKEN to raise core-API limits; the token is never printed.
"""

import argparse
import datetime
import json
import os
import sys
import time
import urllib.parse
import urllib.request

DEFAULT_QUERIES = [
    "topic:ontology sort:stars",
    "topic:knowledge-graph sort:stars",
    "topic:semantic-layer sort:stars",
    "topic:agent-memory sort:stars",
    "graphrag in:name sort:stars",
]
OUT = "/tmp/gh_repo_sweep.json"


def _get(url):
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "hermes-project-eval"},
    )
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)


def sweep(queries, per_page):
    merged = {}
    for q in queries:
        url = (
            "https://api.github.com/search/repositories?q="
            + urllib.parse.quote(q)
            + f"&sort=stars&order=desc&per_page={per_page}"
        )
        try:
            data = _get(url)
        except Exception as exc:  # rate limit / transient -> keep going
            print(f"ERR {q} -> {exc}", file=sys.stderr)
            time.sleep(6)
            continue
        items = data.get("items", [])
        print(f"OK  {q} -> {len(items)} (total {data.get('total_count')})")
        for i in items:
            row = {
                "full_name": i["full_name"],
                "stars": i["stargazers_count"],
                "pushed": i["pushed_at"][:10],
                "created": i["created_at"][:7],
                "lang": i.get("language"),
                "archived": i["archived"],
                "desc": (i.get("description") or "")[:180],
                "topics": i.get("topics", [])[:10],
                "queries": [q],
            }
            if row["full_name"] in merged:
                merged[row["full_name"]]["queries"].append(q)
            else:
                merged[row["full_name"]] = row
        time.sleep(4)  # search API is ~10 req/min unauthenticated
    return merged


def shortlist(merged, min_stars, max_age_days):
    cutoff = (datetime.date.today() - datetime.timedelta(days=max_age_days)).isoformat()
    rows = [
        r
        for r in merged.values()
        if r["stars"] >= min_stars and r["pushed"] >= cutoff and not r["archived"]
    ]
    rows.sort(key=lambda r: -r["stars"])
    return rows


def detail(names):
    out = []
    for full_name in names:
        try:
            d = _get("https://api.github.com/repos/" + full_name)
        except Exception as exc:
            out.append({"name": full_name, "err": str(exc)})
            time.sleep(1)
            continue
        out.append(
            {
                "name": full_name,
                "stars": d["stargazers_count"],
                "pushed": d["pushed_at"][:10],
                "created": d["created_at"][:10],
                "lang": d.get("language"),
                "license": (d.get("license") or {}).get("spdx_id"),
                "size_mb": round(d["size"] / 1024, 1),
                "open_issues": d["open_issues_count"],
                "homepage": d.get("homepage"),
                "topics": d.get("topics", [])[:10],
                "desc": (d.get("description") or "")[:180],
            }
        )
        time.sleep(0.8)
    json.dump(out, open("/tmp/gh_repo_detail.json", "w"), ensure_ascii=False, indent=1)
    for r in sorted(out, key=lambda x: -x.get("stars", 0)):
        if "err" in r:
            print("ERR", r["name"], r["err"])
            continue
        print(
            f"{r['stars']:>7}star {r['pushed']} | {r['lang'] or '-':<10} | {r['license'] or '-':<12} | "
            f"{r['size_mb']:>7}MB | {r['name']}"
        )
        print(f"        {r['desc']}")
        print(f"        topics={','.join(r['topics'])}  home={r['homepage']}")
    print("\n-> /tmp/gh_repo_detail.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", nargs="+", default=DEFAULT_QUERIES)
    ap.add_argument("--per-page", type=int, default=25)
    ap.add_argument("--min-stars", type=int, default=400)
    ap.add_argument("--max-age-days", type=int, default=150)
    ap.add_argument("--detail", nargs="+", help="owner/repo ... -> per-repo metadata pass")
    a = ap.parse_args()

    if a.detail:
        detail(a.detail)
        return

    merged = sweep(a.queries, a.per_page)
    json.dump(merged, open(OUT, "w"), ensure_ascii=False, indent=1)
    rows = shortlist(merged, a.min_stars, a.max_age_days)
    print(
        f"\n=== merged {len(merged)} unique -> {len(rows)} pass "
        f">={a.min_stars}star & pushed within {a.max_age_days}d & not archived ==="
    )
    for r in rows:
        print(
            f"{r['stars']:>7}star {r['pushed']} {r['lang'] or '-':<12} "
            f"{r['full_name']:<46} {r['desc'][:80]}"
        )
    print(f"\n-> {OUT} (full merged set; re-read it instead of re-querying)")
    print("Next: shortlist ~3-6 candidates, then re-run with --detail to get license/size/issues.")


if __name__ == "__main__":
    main()
