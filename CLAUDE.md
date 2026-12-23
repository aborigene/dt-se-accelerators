# Instructions for Claude Code (and other LLMs) working in this repository

This repository holds **accelerator packs**: validated, parameterized Dynatrace configurations that a Solutions Engineer (SE) applies to a customer tenant with `dtctl`. Your job is to *use* the pack, not to re-derive the solution.

## Workflow when asked to apply a pack

1. Open `packs/<pack>/README.md` and `GOTCHAS.md` first. Follow the numbered folders in order: `1-diagnose` -> `2-config` -> `3-validate` -> (`4-rollback` if needed).
2. Confirm the active tenant: `dtctl doctor` and `dtctl config get-contexts`. Show the context to the user and get explicit confirmation before any change.
3. Run the read-only diagnostics, then create `packs/<pack>/values.<customer>.yaml` from `values.example.yaml`. Show it to the user.
4. Render, then show the generated files and run `dtctl apply -f <file> --dry-run` for each. Remember: **dry-run validates the file locally only; the API can still reject it.**
5. Apply only after the user confirms, in the order printed by the renderer (rules first, SDv2 activation last).
6. Run the mandatory validation (`3-validate/validate.py`). Report spans AND Smartscape results.

## Hard rules

- Never run `dtctl apply` (without `--dry-run`), `dtctl delete` or any other mutation without explicit user confirmation for that action on that tenant.
- Never commit customer data: no customer names, real host names or prefixes, real host group names, tenant IDs/URLs, objectIds or tokens. Real values live only in git-ignored files (`values.*.yaml` except `values.example.yaml`, `customers/`, `out/`).
- Run `python3 _tools/check_leaks.py` before every commit.
- Do not edit the Kubernetes `condition` field of `builtin:service-detection-v2-for-oneagent`. The pack only touches `enableSDV2ForAnyWorkload` and `conditionForAnyWorkload`, always through read-modify-write.
- Do not re-investigate what `GOTCHAS.md` already answers. If you hit something new, add it to `GOTCHAS.md`.
