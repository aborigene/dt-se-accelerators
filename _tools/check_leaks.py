#!/usr/bin/env python3
"""Fail if the repository contains customer-specific strings.

Scans files that git would commit (tracked + untracked, minus ignored). Checks:
  - every non-empty line of .leakwords (git-ignored, one term per line, case-insensitive)
  - generic patterns: tenant URLs, Dynatrace tokens, base64 objectIds, entity IDs.

Usage: python3 _tools/check_leaks.py
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

GENERIC = {
    "tenant URL": re.compile(r"\b[a-z0-9]{8}\.(?:apps|live|sprint|dev)\.dynatrace(?:labs)?\.com\b", re.I),
    "Dynatrace token": re.compile(r"\bdt0[a-z][0-9]{2}\.[A-Z0-9]{8,}"),
    "settings objectId": re.compile("vu9U3h" + "Xa3q0"),  # split so this file does not match itself
    "entity ID": re.compile(r"\b(?:SERVICE|HOST|PROCESS_GROUP|PROCESS)-[0-9A-F]{16}\b"),
}
SKIP_SUFFIXES = {".png", ".jpg", ".gif", ".pdf", ".zip", ".pyc"}


def files():
    try:
        out = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=ROOT, capture_output=True, check=True,
        ).stdout.decode().split("\0")
        return [ROOT / p for p in out if p]
    except (subprocess.CalledProcessError, FileNotFoundError):
        skip = {".git", "out", "customers", ".venv", "__pycache__"}
        return [p for p in ROOT.rglob("*") if p.is_file() and not (set(p.relative_to(ROOT).parts) & skip)]


def main():
    words_file = ROOT / ".leakwords"
    words = []
    if words_file.exists():
        words = [w.strip().lower() for w in words_file.read_text(encoding="utf-8").splitlines() if w.strip() and not w.startswith("#")]
    else:
        print("note: no .leakwords file; only generic patterns are checked", file=sys.stderr)
    findings = []
    for path in files():
        if path.suffix in SKIP_SUFFIXES or not path.is_file() or path.name == ".leakwords":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = path.relative_to(ROOT)
        for n, line in enumerate(text.splitlines(), 1):
            low = line.lower()
            for w in words:
                if w in low:
                    findings.append(f"{rel}:{n}: forbidden term {w!r}")
            for label, rx in GENERIC.items():
                if rx.search(line):
                    findings.append(f"{rel}:{n}: {label}")
    if findings:
        print("LEAK CHECK FAILED:")
        print("\n".join(findings))
        return 1
    print(f"Leak check OK ({len(words)} local terms + {len(GENERIC)} generic patterns).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
