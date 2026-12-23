# Contributing

## A pack must have
- `pack.yaml`: name, version, **owner** (a named SE), status (`draft` -> `validated` after a second independent customer run), `validated_on` (date, dtctl version, relevant product versions), `min_dtctl_version`, schemas touched, variables, apply order, rollback summary. Mark anything unverified as "to confirm".
- `README.md` (problem, when to use, **when NOT to use**, outcome, steps), `GOTCHAS.md` (symptom, cause, mitigation), `values.example.yaml` (fictional values only).
- `1-diagnose/` (read-only), `2-config/`, `3-validate/` (must detect failures that spans alone hide), `4-rollback/`.
- Tests under `tests/` (stdlib `unittest`) for any code.

## Rules
- English only (docs, comments, variables, queries, commit messages).
- **Anonymize**: no customer or organization names, real host names/prefixes, real host group names, tenant IDs or URLs, objectIds, tokens. Use neutral examples (`webapp`, `Nodes-Prod`, `abc12345`). Real values stay in git-ignored files.
- Never add anything that mutates a tenant by default. Applying is a separate, explicit step.
- Verify tool behavior (dtctl) against the installed `--help` and record the version; do not rely on memory.
- Settings objects that already exist in every tenant (for example `builtin:service-detection-v2-for-oneagent`) are **read-modify-write**, never a static template.

## Adding a pack
1. Solve the case with a customer, keeping the final applied files.
2. Ask Claude to generalize the session into `packs/<name>/` following an existing pack's structure.
3. Add a local regression check against the real files (kept git-ignored) to prove nothing was lost.
4. Anonymization checklist: `python3 _tools/check_leaks.py` with your customer terms in `.leakwords`; skim the diff for hostnames, URLs, IDs.
5. Open a PR; the pack owner and one other SE review. Keep `status: draft` until a second customer run succeeds.

## Checklist before merging
- [ ] `python3 -m unittest discover -s packs/<name>/tests` passes
- [ ] `python3 _tools/check_leaks.py` passes
- [ ] `pack.yaml` has owner, `validated_on`, `min_dtctl_version`
- [ ] GOTCHAS updated with anything new that went wrong
