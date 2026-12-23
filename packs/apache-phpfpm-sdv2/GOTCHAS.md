# Gotchas

Every item below cost real time on the first customer run. Each has the symptom, the cause and
how the pack mitigates it. Read this before changing anything.

## 1. Rules have no effect until SDv2 is enabled for the workload
- **Symptom:** rules created, nothing changes. Apache service names stay `<ServerName>:<port>`.
- **Cause:** `builtin:service-detection-rules` only applies to workloads processed by Service Detection v2. Apache/PHP on plain hosts stay on SDv1 by default.
- **Mitigation:** `render.py sdv2` enables SDv2 for generic workloads. Apply it **last**, after the rules exist.

## 2. Wrong SDv2 field: `condition` is for Kubernetes
- **Symptom:** no effect on hosts; Kubernetes workloads unexpectedly restricted.
- **Cause:** `builtin:service-detection-v2-for-oneagent` has one condition per workload type: `condition` (Kubernetes; empty = always match), `conditionForFaaS`, `conditionForAnyWorkload` (generic workloads, default `false`). Generic workloads also need `enableSDV2ForAnyWorkload: true`.
- **Mitigation:** the script changes ONLY `enableSDV2ForAnyWorkload` and `conditionForAnyWorkload`. Never edit `condition`.

## 3. The SDv2 object must be read-modify-write
- **Symptom:** a static template would drop the Kubernetes/FaaS settings or lose the `objectId`.
- **Cause:** the object exists in every tenant (exactly one) and must keep its `objectId` and other fields.
- **Mitigation:** `render.py sdv2` reads the live object, modifies two fields, prints a diff, writes a backup, and refuses to overwrite a different existing any-workload condition without `--force`.

## 4. `dtctl apply --dry-run` is local validation only
- **Symptom:** dry-run says "validated successfully", the real apply is rejected by the API.
- **Mitigation:** treat dry-run as a syntax check. Expect API-side rejections (items 5, 6). A rejected apply creates nothing.

## 5. A constant service name is rejected on its own
- **Symptom:** `Rule must contain at least one attribute (in the "Service name template" or in the "Additional required attributes...") or constant value.`
- **Cause:** the rule needs at least one resource attribute.
- **Mitigation:** every rule lists an attribute in `additionalRequiredAttributes`. For Apache it is `dt.host_group.id`, constant for a prefix, so it does not split the service.

## 6. Span attributes are not valid in rule conditions
- **Symptom:** rejection, or a rule that never matches.
- **Cause:** conditions accept resource and custom attributes only. `http.server_name` (where `<ServerName>:<port>` comes from) is a span attribute.
- **Mitigation:** conditions use `host.name`, `dt.host_group.id`, `dt.process_group.detected_name`.

## 7. Service ID collision (the subtle one)
- **Symptom:** spans show the right `dt.service.name` for both Apache and PHP-FPM, but in the Services Explorer one of them is missing. Smartscape shows one entity whose name flips between the two.
- **Cause:** the entity ID is computed from the **values of the rule's attributes** (template placeholders + `additionalRequiredAttributes`), **not from the name**. Two rules using the same attributes for the same host group yield the same ID.
- **Mitigation:** the PHP-FPM rule adds `dt.process_group.detected_name` to `additionalRequiredAttributes`. `3-validate/validate.py` checks for collisions and is **mandatory**. Rule of thumb: services that must stay separate must differ in at least one rule attribute.

## 8. The Apache rule would swallow PHP-FPM
- **Symptom:** PHP-FPM spans on Apache hosts get the Apache service name once PHP-FPM joins SDv2.
- **Cause:** a rule on `host.name` alone matches every process on those hosts.
- **Mitigation:** the Apache rule also requires `dt.process_group.detected_name == "<Apache process group>"`.

## 9. Rule order: first match wins
- **Symptom:** a new rule is ignored.
- **Cause:** rules are evaluated in order, and the built-in fallback ("Process group detected name") matches almost everything.
- **Mitigation:** a rule created with `dtctl apply` lands at position 0 (observed). Verify with `dtctl get settings --schema builtin:service-detection-rules -o json` that the pack's rules are above every `[Built-in]` rule.

## 10. Prefix overlap
- **Symptom:** hosts of one prefix land in another prefix's service.
- **Mitigation:** the glob is always `<prefix>-*` (trailing hyphen), so `ws` does not match `wsx-01`. The renderer warns when one prefix hyphen-extends another (`ws` and `ws-batch`).

## 11. Wildcard vs explicit host groups
- **wildcard** (`*-Prod`): new host groups join SDv2 automatically and PHP-FPM is named correctly with no change. But Apache on a **new prefix without its own rule** falls back to the SDv2 default name.
- **explicit**: nothing changes unexpectedly, at the price of editing the list for each new host group.
- Pick wildcard only if the host group naming convention is strict and a new Apache prefix always comes with a new rule.

## 12. Service IDs change
- **Symptom:** SLOs, alerts, dashboards, automations pointing at old service IDs show no data.
- **Cause:** SDv1 -> SDv2 and grouping create new entities; history is not migrated. Old entities expire on their own.
- **Mitigation:** inventory dependents before applying and re-point them afterwards. Warn the customer.

## 13. Endpoint names change
- SDv2 derives endpoints from `http.route` or the URL path. Check endpoint-based alerts/SLOs.

## 14. Not suitable for workloads without inbound requests
- Cron/timer/thread-triggered workloads and PHP CLI scripts should stay on SDv1 (Dynatrace guidance). The pack scopes to the Apache and PHP-FPM process groups, which serve requests.

## 15. Propagation delay
- Allow ~3 to 5 minutes after the SDv2 apply before validating. No Apache restart was needed in the first run.

## 16. Tooling
- `dtctl` sessions (OAuth) expire; `invalid_grant` means run `dtctl auth login --context <ctx>`.
- `dtctl history` does not cover settings in 0.20.1: rely on the backup written by `render.py sdv2`.
- `--set` is documented for DQL/dashboard templates. This pack does not use it for settings; the renderer writes final files.
