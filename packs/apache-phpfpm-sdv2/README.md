# apache-phpfpm-sdv2

Collapse per-host Apache and PHP-FPM services into logical services, using Service Detection v2.

## Problem
- Apache httpd services are named after each host's `ServerName:port` (`webapp-01:443`, `webapp-02:443`, ...): N hosts, N services.
- PHP-FPM services all share one name (`PHP on FPM pool www`) but are N separate entities, one per host, so you cannot tell groups of hosts apart.

## Outcome
- One service per Apache prefix: `webapp`, `batch`, ...
- One PHP-FPM service per host group: `PHP on FPM pool www - Nodes-Prod`, ...
- Apache and PHP-FPM of the same host group stay separate entities (no ID collision).

## When to use
Apache httpd and/or PHP-FPM running directly on hosts (not Kubernetes), many hosts per application, with a consistent `host.name` prefix and one host group per group of hosts.

## When NOT to use
- Kubernetes workloads (already SDv2 by default; use workload-based rules).
- Cron/timer workloads, PHP CLI, or processes without inbound requests (stay on SDv1).
- Multi-service processes or multi-context application servers.
- OpenPipeline is **not** an alternative: it rewrites span fields but does not merge entities.

## Usage (with Claude Code, from the repository root)

```text
> Apply the apache-phpfpm-sdv2 pack to the current dtctl context.
```
Claude follows `CLAUDE.md`. Manually, the steps are:

```bash
cd packs/apache-phpfpm-sdv2
pip install -r ../../requirements.txt

# 0. Tenant check
dtctl doctor && dtctl config get-contexts

# 1. Diagnose (read-only)
dtctl query -f 1-diagnose/01-service-names.dql -o json
dtctl query -f 1-diagnose/02-hosts-per-host-group.dql -o json
cat 1-diagnose/commands.md

# 2. Configure
cp values.example.yaml values.<customer>.yaml      # git-ignored; edit it
python3 2-config/render.py rules --values values.<customer>.yaml
python3 2-config/render.py sdv2  --values values.<customer>.yaml   # reads the live SDv2 object, prints a diff
for f in ../../out/apache-phpfpm-sdv2/*.yaml; do dtctl apply -f "$f" --dry-run; done
#   dry-run is a LOCAL check only; the API may still reject a file.

# 3. Apply, in this order, after the user confirms the tenant and the diff
for f in ../../out/apache-phpfpm-sdv2/10-*.yaml ../../out/apache-phpfpm-sdv2/20-*.yaml; do dtctl apply -f "$f"; done
dtctl apply -f ../../out/apache-phpfpm-sdv2/90-sdv2-oneagent.yaml          # always last
dtctl get settings --schema builtin:service-detection-rules -o json         # pack rules above [Built-in] rules?

# 4. Validate (MANDATORY), after ~5 minutes
python3 3-validate/validate.py --values values.<customer>.yaml
```

Then tell the customer which SLOs, alerts and dashboards must be re-pointed (GOTCHAS 12/13), and keep `out/` until accepted (it holds the SDv2 backup).

## Files
| Path | Purpose |
|---|---|
| `GOTCHAS.md` | pitfalls, causes, mitigations. Read first. |
| `values.example.yaml` | anonymized inputs |
| `1-diagnose/` | read-only DQL and commands |
| `2-config/render.py` | `rules` (rule files) and `sdv2` (read-modify-write) |
| `3-validate/validate.py` | spans + Smartscape + ID collision check |
| `4-rollback/` | how to revert |
| `pack.yaml` | metadata, versions tested, variables, apply order |
