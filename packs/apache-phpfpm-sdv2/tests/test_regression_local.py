"""Local-only regression check. Skipped when no customer data is present.

For every customers/<name>/ directory (git-ignored) containing
    values.yaml        the pack values for that customer
    cfg-original/*.yaml  the settings files that were really applied before the pack existed
this checks that the pack renders the SAME semantics: for every rule the condition,
additionalRequiredAttributes and serviceNameTemplate; for SDv2 the conditionForAnyWorkload
and that only the two any-workload fields differ from the original live object.
Rule names, descriptions and objectIds are intentionally not compared.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK = HERE.parent
ROOT = PACK.parent.parent
sys.path.insert(0, str(PACK / "2-config"))
import render  # noqa: E402
import yaml  # noqa: E402


def rule_key(obj):
    r = obj["value"]["rule"]
    return (r["condition"], tuple(r["additionalRequiredAttributes"]), r["serviceNameTemplate"])


class Regression(unittest.TestCase):
    def test_customers(self):
        customers = sorted(p for p in (ROOT / "customers").glob("*/") if (p / "values.yaml").exists()) \
            if (ROOT / "customers").exists() else []
        if not customers:
            self.skipTest("no customers/*/values.yaml present")
        for c in customers:
            with self.subTest(customer_dir=c.name):
                values, _ = render.validate_values(render.load_values(c / "values.yaml"))
                originals = [yaml.safe_load(p.read_text()) for p in sorted((c / "cfg-original").glob("*.yaml"))]
                orig_rules = [o for o in originals if o["schemaId"] == render.RULES_SCHEMA]
                orig_sdv2 = [o for o in originals if o["schemaId"] == render.SDV2_SCHEMA]
                with tempfile.TemporaryDirectory() as d:
                    rendered = [yaml.safe_load(f.read_text()) for f in render.render_rules(values, Path(d))]
                    self.assertEqual(sorted(map(rule_key, rendered)), sorted(map(rule_key, orig_rules)))
                    self.assertEqual(len(orig_sdv2), 1)
                    # Use the original object with the any-workload fields removed as the "live" snapshot.
                    live = json.loads(json.dumps(orig_sdv2[0]))
                    for k in ("enableSDV2ForAnyWorkload", "conditionForAnyWorkload"):
                        live["value"].pop(k, None)
                    snap = Path(d) / "live.json"
                    snap.write_text(json.dumps([live]))
                    path, _ = render.render_sdv2(values, Path(d), from_file=snap)
                    new = yaml.safe_load(path.read_text())
                    self.assertEqual(new["value"], orig_sdv2[0]["value"])
                    self.assertEqual(new["objectId"], orig_sdv2[0]["objectId"])


if __name__ == "__main__":
    unittest.main()
