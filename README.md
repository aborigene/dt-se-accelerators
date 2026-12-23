# dt-se-accelerators

Reusable, parameterized Dynatrace configuration packs for Solutions Engineers. A pack captures a
solution that was already built and validated once (the configuration, its pitfalls and its
validation queries) so the next SE applies it in minutes instead of re-deriving it with an LLM.

Works with Claude Code (it reads `CLAUDE.md`) or any LLM/terminal with [`dtctl`](https://github.com/dynatrace-oss/dtctl) access. Clone manually; there is no installer.

## Packs

| Pack | What it does | Status |
|---|---|---|
| [`apache-phpfpm-sdv2`](packs/apache-phpfpm-sdv2/README.md) | Groups per-host Apache and PHP-FPM services into logical services (Service Detection v2) | draft: 1 customer run |

## How to use a pack

1. Clone this repo; `pip install -r requirements.txt` (PyYAML only).
2. Authenticate `dtctl` against the **customer** tenant (`dtctl auth login --context <ctx>`) and confirm with `dtctl doctor`.
3. Open the pack's `README.md` and `GOTCHAS.md`.
4. Run the read-only diagnostics, copy `values.example.yaml` to `values.<customer>.yaml`, fill it.
5. Render, `--dry-run`, review, apply, validate (steps are in the pack README).
6. With Claude Code, just ask: *"Apply the `<pack>` pack to the current dtctl context"*.

## Safety rules

- Nothing mutates a tenant without an explicit confirmation of the tenant and of the generated files. Dry-run is the default posture and **only validates locally**.
- **No customer data in git.** Real values live in git-ignored files: `values.*.yaml` (except `values.example.yaml`), `customers/`, `out/`.
- Before every commit: `python3 _tools/check_leaks.py` (create a local, git-ignored `.leakwords` with customer terms, one per line).
- Every pack states the dtctl version it was tested with (`pack.yaml`). Anything marked "to confirm" is unverified.

## Repository layout

```
CLAUDE.md          instructions for LLMs using the repo
_tools/            check_leaks.py
packs/<pack>/      pack.yaml, README.md, GOTCHAS.md, values.example.yaml,
                   1-diagnose/ 2-config/ 3-validate/ 4-rollback/ tests/
```

See [CONTRIBUTING.md](CONTRIBUTING.md) to add or change a pack.
