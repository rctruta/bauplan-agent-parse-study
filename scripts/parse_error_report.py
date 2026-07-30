"""Derive every number in the README from the traces in this repo.

No figure in the README is hand-typed. Run this to re-derive them:

    python scripts/parse_error_report.py

Two rules this script exists to enforce, both learned the hard way:

1. ONLY REAL-MODE TRACES COUNT. The harness can run against a mock target.
   A mock target cannot produce a real error, so including mock traces
   dilutes any failure rate toward zero and makes the result meaningless.
   Only real-mode traces were exported to this repo, and this script
   re-verifies that rather than trusting it.

2. TWO ERROR CLASSES MUST NOT BE CONFLATED. `failed to parse project file`
   (the subject of BauplanLabs/bauplan#369) and `Failed to parse SQL` are
   different failures with different causes. An earlier count merged them and
   overstated the issue by 5x. They are reported separately here and always
   should be.
"""
from __future__ import annotations

import collections
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PROJECT_FILE_ERR = "failed to parse project file"
SQL_ERR = "failed to parse sql"


def trace_mode(path: str) -> str | None:
    """'real' if any tool_result executed against the real target."""
    seen = set()
    with open(path) as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("event") == "tool_result":
                seen.add(rec.get("mode"))
    if "real" in seen:
        return "real"
    return "mock" if "mock" in seen else None


def model_of(path: str) -> str:
    b = os.path.basename(path)
    m = re.match(r"trace_(.+?)_cell_", b)
    return m.group(1) if m else b.replace("trace_", "").replace(".jsonl", "")


def cell_of(path: str) -> str:
    b = os.path.basename(path)
    m = re.search(r"(cell_\d+_[a-z0-9_]+?)(_r\d+)", b)
    return m.group(1) if m else "unknown"


def scan(path: str) -> dict:
    proj = sql = 0
    samples = []
    with open(path) as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("event") != "tool_result":
                continue
            body = str(rec.get("result", "")).lower()
            if PROJECT_FILE_ERR in body:
                proj += 1
                if len(samples) < 1:
                    samples.append(str(rec.get("result", ""))[:200])
            elif SQL_ERR in body:
                sql += 1
    return {"project_file": proj, "sql": sql, "samples": samples}


def main() -> int:
    paths = sorted(glob.glob(os.path.join(ROOT, "runs", "**", "*.jsonl"),
                             recursive=True))
    if not paths:
        print("no traces found", file=sys.stderr)
        return 1

    modes = collections.Counter(trace_mode(p) for p in paths)
    if set(modes) - {"real"}:
        print(f"REFUSING: repo contains non-real traces: {dict(modes)}",
              file=sys.stderr)
        return 1

    rows = {p: scan(p) for p in paths}
    proj_hits = {p: r for p, r in rows.items() if r["project_file"]}
    sql_hits = {p: r for p, r in rows.items() if r["sql"]}

    print("=" * 68)
    print("BauplanLabs/bauplan#369 — 'failed to parse project file'")
    print("=" * 68)
    print(f"real-mode traces in this repo : {len(paths)}")
    print(f"traces hitting the error      : {len(proj_hits)}")
    print(f"total occurrences             : {sum(r['project_file'] for r in proj_hits.values())}")
    worst = max((r["project_file"] for r in proj_hits.values()), default=0)
    print(f"worst single run              : {worst} occurrences")
    print()
    print("by model / cell:")
    for p, r in sorted(proj_hits.items(), key=lambda kv: -kv[1]["project_file"]):
        print(f"  {r['project_file']:>3}x  {model_of(p):<34} {cell_of(p)}")

    print()
    print("models affected  :", ", ".join(sorted({model_of(p) for p in proj_hits})))
    print("cells affected   :", ", ".join(sorted({cell_of(p) for p in proj_hits})))

    print()
    print("-" * 68)
    print("SEPARATE error class — NOT issue #369, reported for completeness")
    print("-" * 68)
    print(f"'Failed to parse SQL' : {len(sql_hits)} traces, "
          f"{sum(r['sql'] for r in sql_hits.values())} occurrences")

    print()
    print("verbatim error string returned to the agent:")
    for p, r in proj_hits.items():
        for s in r["samples"]:
            print(f"  {s}")
        break
    return 0


if __name__ == "__main__":
    sys.exit(main())
