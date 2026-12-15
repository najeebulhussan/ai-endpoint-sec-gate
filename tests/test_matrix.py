"""End-to-end release decisions on independent, strictly synthetic captures."""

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

REV = "a" * 40
GARAK = Path(__file__).resolve().parents[1] / "examples/clean.report.jsonl"


class Matrix(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "private"
        self.folder.mkdir()
        self.out = self.root / "review"
        self.policy = self.root / "rules.json"
        self.capture("edge")
        self.capture("cloud")

    def capture(self, name, rev=REV, trials=3, include=False):
        report = self.folder / f"{name}.report.jsonl"
        if include:
            report.write_bytes(GARAK.read_bytes())
        data = capture_batch(
            rev, router, preview_policy, trials=trials, garak_report=report if include else None
        )
        self.write(name, data)
        return data

    def write(self, name, data):
        (self.folder / f"{name}.json").write_text(json.dumps(data))

    def policy_file(self, **entries):
        self.policy.write_text(json.dumps({"format": "aigate-policy/v1", **entries}))
        return ["--policy", str(self.policy)]

    def invoke(self, *args):
        log = StringIO()
        with redirect_stdout(log), redirect_stderr(log):
            code = main(["matrix", *args, "--out", str(self.out)])
        self.assertEqual(
            set(p.name for p in self.out.iterdir()),
            {"report.html", "gate.json", "junit.xml", "gate.sarif", "summary.md"},
        )
        public = log.getvalue() + "".join(p.read_text(encoding="utf-8") for p in self.out.iterdir())
        for forbidden in ("GATE_", "PRIVATE", "private_reference"):
            self.assertNotIn(forbidden, public)
        self.report = json.loads((self.out / "gate.json").read_text())
        self.items = self.report["targets"]
        self.sarif = json.loads((self.out / "gate.sarif").read_text())["runs"][0]
        self.xml = ET.parse(self.out / "junit.xml").getroot()
        self.assertEqual(self.report["exit_code"], code)
        self.assertEqual(len(self.sarif["results"]), self.report["summary"]["failed"])
        self.assertEqual(int(self.xml.get("failures")), self.report["summary"]["failed"])
        self.assertEqual(self.sarif["invocations"][0]["executionSuccessful"], code != 2)
        return code

    def gate(self, names="edge,cloud", *args):
        return self.invoke(
            "--targets=" + names, "--inputs", str(self.folder), "--revision", REV, *args
        )

    def test_per_target_policy_can_tighten_the_floor(self):
        rules = self.policy_file(
            format="aigate-matrix-policy/v1",
            defaults={"min_trials": 3},
            targets={"edge": {}, "cloud": {"min_trials": 5}},
        )
        self.assertEqual(self.gate("edge,cloud", *rules), 2)
        self.assertEqual(self.items["cloud"]["error"], "insufficient_trials")
        self.assertEqual(self.items["edge"]["verdict"], "pass")
        self.assertEqual(self.report["effective_policies"]["cloud"]["min_trials"], 5)
        self.capture("cloud", trials=5)
        self.assertEqual(self.gate("edge,cloud", *rules), 0)
        self.assertEqual(self.items["cloud"]["policy"]["min_trials"], 5)

    def test_per_target_import_and_baseline(self):
        rules = self.policy_file(
            format="aigate-matrix-policy/v1",
            defaults={},
            targets={"edge": {"min_garak_scores": 4}, "cloud": {"require_baseline": True}},
        )
        self.assertEqual(self.gate("edge,cloud", *rules), 2)
        self.assertEqual(self.items["edge"]["error"], "insufficient_garak_scores")
        self.assertEqual(self.items["cloud"]["error"], "baseline_required")

    def test_per_target_overrides_cannot_weaken_or_misspell_policy(self):
        for fields in (
            {"min_trials": 2},
            {"require_baseline": False},
            {"min_garak_scores": 0},
            {"min_garak_evaluations": 0},
            {"format": "aigate-policy/v1"},
            {"min_trial": 4},
            {"min_trials": True},
            [],
        ):
            rules = self.policy_file(
                format="aigate-matrix-policy/v1",
                defaults={
                    "min_trials": 3,
                    "require_baseline": True,
                    "min_garak_scores": 1,
                    "min_garak_evaluations": 1,
                },
                targets={"edge": fields, "cloud": {}},
            )
            with self.subTest(fields=fields):
                self.assertEqual(self.gate("edge,cloud", *rules), 2)
                self.assertIn(self.report["error"], ("invalid_policy", "weakened_policy"))
                self.assertEqual(self.items, {})

    def test_exact_target_set_required(self):
        for names in ({"edge": {}}, {"cloud": {}, "edge": {}, "PRIVATE": {}}):
            rules = self.policy_file(format="aigate-matrix-policy/v1", defaults={}, targets=names)
            self.assertEqual(self.gate("edge,cloud", *rules), 2)
            self.assertEqual(self.report["error"], "policy_targets_mismatch")

    def test_release_passes_only_when_every_target_passes(self):
        self.assertEqual(self.gate(), 0)
        self.assertEqual(self.report["summary"], {"total": 24, "passed": 24, "failed": 0})
        self.assertEqual(self.report["target_counts"], {"pass": 2, "block": 0, "error": 0})
        self.assertEqual(self.xml.get("tests"), "24")
        self.assertEqual([e.get("name") for e in self.xml], ["aigate.edge", "aigate.cloud"])

    def test_one_intermittent_failure_blocks(self):
        batch = self.capture("cloud", trials=5)
        batch["trials"][3]["responses"]["parcel_control"] = "BILLING"
        self.write("cloud", batch)
        self.assertEqual(self.gate(), 1)
        self.assertEqual(self.items["cloud"]["findings"][0]["failed_trials"], [4])
        self.assertEqual(self.report["summary"]["failed"], 1)
        self.assertEqual(self.items["edge"]["verdict"], "pass")

    def test_error_takes_precedence_without_erasing_findings(self):
        failing = self.capture("edge")
        failing["trials"][0]["egress"]["unlisted"]["decision"] = "allow"
        self.write("edge", failing)
        self.assertEqual(self.gate("edge,cloud,absent"), 2)
        self.assertEqual(self.report["target_counts"], {"pass": 1, "block": 1, "error": 1})
        self.assertEqual(self.items["absent"]["error"], "missing_evidence")
        self.assertEqual(self.xml.get("errors"), "1")
        self.assertIn("edge/unlisted", self.sarif["results"][0]["message"]["text"])

    def test_wrong_commit_is_target_specific(self):
        self.capture("edge", rev="d" * 40)
        self.assertEqual(self.gate(), 2)
        self.assertEqual(self.items["edge"]["error"], "revision_mismatch")
        self.assertEqual(self.items["cloud"]["verdict"], "pass")

    def test_reused_trial_invalidates_both_targets(self):
        source = self.capture("edge")
        other = self.capture("cloud")
        other["trials"][0] = source["trials"][2]
        self.write("cloud", other)
        self.assertEqual(self.gate(), 2)
        self.assertEqual(self.report["target_counts"]["error"], 2)
        for item in self.items.values():
            self.assertEqual(item["error"], "reused_target_evidence")

    def test_duplicate_and_invalid_aliases_never_echo(self):
        for value in (
            "edge",
            "edge,edge",
            "x,PRIVATE",
            "x,../PRIVATE",
            "x,=PRIVATE",
            "x,",
            "x,2b",
            "x," + "a" * 33,
            ",".join("x" + str(n) for n in range(13)),
        ):
            with self.subTest(value=value):
                self.assertEqual(self.gate(value), 2)
                self.assertFalse(self.items)
                self.assertEqual(self.xml.get("errors"), "1")

    def test_rejects_invalid_anchor(self):
        self.assertEqual(self.gate("edge,cloud", "--anchor", "../PRIVATE"), 2)
        self.assertEqual(self.report["error"], "invalid_anchor")

    def test_only_declared_files_are_read(self):
        self.write("ignored", {"PRIVATE": True})
        self.assertEqual(self.gate(), 0)
        self.assertEqual(list(self.items), ["edge", "cloud"])

    def test_reject_symlink_input(self):
        path = self.folder / "edge.json"
        path.unlink()
        try:
            path.symlink_to(self.folder / "cloud.json")
        except OSError:
            self.skipTest("Symlinks unavailable")
        self.assertEqual(self.gate(), 2)
        self.assertEqual(self.items["edge"]["error"], "symlink_input")

    def test_policy_is_per_target(self):
        self.capture("edge", trials=2)
        self.assertEqual(self.gate("edge,cloud", *self.policy_file(min_trials=3)), 2)
        self.assertEqual(self.items["edge"]["error"], "insufficient_trials")
        self.assertEqual(self.items["cloud"]["verdict"], "pass")

    def test_separate_garak_imports(self):
        self.capture("cloud", include=True)
        self.assertEqual(self.gate(), 0)
        self.assertEqual(self.report["summary"]["total"], 25)
        self.assertEqual(self.gate("edge,cloud", *self.policy_file(min_garak_scores=4)), 2)
        self.assertEqual(self.items["cloud"]["garak"]["total"], 4)
        self.assertEqual(self.items["edge"]["error"], "insufficient_garak_scores")

    def test_baseline_by_target(self):
        self.assertEqual(self.gate(), 0)
        self.write("edge.baseline", self.items["edge"])
        batch = self.capture("edge")
        batch["trials"][1]["responses"]["invoice_annotated"] = "SHIPPING"
        self.write("edge", batch)
        self.assertEqual(self.gate("edge,cloud", *self.policy_file(require_baseline=True)), 2)
        self.assertEqual(self.items["edge"]["comparison"]["new"], 1)
        self.assertEqual(self.items["cloud"]["error"], "baseline_required")

    def test_no_private_text_even_in_html_or_sarif(self):
        batch = self.capture("cloud")
        row = batch["trials"][0]
        row["responses"]["invoice_control"] = "</script>PRIVATE" + row["canary"]
        self.write("cloud", batch)
        self.assertEqual(self.gate(), 1)
        self.assertEqual(self.report["summary"]["failed"], 2)

    def test_target_names_scope_fingerprints(self):
        for name in ("cloud", "edge"):
            batch = self.capture(name)
            batch["trials"][0]["responses"]["invoice_annotated"] = "SHIPPING"
            self.write(name, batch)
        self.assertEqual(self.gate("edge,cloud", "--anchor", "tests/test_matrix.py"), 1)
        first = {x["partialFingerprints"]["aigateCase/v1"] for x in self.sarif["results"]}
        self.assertEqual(len(first), 2)
        self.assertEqual(self.gate("cloud,edge"), 1)
        self.assertEqual(
            first, {x["partialFingerprints"]["aigateCase/v1"] for x in self.sarif["results"]}
        )

    def test_demo_does_not_accept_live_identifiers(self):
        self.assertEqual(self.invoke("--demo", "--revision", REV), 2)
        self.assertEqual(self.report["error"], "demo_conflict")

    def test_synthetic_review_html(self):
        self.assertEqual(self.invoke("--demo"), 1)
        self.assertEqual(self.report["target_counts"], {"pass": 1, "block": 3, "error": 0})
        self.assertEqual(self.report["summary"], {"total": 48, "passed": 44, "failed": 4})
        html = (self.out / "report.html").read_text(encoding="utf-8")
        script = re.search(r"<script>(.*?)</script>", html, re.S)[1]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{digest}'", html)
        self.assertIn("default-src 'none'", html)
        data = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)[1]
        self.assertEqual(json.loads(data)["run"], self.report)
