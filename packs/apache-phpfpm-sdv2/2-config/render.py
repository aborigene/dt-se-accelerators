#!/usr/bin/env python3
"""Render the apache-phpfpm-sdv2 pack from a values file.

Two subcommands:

  rules   Validate the values file and write one settings file per object:
            10-apache-<prefix>.yaml   one Service Detection rule per Apache prefix
            20-phpfpm.yaml            one PHP-FPM rule (one service per host group)
          Pure function of the values file. Needs no tenant access.

  sdv2    Read-modify-write of builtin:service-detection-v2-for-oneagent.
          Reads the LIVE object (dtctl) or a snapshot (--from-file), changes ONLY
          enableSDV2ForAnyWorkload and conditionForAnyWorkload, keeps objectId and
          every other field (Kubernetes condition, FaaS), prints a diff and writes
            90-sdv2-oneagent.yaml
          plus a backup of the live object under backup/.

Nothing here mutates a tenant. Applying is a separate, explicit step (see README).
"""
import argparse
import copy
import difflib
import json
import re
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("PyYAML is required: pip install -r requirements.txt")

PACK_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PACK_DIR.parent.parent
PACK_NAME = PACK_DIR.name

RULES_SCHEMA = "builtin:service-detection-rules"
SDV2_SCHEMA = "builtin:service-detection-v2-for-oneagent"
HOST_GROUP_PLACEHOLDER = "{dt.host_group.id}"

DEFAULTS = {
    "apache": {"process_group_name": "Apache Web Server httpd"},
    "phpfpm": {
        "enabled": True,
        "process_group_name": "PHP-FPM",
        "name_template": "PHP on FPM pool www - " + HOST_GROUP_PLACEHOLDER,
    },
}

PREFIX_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.]*(-[A-Za-z0-9_.]+)*$")
# Values are interpolated into DQL matcher strings: forbid anything that could break out.
SAFE_STR_RE = re.compile(r'^[^"\\\r\n]+$')


class ValuesError(Exception):
    def __init__(self, errors):
        super().__init__("\n".join(errors))
        self.errors = errors


# --------------------------------------------------------------------------- values


def load_values(path):
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValuesError([f"{path}: top level must be a mapping"])
    return data


def validate_values(raw):
    """Return (values_with_defaults, warnings). Raise ValuesError listing every problem."""
    errors, warnings = [], []
    v = copy.deepcopy(DEFAULTS)
    for section in ("apache", "phpfpm", "host_groups"):
        if section in raw:
            if not isinstance(raw[section], dict):
                errors.append(f"'{section}' must be a mapping")
            else:
                v.setdefault(section, {}).update(raw[section])
    v.setdefault("host_groups", {})
    for unknown in set(raw) - {"apache", "phpfpm", "host_groups"}:
        errors.append(f"unknown top-level key '{unknown}'")

    # apache
    a = v["apache"]
    prefixes = a.get("prefixes")
    if not isinstance(prefixes, list) or not prefixes:
        errors.append("apache.prefixes: required, non-empty list")
        prefixes = []
    seen = set()
    for p in prefixes:
        if not isinstance(p, str) or not PREFIX_RE.match(p):
            errors.append(
                f"apache.prefixes: invalid prefix {p!r} (letters, digits, '_', '.', inner '-'; "
                "no wildcard, no trailing '-': the renderer appends '-*' itself)"
            )
        elif p in seen:
            errors.append(f"apache.prefixes: duplicate prefix {p!r}")
        seen.add(p)
    for p in seen:
        for q in seen:
            if p != q and (q + "-").startswith(p + "-"):
                warnings.append(
                    f"prefix {p!r} also matches hosts of {q!r} ('{p}-*' matches '{q}-01'); "
                    "the first matching rule wins, check the host names"
                )
    for key in ("process_group_name",):
        if not isinstance(a.get(key), str) or not SAFE_STR_RE.match(a.get(key, "")):
            errors.append(f"apache.{key}: required string without quotes or backslashes")

    # phpfpm
    f = v["phpfpm"]
    if not isinstance(f.get("enabled"), bool):
        errors.append("phpfpm.enabled: must be true or false")
    if f.get("enabled") is True:
        if not isinstance(f.get("process_group_name"), str) or not SAFE_STR_RE.match(f["process_group_name"]):
            errors.append("phpfpm.process_group_name: required string without quotes or backslashes")
        t = f.get("name_template")
        if not isinstance(t, str) or not t.strip():
            errors.append("phpfpm.name_template: required string")
        elif HOST_GROUP_PLACEHOLDER not in t:
            errors.append(
                f"phpfpm.name_template must contain {HOST_GROUP_PLACEHOLDER}; without it every "
                "host group collapses into a single service"
            )
        elif '"' in t or "\\" in t:
            errors.append("phpfpm.name_template: no quotes or backslashes")

    # host groups
    h = v["host_groups"]
    mode = h.get("mode")
    if mode not in ("wildcard", "explicit"):
        errors.append("host_groups.mode: must be 'wildcard' or 'explicit'")
    elif mode == "wildcard":
        pat = h.get("pattern")
        if not isinstance(pat, str) or not SAFE_STR_RE.match(pat) or "*" not in pat:
            errors.append("host_groups.pattern: required string containing '*', e.g. \"*-Prod\"")
        else:
            warnings.append(
                "wildcard mode: new host groups matching the pattern join SDv2 automatically; "
                "an Apache prefix without its own rule then falls back to the SDv2 default name"
            )
    else:
        lst = h.get("explicit")
        if not isinstance(lst, list) or not lst or not all(
            isinstance(x, str) and SAFE_STR_RE.match(x) for x in lst
        ):
            errors.append("host_groups.explicit: required non-empty list of host group names")
    if errors:
        raise ValuesError(errors)
    return v, warnings


# --------------------------------------------------------------------------- builders


def apache_rule(prefix, v):
    pg = v["apache"]["process_group_name"]
    return {
        "schemaId": RULES_SCHEMA,
        "scope": "environment",
        "value": {
            "enabled": True,
            "rule": {
                "ruleName": f"{prefix} - Apache (single service for all hosts)",
                "description": (
                    f"Groups the per-host Apache services of hosts '{prefix}-*' into one service "
                    f"named '{prefix}'. Generated by accelerator pack {PACK_NAME}."
                ),
                "condition": f'matchesValue(host.name, "{prefix}-*") and dt.process_group.detected_name == "{pg}"',
                # Any attribute here becomes part of the service ID. Host group is constant for
                # a prefix, so it does not split the service.
                "additionalRequiredAttributes": ["dt.host_group.id"],
                "serviceNameTemplate": prefix,
            },
        },
    }


def phpfpm_rule(v):
    f = v["phpfpm"]
    pg = f["process_group_name"]
    return {
        "schemaId": RULES_SCHEMA,
        "scope": "environment",
        "value": {
            "enabled": True,
            "rule": {
                "ruleName": "PHP-FPM - one service per host group",
                "description": (
                    "One PHP-FPM service per host group, with the host group in the name. "
                    "dt.process_group.detected_name is part of the service ID so PHP-FPM never "
                    f"shares an ID with the Apache service of the same host group. Generated by accelerator pack {PACK_NAME}."
                ),
                "condition": f'dt.process_group.detected_name == "{pg}"',
                "additionalRequiredAttributes": ["dt.process_group.detected_name"],
                "serviceNameTemplate": f["name_template"],
            },
        },
    }


def build_any_workload_condition(v):
    """conditionForAnyWorkload: host group scope AND (Apache OR PHP-FPM)."""
    h = v["host_groups"]
    if h["mode"] == "wildcard":
        scope = f'matchesValue(dt.host_group.id, "{h["pattern"]}")'
    else:
        scope = "(" + " or ".join(f'dt.host_group.id == "{g}"' for g in h["explicit"]) + ")"
    pgs = [v["apache"]["process_group_name"]]
    if v["phpfpm"]["enabled"]:
        pgs.append(v["phpfpm"]["process_group_name"])
    procs = " or ".join(f'dt.process_group.detected_name == "{p}"' for p in pgs)
    if len(pgs) > 1:
        procs = f"({procs})"
    return f"{scope} and {procs}"


# --------------------------------------------------------------------------- output


def dump_yaml(obj):
    return yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, width=100000)


def render_rules(values, out_dir):
    """Write rule files; return the list of written paths (apply order)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in list(out_dir.glob("10-*.yaml")) + list(out_dir.glob("20-*.yaml")):
        stale.unlink()
    written = []
    for prefix in sorted(values["apache"]["prefixes"]):
        p = out_dir / f"10-apache-{prefix}.yaml"
        p.write_text(dump_yaml(apache_rule(prefix, values)), encoding="utf-8")
        written.append(p)
    if values["phpfpm"]["enabled"]:
        p = out_dir / "20-phpfpm.yaml"
        p.write_text(dump_yaml(phpfpm_rule(values)), encoding="utf-8")
        written.append(p)
    return written


def read_live_sdv2(from_file=None):
    if from_file:
        text = Path(from_file).read_text(encoding="utf-8")
    else:
        proc = subprocess.run(
            ["dtctl", "get", "settings", "--schema", SDV2_SCHEMA, "-o", "json"],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"dtctl failed: {(proc.stdout + proc.stderr).strip()[:500]}")
        text = proc.stdout
    data = json.loads(text)
    if isinstance(data, dict) and "result" in data:  # agent-mode envelope
        data = data["result"]
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or len(data) != 1:
        raise RuntimeError(
            f"expected exactly 1 live {SDV2_SCHEMA} object, got "
            f"{len(data) if isinstance(data, list) else type(data).__name__}"
        )
    return data[0]


def modify_sdv2(live, condition, force=False):
    """Return the new settings object. Changes ONLY the two any-workload fields."""
    for key in ("objectId", "value"):
        if key not in live:
            raise RuntimeError(f"live object has no '{key}'")
    value = live["value"]
    if value.get("enableSDV2ForAnyWorkload") is True and value.get("conditionForAnyWorkload") != condition and not force:
        raise RuntimeError(
            "SDv2 for generic workloads is already enabled with a different condition:\n"
            f"  live: {value.get('conditionForAnyWorkload')!r}\n"
            "Someone configured this before. Review it, then re-run with --force to overwrite."
        )
    new_value = copy.deepcopy(value)
    new_value["enableSDV2ForAnyWorkload"] = True
    new_value["conditionForAnyWorkload"] = condition
    return {
        "objectId": live["objectId"],
        "schemaId": SDV2_SCHEMA,
        "scope": "environment",  # observed: the API reports "" on read and accepts "environment" on write
        "value": new_value,
    }


def diff_values(old, new):
    a = dump_yaml(old).splitlines(keepends=True)
    b = dump_yaml(new).splitlines(keepends=True)
    return "".join(difflib.unified_diff(a, b, "live", "new", n=2))


def render_sdv2(values, out_dir, from_file=None, force=False):
    live = read_live_sdv2(from_file)
    new = modify_sdv2(live, build_any_workload_condition(values), force=force)
    out_dir.mkdir(parents=True, exist_ok=True)
    backup = out_dir / "backup"
    backup.mkdir(exist_ok=True)
    (backup / "sdv2-live.json").write_text(json.dumps(live, indent=2), encoding="utf-8")
    path = out_dir / "90-sdv2-oneagent.yaml"
    path.write_text(dump_yaml(new), encoding="utf-8")
    return path, diff_values(live["value"], new["value"])


# --------------------------------------------------------------------------- CLI


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("rules", "sdv2"):
        sp = sub.add_parser(name)
        sp.add_argument("--values", required=True, help="path to values.<customer>.yaml")
        sp.add_argument("--out", help=f"output dir (default: out/{PACK_NAME})")
        if name == "sdv2":
            sp.add_argument("--from-file", help="read the live object from a JSON snapshot instead of dtctl")
            sp.add_argument("--force", action="store_true", help="overwrite an existing, different any-workload condition")
    args = ap.parse_args(argv)
    out_dir = Path(args.out) if args.out else REPO_ROOT / "out" / PACK_NAME
    try:
        values, warnings = validate_values(load_values(args.values))
    except ValuesError as e:
        print("Invalid values file:", file=sys.stderr)
        for err in e.errors:
            print(f"  - {err}", file=sys.stderr)
        return 2
    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)

    if args.cmd == "rules":
        files = render_rules(values, out_dir)
        print(f"Rendered {len(files)} rule file(s) into {out_dir}:")
        for f in files:
            print(f"  {f.name}")
        print("Next: python3 2-config/render.py sdv2 --values ... (SDv2 activation, applied LAST)")
        return 0

    try:
        path, diff = render_sdv2(values, out_dir, args.from_file, args.force)
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(f"Wrote {path}")
    print("Diff of the SDv2 object (live -> new). Only the two any-workload fields may change:")
    print(diff or "  (no change)")
    print(f"Live object backed up to {out_dir / 'backup' / 'sdv2-live.json'}")
    print("Apply order: 10-*.yaml, 20-phpfpm.yaml, then 90-sdv2-oneagent.yaml (always last).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
