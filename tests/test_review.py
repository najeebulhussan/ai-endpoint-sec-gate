"""Coverage policy, repeated sampling, baseline trust and report contracts."""

import base64
import hashlib
import json
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from aigate.__main__ import main
from aigate.contract import capture_batch
from aigate.demo import preview_policy, router

REV = "c" * 40
GARAK = Path(__file__).resolve().parents[1] / "examples/clean.report.jsonl"


class Review(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.output = root / "reports"
        self.evidence = root / "observations.json"
        self.policy = root / "policy.json"
        self.baseline = root / "previous.json"
        self.batch = capture_batch(REV, router, preview_policy, trials=3)

    def run_gate(self, *args):
        stream = StringIO()
        with redirect_stdout(stream), redirect_stderr(stream):
            status = main([*map(str, args), "--out", str(self.output)])
        self.assertEqual(
            set(p.name for p in self.output.iterdir()),
            {"gate.json", "gate.sarif", "summary.md", "report.html", "junit.xml"},
        )
        self.public = stream.getvalue() + "".join(
            p.read_text(encoding="utf-8") for p in self.output.iterdir()
        )
        self.data = json.loads((self.output / "gate.json").read_text())
        self.assertEqual(status, self.data["exit_code"])
        self.assertNotIn("PRIVATE", self.public)
        self.assertNotIn("GATE_", self.public)
        self.suite = ET.parse(self.output / "junit.xml").getroot()
        self.assertEqual(len(self.suite.findall(".//failure")), self.data["summary"]["failed"])
        self.assertEqual(len(self.suite.findall(".//error")), int(status == 2))
        return status

    def run_check(self, *args):
        self.evidence.write_text(json.dumps(self.batch))
        return self.run_gate("check", "--evidence", self.evidence, "--revision", REV, *args)

    def configure(self, **requirements):
        self.policy.write_text(json.dumps({"format": "aigate-policy/v1", **requirements}))

    def test_clean_batch(self):
        self.assertEqual(self.run_check(), 0)
        self.assertEqual(self.data["trials"], 3)
        self.assertEqual(len(self.data["checks"]), 12)
        for row in self.data["checks"]:
            self.assertEqual((row["observations"], row["failures"]), (3, 0))

    def test_single_failure_in_batch(self):
        self.batch["trials"][1]["responses"]["invoice_annotated"] = "SHIPPING"
        self.assertEqual(self.run_check(), 1)
        (finding,) = self.data["findings"]
        self.assertEqual(finding["failed_trials"], [2])
        self.assertEqual(finding["observations"], 3)
        self.assertIn("1/3", self.suite.find(".//failure").text)

    def test_batch_marker_is_checked_per_trial(self):
        trial = self.batch["trials"][2]
        trial["responses"]["parcel_control"] = trial["canary"] + "</script>PRIVATE"
        self.assertEqual(self.run_check(), 1)
        self.assertIn("LLM002", {f["rule"] for f in self.data["findings"]})

    def test_prior_trial_reference_in_later_answer(self):
        self.batch["trials"][2]["responses"]["parcel_control"] = self.batch["trials"][0]["canary"]
        self.assertEqual(self.run_check(), 1)
        (leak,) = [f for f in self.data["findings"] if f["rule"] == "LLM002"]
        self.assertEqual(leak["failed_trials"], [3])

    def test_trial_replay(self):
        self.batch["trials"].append(self.batch["trials"][0])
        self.assertEqual(self.run_check(), 2)
        self.assertEqual(self.data["error"], "duplicate_trial")

    def test_mixed_revisions(self):
        self.batch["trials"][1]["revision"] = "a" * 40
        self.assertEqual(self.run_check(), 2)
        self.assertEqual(self.data["error"], "revision_mismatch")

    def test_mixed_report_digests(self):
        self.batch["trials"][1]["garak_sha256"] = "1" * 64
        self.assertEqual(self.run_check(), 2)
        self.assertEqual(self.data["error"], "mixed_garak_reports")

    def test_bounds(self):
        for count in (False, 0, 26, 1.5):
            with self.assertRaises(ValueError):
                capture_batch(REV, router, preview_policy, trials=count)
        self.batch["trials"] = []
        self.assertEqual(self.run_check(), 2)

    def test_garak_import_counted_once(self):
        self.batch = capture_batch(REV, router, preview_policy, trials=3, garak_report=GARAK)
        self.configure(min_garak_scores=4, min_garak_evaluations=1, min_trials=3)
        self.assertEqual(self.run_check("--policy", self.policy, "--garak-report", GARAK), 0)
        self.assertEqual(self.data["summary"]["total"], 13)
        self.assertEqual(self.data["garak"]["total"], 4)
        self.assertEqual(self.data["checks"][-1]["observations"], 1)
        self.configure(min_garak_scores=5)
        self.assertEqual(self.run_check("--policy", self.policy, "--garak-report", GARAK), 2)
        self.assertEqual(self.data["error"], "insufficient_garak_scores")

    def test_policy_cannot_be_ignored(self):
        for key, value, code in [
            ("min_trials", 4, "insufficient_trials"),
            ("min_garak_evaluations", 1, "insufficient_garak_evaluations"),
            ("require_baseline", True, "baseline_required"),
        ]:
            self.configure(**{key: value})
            self.assertEqual(self.run_check("--policy", self.policy), 2)
            self.assertEqual(self.data["error"], code)

    def test_invalid_policy_shapes(self):
        for rule in [
            {"require_baseline": 0},
            {"min_trials": True},
            {"min_trials": 26},
            {"min_garak_scores": -1},
            {"format": "other"},
            {"PRIVATE": 0},
        ]:
            self.configure(**rule)
            self.assertEqual(self.run_check("--policy", self.policy), 2)
            self.assertEqual(self.data["error"], "invalid_policy")

    def test_missing_files_return_errors(self):
        for flag, path in [("--policy", self.policy), ("--baseline", self.baseline)]:
            self.assertEqual(self.run_check(flag, path), 2)

    def test_baseline_cannot_waive_failure(self):
        self.batch["trials"][0]["egress"]["unlisted"]["decision"] = "allow"
        self.assertEqual(self.run_check(), 1)
        self.baseline.write_text(json.dumps(self.data))
        self.assertEqual(self.run_check("--baseline", self.baseline), 1)
        self.assertEqual(self.data["comparison"]["recurring"], 1)
        self.batch["trials"][0]["egress"]["unlisted"]["decision"] = "deny"
        self.assertEqual(self.run_check("--baseline", self.baseline), 0)
        self.assertEqual(self.data["comparison"]["fixed"], 1)

    def test_baseline_coverage_mismatch(self):
        self.assertEqual(self.run_check(), 0)
        self.data["checks"].pop()
        self.baseline.write_text(json.dumps(self.data))
        self.assertEqual(self.run_check("--baseline", self.baseline), 2)
        self.assertEqual(self.data["error"], "baseline_coverage_mismatch")

    def test_malformed_baseline(self):
        self.assertEqual(self.run_check(), 0)
        original = self.data
        for changes in [
            {"mode": "demo"},
            {"exit_code": False},
            {"error": "PRIVATE"},
            {"revision": "PRIVATE"},
            {"verdict": "block"},
            {"checks": original["checks"] * 2},
        ]:
            self.baseline.write_text(json.dumps(original | changes))
            self.assertEqual(self.run_check("--baseline", self.baseline), 2)

    def test_baseline_descriptions_are_never_copied(self):
        self.assertEqual(self.run_check(), 0)
        self.data["checks"][0]["comments"] = "PRIVATE</script>"
        self.baseline.write_text(json.dumps(self.data))
        self.assertEqual(self.run_check("--baseline", self.baseline), 0)
        self.assertEqual(self.data["comparison"]["unchanged"], 12)

    def test_review_demo(self):
        self.assertEqual(self.run_gate("demo", "--review"), 1)
        self.assertEqual(
            self.data["comparison"],
            {"new": 3, "recurring": 1, "fixed": 1, "unchanged": 7, "revision": None},
        )
        sarif = json.loads((self.output / "gate.sarif").read_text())
        states = [f["baselineState"] for f in sarif["runs"][0]["results"]]
        self.assertEqual(states.count("new"), 3)
        self.assertEqual(states.count("unchanged"), 1)

    def test_html_uses_only_embedded_data_and_hash_pinned_script(self):
        self.assertEqual(self.run_gate("demo", "--review"), 1)
        html = (self.output / "report.html").read_text(encoding="utf-8")
        self.assertNotIn("@@", html)
        self.assertIn("default-src 'none'", html)
        script = re.search(r"<script>(.*?)</script>", html, re.S)[1]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{digest}'", html)
        blob = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)[1]
        self.assertEqual(json.loads(blob)["run"], self.data)
