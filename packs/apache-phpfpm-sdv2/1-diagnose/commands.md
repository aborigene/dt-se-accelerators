# Read-only commands: current configuration

Run these before rendering; they change nothing.

```bash
dtctl doctor                                   # context, token, connectivity
dtctl config get-contexts                      # confirm the target tenant with the user

# SDv2 opt-in object. Expect a list with exactly ONE element.
dtctl get settings --schema builtin:service-detection-v2-for-oneagent -o json

# Existing rules (the new ones go on top, above the built-ins) and splitting rules
dtctl get settings --schema builtin:service-detection-rules -o json
dtctl get settings --schema builtin:service-splitting-rules -o json
```

Look for:
- `enableSDV2ForAnyWorkload` already `true` with a non-default `conditionForAnyWorkload`:
  somebody configured it before; `render.py sdv2` refuses to overwrite it without `--force`.
- Custom rules already matching the same hosts (they would win or lose depending on order).
- Rule name clashes: `ruleName` must be unique per tenant.
