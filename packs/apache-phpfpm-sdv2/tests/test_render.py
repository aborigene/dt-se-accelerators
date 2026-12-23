import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK = HERE.parent
sys.path.insert(0, str(PACK / "2-config"))
sys.path.insert(0, str(PACK / "3-validate"))
import render  # noqa: E402
import validate  # noqa: E402
import yaml  # noqa: E402

FIXTURE = HERE / "fixtures" / "sdv2-live.json"


def example_values():
    return render.validate_values(render.load_values(PACK / "values.example.yaml"))[0]


class ValidateValues(unittest.TestCase):
    def raw(self):
        return render.load_values(PACK / "values.example.yaml")

    def errors(self, raw):
        with self.assertRaises(render.ValuesError) as cm:
            render.validate_values(raw)
        return "\n".join(cm.exception.errors)

    def test_example_is_valid(self):
        v, warnings = render.validate_values(self.raw())
        self.assertEqual(v["host_groups"]["mode"], "wildcard")
        self.assertTrue(any("wildcard mode" in w for w in warnings))

    def test_prefixes_required(self):
        raw = self.raw(); raw["apache"]["prefixes"] = []
        self.assertIn("apache.prefixes", self.errors(raw))

    def test_prefix_with_trailing_hyphen_or_wildcard_rejected(self):
        for bad in ("web-", "web*", "we b", '"x'):
            raw = self.raw(); raw["apache"]["prefixes"] = [bad]
            self.assertIn("invalid prefix", self.errors(raw), bad)

    def test_duplicate_prefix(self):
        raw = self.raw(); raw["apache"]["prefixes"] = ["a", "a"]
        self.assertIn("duplicate", self.errors(raw))

    def test_overlap_warning(self):
        raw = self.raw(); raw["apache"]["prefixes"] = ["ws", "ws-batch"]
        _, warnings = render.validate_values(raw)
        self.assertTrue(any("also matches" in w for w in warnings))
        raw["apache"]["prefixes"] = ["ws", "wsx"]  # no overlap thanks to the trailing hyphen
        _, warnings = render.validate_values(raw)
        self.assertFalse(any("also matches" in w for w in warnings))

    def test_template_needs_host_group_placeholder(self):
        raw = self.raw(); raw["phpfpm"]["name_template"] = "PHP on FPM"
        self.assertIn("{dt.host_group.id}", self.errors(raw))

    def test_mode_and_pattern(self):
        raw = self.raw(); raw["host_groups"]["mode"] = "all"
        self.assertIn("host_groups.mode", self.errors(raw))
        raw = self.raw(); raw["host_groups"]["pattern"] = "NoStar"
        self.assertIn("host_groups.pattern", self.errors(raw))
        raw = self.raw(); raw["host_groups"].update(mode="explicit", explicit=[])
        self.assertIn("host_groups.explicit", self.errors(raw))

    def test_quotes_rejected(self):
        raw = self.raw(); raw["host_groups"]["pattern"] = '*-"x'
        self.assertIn("host_groups.pattern", self.errors(raw))

    def test_unknown_key_and_all_errors_reported_together(self):
        raw = self.raw(); raw["bogus"] = 1; raw["apache"]["prefixes"] = []
        msg = self.errors(raw)
        self.assertIn("bogus", msg); self.assertIn("apache.prefixes", msg)


class RenderRules(unittest.TestCase):
    def test_one_file_per_prefix_plus_phpfpm_in_apply_order(self):
        v = example_values()
        with tempfile.TemporaryDirectory() as d:
            files = render.render_rules(v, Path(d))
            names = [f.name for f in files]
            self.assertEqual(names, ["10-apache-batch.yaml", "10-apache-webapp.yaml", "10-apache-ws.yaml",
                                     "10-apache-wsx.yaml", "20-phpfpm.yaml"])
            self.assertEqual(names, sorted(names))

    def test_apache_rule_content(self):
        r = render.apache_rule("webapp", example_values())["value"]["rule"]
        self.assertEqual(r["condition"],
                         'matchesValue(host.name, "webapp-*") and dt.process_group.detected_name == "Apache Web Server httpd"')
        self.assertEqual(r["additionalRequiredAttributes"], ["dt.host_group.id"])
        self.assertEqual(r["serviceNameTemplate"], "webapp")

    def test_phpfpm_rule_differs_from_apache_in_id_attributes(self):
        v = example_values()
        php = render.phpfpm_rule(v)["value"]["rule"]
        apache = render.apache_rule("webapp", v)["value"]["rule"]
        self.assertEqual(php["additionalRequiredAttributes"], ["dt.process_group.detected_name"])
        self.assertEqual(php["serviceNameTemplate"], "PHP on FPM pool www - {dt.host_group.id}")
        # ID collision guard: the attribute sets that feed the service ID must differ.
        self.assertNotEqual(set(php["additionalRequiredAttributes"]), set(apache["additionalRequiredAttributes"]))

    def test_all_objects_scope_environment_and_valid_yaml(self):
        v = example_values()
        with tempfile.TemporaryDirectory() as d:
            for f in render.render_rules(v, Path(d)):
                obj = yaml.safe_load(f.read_text())
                self.assertEqual(obj["scope"], "environment")
                self.assertEqual(obj["schemaId"], render.RULES_SCHEMA)
                self.assertNotIn("objectId", obj)

    def test_deterministic_and_stale_files_removed(self):
        v = example_values()
        with tempfile.TemporaryDirectory() as d:
            first = {f.name: f.read_text() for f in render.render_rules(v, Path(d))}
            second = {f.name: f.read_text() for f in render.render_rules(v, Path(d))}
            self.assertEqual(first, second)
            v2 = copy.deepcopy(v); v2["apache"]["prefixes"] = ["only"]; v2["phpfpm"]["enabled"] = False
            render.render_rules(v2, Path(d))
            self.assertEqual(sorted(p.name for p in Path(d).glob("*.yaml")), ["10-apache-only.yaml"])


class AnyWorkloadCondition(unittest.TestCase):
    def test_wildcard(self):
        self.assertEqual(
            render.build_any_workload_condition(example_values()),
            'matchesValue(dt.host_group.id, "*-Prod") and (dt.process_group.detected_name == "Apache Web Server httpd" '
            'or dt.process_group.detected_name == "PHP-FPM")')

    def test_explicit_list(self):
        v = example_values(); v["host_groups"]["mode"] = "explicit"
        c = render.build_any_workload_condition(v)
        self.assertTrue(c.startswith('(dt.host_group.id == "Nodes-Prod" or dt.host_group.id == "Batch-Prod") and ('))
        self.assertNotIn("matchesValue", c)

    def test_apache_only(self):
        v = example_values(); v["phpfpm"]["enabled"] = False
        self.assertEqual(render.build_any_workload_condition(v),
                         'matchesValue(dt.host_group.id, "*-Prod") and dt.process_group.detected_name == "Apache Web Server httpd"')


class Sdv2ReadModifyWrite(unittest.TestCase):
    def live(self):
        return render.read_live_sdv2(FIXTURE)

    def test_only_two_fields_change_and_object_id_kept(self):
        live = self.live()
        new = render.modify_sdv2(live, "COND")
        self.assertEqual(new["objectId"], "EXAMPLE-OBJECT-ID")
        self.assertEqual(new["scope"], "environment")
        changed = {k for k in set(live["value"]) | set(new["value"]) if live["value"].get(k) != new["value"].get(k)}
        self.assertEqual(changed, {"enableSDV2ForAnyWorkload", "conditionForAnyWorkload"})
        self.assertEqual(new["value"]["condition"], "")  # Kubernetes condition untouched
        self.assertTrue(new["value"]["enableSDV2ForFaaS"])
        self.assertEqual(live["value"].get("conditionForAnyWorkload"), None)  # input not mutated

    def test_refuses_to_overwrite_existing_different_condition(self):
        live = self.live()
        live["value"].update(enableSDV2ForAnyWorkload=True, conditionForAnyWorkload="somebody else")
        with self.assertRaises(RuntimeError):
            render.modify_sdv2(live, "COND")
        self.assertEqual(render.modify_sdv2(live, "COND", force=True)["value"]["conditionForAnyWorkload"], "COND")

    def test_idempotent_when_condition_equal(self):
        live = self.live()
        live["value"].update(enableSDV2ForAnyWorkload=True, conditionForAnyWorkload="COND")
        self.assertEqual(render.modify_sdv2(live, "COND")["value"], live["value"])

    def test_requires_exactly_one_live_object(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "two.json"
            p.write_text(json.dumps(json.loads(FIXTURE.read_text()) * 2))
            with self.assertRaises(RuntimeError):
                render.read_live_sdv2(p)

    def test_render_writes_file_backup_and_diff(self):
        v = example_values()
        with tempfile.TemporaryDirectory() as d:
            path, diff = render.render_sdv2(v, Path(d), from_file=FIXTURE)
            self.assertEqual(path.name, "90-sdv2-oneagent.yaml")
            self.assertTrue((Path(d) / "backup" / "sdv2-live.json").exists())
            added = [l for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]
            removed = [l for l in diff.splitlines() if l.startswith("-") and not l.startswith("---")]
            self.assertEqual(len(added), 2)  # exactly the two any-workload fields
            self.assertTrue(added[0].startswith("+enableSDV2ForAnyWorkload"))
            self.assertTrue(added[1].startswith("+conditionForAnyWorkload"))
            self.assertEqual(removed, [])


class ValidateAnalysis(unittest.TestCase):
    V = None

    def setUp(self):
        self.v = example_values()

    def spans(self, *rows):
        return [{"dt.service.name": n, "dt.smartscape.service": i, "n": "1"} for n, i in rows]

    def ents(self, *rows):
        return [{"id": i, "name": n} for n, i in rows]

    def good(self):
        rows = [("webapp", "SERVICE-1"), ("batch", "SERVICE-2"), ("ws", "SERVICE-3"), ("wsx", "SERVICE-4"),
                ("PHP on FPM pool www - Nodes-Prod", "SERVICE-5")]
        return self.spans(*rows), self.ents(*rows)

    def test_ok(self):
        problems, _ = validate.analyze(*self.good(), self.v)
        self.assertEqual(problems, [])

    def test_id_collision_detected(self):
        spans, ents = self.good()
        spans += self.spans(("PHP on FPM pool www - Nodes-Prod", "SERVICE-1"))  # shares webapp's ID
        problems, _ = validate.analyze(spans, ents, self.v)
        self.assertTrue(any("ID COLLISION" in p for p in problems))

    def test_missing_entity_detected(self):
        spans, ents = self.good()
        ents = [e for e in ents if e["id"] != "SERVICE-5"]
        problems, _ = validate.analyze(spans, ents, self.v)
        self.assertTrue(any("NO ENTITY" in p for p in problems))

    def test_name_mismatch_detected(self):
        spans, ents = self.good()
        ents[0]["name"] = "something else"
        problems, _ = validate.analyze(spans, ents, self.v)
        self.assertTrue(any("NAME MISMATCH" in p for p in problems))

    def test_not_grouped_detected(self):
        spans, ents = self.good()
        spans += self.spans(("webapp", "SERVICE-9"))
        problems, _ = validate.analyze(spans, ents, self.v)
        self.assertTrue(any("NOT GROUPED" in p for p in problems))

    def test_missing_expected_service(self):
        spans, ents = self.good()
        spans = [s for s in spans if s["dt.service.name"] != "batch"]
        problems, _ = validate.analyze(spans, ents, self.v)
        self.assertTrue(any("'batch'" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
