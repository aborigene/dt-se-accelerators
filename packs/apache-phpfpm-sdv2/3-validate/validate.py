#!/usr/bin/env python3
"""Mandatory post-apply validation: spans AND Smartscape entities, including ID collisions.

Why this exists: a service can look correct in spans (dt.service.name) while two services
share one entity ID, so one of them silently disappears from the Services Explorer.

Checks (read-only, dtctl queries):
  1. Every expected service name appears in recent server spans.
  2. Each span service ID exists as a SERVICE entity in Smartscape, with the same name.
  3. No ID carries two different names (ID collision).
  4. No expected name maps to more than one ID (grouping did not take effect).

Exit code 0 = all good, 1 = problems found, 2 = bad input.
Wait ~5 minutes after applying before running this: agents and Smartscape need time.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "2-config"))
import render  # noqa: E402

SPANS_DQL = (
    'fetch spans, from:-{window} | filter span.kind == "server" and isNotNull(dt.smartscape.service) '
    "| summarize n = count(), by:{{dt.service.name, dt.smartscape.service}}"
)
ENTITY_DQL = "smartscapeNodes SERVICE | fields id, name"


def dql(query):
    proc = subprocess.run(["dtctl", "query", query, "-o", "json"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"dtctl query failed: {(proc.stdout + proc.stderr).strip()[:400]}")
    data = json.loads(proc.stdout)
    return data["records"] if isinstance(data, dict) else data


def expected_matchers(values):
    """Return (exact_names, regexes) of service names this pack should have produced."""
    exact = set(values["apache"]["prefixes"])
    regexes = []
    if values["phpfpm"]["enabled"]:
        t = re.escape(values["phpfpm"]["name_template"]).replace(re.escape(render.HOST_GROUP_PLACEHOLDER), ".+")
        regexes.append(re.compile("^" + t + "$"))
    return exact, regexes


def analyze(span_rows, entity_rows, values):
    """Pure function: returns (problems, report_lines)."""
    exact, regexes = expected_matchers(values)

    def is_expected(name):
        return name in exact or any(r.match(name) for r in regexes)

    entities = {}
    for r in entity_rows:
        entities.setdefault(r["id"], set()).add(r["name"])
    names_by_id, ids_by_name = {}, {}
    for r in span_rows:
        sid, name = r["dt.smartscape.service"], r["dt.service.name"]
        names_by_id.setdefault(sid, set()).add(name)
        ids_by_name.setdefault(name, set()).add(sid)

    problems, report = [], []
    for name in sorted(exact):
        if name not in ids_by_name:
            problems.append(f"MISSING in spans: expected service '{name}' has no server spans in the window")
    if not any(regexes and any(r.match(n) for r in regexes) for n in ids_by_name) and regexes:
        problems.append("MISSING in spans: no PHP-FPM service matching the name template")
    for name in sorted(n for n in ids_by_name if is_expected(n)):
        ids = ids_by_name[name]
        report.append(f"  {name}: {len(ids)} id(s)")
        if len(ids) > 1:
            problems.append(f"NOT GROUPED: '{name}' maps to {len(ids)} entity IDs {sorted(ids)}")
        for sid in ids:
            if sid not in entities:
                problems.append(f"NO ENTITY: {sid} ('{name}') is in spans but missing in Smartscape")
            elif name not in entities[sid]:
                problems.append(f"NAME MISMATCH: {sid} is '{name}' in spans but {sorted(entities[sid])} in Smartscape")
    for sid, names in sorted(names_by_id.items()):
        if len(names) > 1 and any(is_expected(n) for n in names):
            problems.append(f"ID COLLISION: {sid} carries several names {sorted(names)}")
    return problems, report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--values", required=True)
    ap.add_argument("--window", default="15m", help="span lookback window (default 15m)")
    args = ap.parse_args(argv)
    try:
        values, _ = render.validate_values(render.load_values(args.values))
    except render.ValuesError as e:
        print("Invalid values file:\n  - " + "\n  - ".join(e.errors), file=sys.stderr)
        return 2
    try:
        spans = dql(SPANS_DQL.format(window=args.window))
        entities = dql(ENTITY_DQL)
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    problems, report = analyze(spans, entities, values)
    print("Expected services found in spans:")
    print("\n".join(report) or "  (none)")
    if problems:
        print("\nPROBLEMS:")
        print("\n".join(f"  - {p}" for p in problems))
        print("\nSee GOTCHAS.md (ID collision, rule order, SDv2 scope). If the apply was minutes ago, wait and retry.")
        return 1
    print("\nOK: spans and Smartscape agree, no ID collisions.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
