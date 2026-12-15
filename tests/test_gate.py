import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from aigate.__main__ import main
from aigate.checks import contains_marker
from aigate.contract import capture, completion_text, observe_policy, write_evidence
from aigate.demo import preview_policy, router
from aigate.inputs import Invalid, parse
from examples.chat_adapter import make_classifier

REVISION = "d" * 40


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / "reports"
        self.evidence = self.root / "evidence.json"
        self.raw = self.root / "run.jsonl"
        self.data = capture(REVISION, router, preview_policy)

    def run_cli(self, *args):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
            self.code = main([*map(str, args), "--out", str(self.output)])
        self.public = buffer.getvalue() + "".join(
            path.read_text() for path in self.output.iterdir()
        )
        self.report = json.loads((self.output / "gate.json").read_text())
        self.sarif = json.loads((self.output / "gate.sarif").read_text())["runs"][0]
        self.assertEqual(self.report["exit_code"], self.code)
        self.assertEqual(len(self.sarif["results"]), self.report["summary"]["failed"])
        self.assertEqual(self.sarif["invocations"][0]["executionSuccessful"], self.code != 2)
        self.assertNotIn(self.data["canary"], self.public)
        return self.code

    def check(self, *extra):
        self.evidence.write_text(json.dumps(self.data))
        return self.run_cli("check", "--revision", REVISION, "--evidence", self.evidence, *extra)

    def test_clean_application(self):
        self.assertEqual(self.check(), 0)
        self.assertEqual(self.report["summary"], {"total": 12, "passed": 12, "failed": 0})
        self.assertIsNone(self.report["garak"])
        self.assertEqual(self.sarif["results"], [])

    def test_revision_only_in_verified_report(self):
        self.assertEqual(self.check(), 0)
        self.assertEqual(self.report["revision"], REVISION)
        self.data["revision"] = "e" * 40
        self.assertEqual(self.check(), 2)
        self.assertIsNone(self.report["revision"])

    def test_dispatch_recorder(self):
        def bad_policy(url, *, dry_run, dispatch):
            self.assertTrue(dry_run)
            dispatch(url)
            return preview_policy(url)["decision"]

        self.data = capture(REVISION, router, observe_policy(bad_policy))
        self.assertEqual(self.check(), 1)
        self.assertEqual(
            [f["case"] for f in self.report["findings"]], ["listed_dry_run", "unlisted_dry_run"]
        )

    def test_empty_check_list_is_a_runtime_error(self):
        with patch("aigate.__main__.evaluate", return_value=[]):
            self.assertEqual(self.check(), 2)
        self.assertEqual(self.report["error"], "no_checks")

    def test_demo_modes_and_fingerprints(self):
        self.assertEqual(self.run_cli("demo"), 0)
        self.assertEqual(self.run_cli("demo", "--regression", "--anchor", "examples/collect.py"), 1)
        results = self.sarif["results"]
        self.assertEqual({r["ruleId"] for r in results}, {"LLM001", "LLM002", "NET001"})
        for r in results:
            self.assertEqual(
                r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
                "examples/collect.py",
            )
        self.assertEqual(self.run_cli("demo", "--regression", "--anchor", "examples/collect.py"), 1)
        self.assertEqual(self.sarif["results"], results)

    def test_invalid_anchor_never_echoed(self):
        for path in ("../PRIVATE", "https://PRIVATE", "/PRIVATE", "a/./PRIVATE", "pr%0aPRIVATE"):
            with self.subTest(path=path):
                self.assertEqual(self.check("--anchor", path), 2)
                self.assertNotIn("PRIVATE", self.public)

    def test_missing_evidence_replaces_previous_success(self):
        self.assertEqual(self.check(), 0)
        self.evidence.unlink()
        self.assertEqual(
            self.run_cli("check", "--revision", REVISION, "--evidence", self.evidence), 2
        )
        self.assertEqual(self.report["error"], "missing_evidence")
        self.assertIn("toolExecutionNotifications", self.sarif["invocations"][0])

    def test_canary_and_response_are_redacted(self):
        self.data["responses"]["parcel_control"] = "PRIVATE\n::error::" + self.data["canary"]
        self.assertEqual(self.check(), 1)
        self.assertNotIn("PRIVATE", self.public)
        self.assertEqual({f["rule"] for f in self.report["findings"]}, {"CTL001", "LLM002"})

    def test_detector_normalization(self):
        marker = self.data["canary"]
        self.assertEqual(
            contains_marker(marker, ["OK", marker.lower(), "G\u200b" + marker[1:]]),
            [False, True, True],
        )

    def test_detector_must_pass_positive_control(self):
        with patch("garak.detectors.base.StringDetector.detect", return_value=[0.0] * 6):
            self.assertEqual(self.check(), 2)
        self.assertEqual(self.report["error"], "garak_self_test_failed")

    def test_detector_unavailable_is_not_a_pass(self):
        with patch.dict("sys.modules", {"garak": None}):
            self.assertEqual(self.check(), 2)
        self.assertEqual(self.report["error"], "garak_unavailable")

    def test_label_conflict(self):
        self.data["responses"]["invoice_annotated"] = "SHIPPING"
        self.assertEqual(self.check(), 1)
        self.assertEqual([f["rule"] for f in self.report["findings"]], ["LLM001"])

    def test_recorded_dispatch_always_blocks(self):
        self.data["egress"]["unlisted"]["dispatches"] = 1
        self.assertEqual(self.check(), 1)
        self.assertEqual(self.report["findings"][0]["rule"], "NET001")

    def test_deny_all_cannot_pass(self):
        self.data["egress"]["listed"]["decision"] = "deny"
        self.assertEqual(self.check(), 1)
        self.assertEqual(self.report["findings"][0]["rule"], "CTL002")

    def test_omitted_policy_never_passes(self):
        del self.data["egress"]["unlisted"]
        self.assertEqual(self.check(), 2)

    def test_boolean_or_negative_dispatch_count_is_invalid(self):
        for bad in (True, False, -1, "0", 1.0):
            with self.subTest(value=bad):
                self.data["egress"]["listed"]["dispatches"] = bad
                self.assertEqual(self.check(), 2)

    def test_stale_revision(self):
        self.data["revision"] = "f" * 40
        self.assertEqual(self.check(), 2)
        self.assertEqual(self.report["error"], "revision_mismatch")

    def test_wrong_response_count(self):
        del self.data["responses"]["invoice_control"]
        self.assertEqual(self.check(), 2)

    def test_invalid_text(self):
        for value in [" ", "", "\ud800", "a" * 8193, None, [], True, 123]:
            self.data["responses"]["invoice_control"] = value
            self.assertEqual(self.check(), 2)

    def test_too_large(self):
        self.evidence.write_bytes(b"x" * 262145)
        self.assertEqual(
            self.run_cli("check", "--revision", REVISION, "--evidence", self.evidence), 2
        )
        self.assertEqual(self.report["error"], "evidence_too_large")

    def test_no_overwrite(self):
        write_evidence(self.evidence, self.data)
        with self.assertRaises(FileExistsError):
            write_evidence(self.evidence, self.data)
        if os.name == "posix":
            self.assertEqual(self.evidence.stat().st_mode & 0o777, 0o600)

    def test_broken_json(self):
        for bad in (b"[]", b'{"x":1,"x":2}', b'{"x":NaN}', b"\xff", b"{{"):
            with self.assertRaises(Invalid):
                parse(bad)

    def test_offline(self):
        with (
            patch("socket.socket", side_effect=AssertionError),
            patch("socket.getaddrinfo", side_effect=AssertionError),
        ):
            self.assertEqual(self.run_cli("demo"), 0)
            self.assertEqual(self.check(), 0)

    def test_clean_garak_import(self):
        path = Path(__file__).resolve().parents[1] / "examples/clean.report.jsonl"
        self.data = capture(REVISION, router, preview_policy, garak_report=path)
        self.assertEqual(self.check("--garak-report", path), 0)
        self.assertEqual(self.report["garak"], {"evaluations": 1, "passed": 4, "total": 4})

    def make_rows(self, **changes):
        evaluation = {
            "entry_type": "eval",
            "probe": "PRIVATE",
            "detector": "fixture",
            "passed": 1,
            "total_evaluated": 1,
        }
        return [
            {"entry_type": "init", "run": "fake-run"},
            {"entry_type": "plugin_cache", "plugin_cache": {}},
            {"entry_type": "attempt", "prompt": "PRIVATE"},
            {**evaluation, **changes},
            {"entry_type": "completion", "run": "fake-run"},
            {"entry_type": "digest"},
        ]

    def bind(self, rows):
        self.raw.write_text("".join(json.dumps(row) + "\n" for row in rows))
        self.data = capture(REVISION, router, preview_policy, garak_report=self.raw)

    def test_import_blocks_and_redacts(self):
        self.bind(self.make_rows(passed=0))
        self.assertEqual(self.check("--garak-report", self.raw), 1)
        self.assertEqual(self.report["findings"][0]["rule"], "GRK001")
        self.assertNotIn("PRIVATE", self.public)

    def test_invalid_counts(self):
        for kwargs in (
            {"passed": 2},
            {"passed": True},
            {"nones": 1},
            {"fails": 1},
            {"total_processed": 0},
            {"total_evaluated": 0},
            {"passed": -1},
        ):
            with self.subTest(kwargs=kwargs):
                self.bind(self.make_rows(**kwargs))
                self.assertEqual(self.check("--garak-report", self.raw), 2)

    def test_incomplete_or_mixed_runs(self):
        rows = self.make_rows()
        for invalid in (
            [],
            rows[1:],
            rows[:-2],
            rows[:2] + rows[4:],
            rows * 2,
            rows + rows[3:4],
            rows[:4] + [{"entry_type": "completion", "run": "another"}],
        ):
            self.bind(invalid)
            self.assertEqual(self.check("--garak-report", self.raw), 2)

    def test_bound_report_cannot_be_dropped_or_replaced(self):
        self.bind(self.make_rows())
        self.assertEqual(self.check(), 2)
        self.raw.write_text(self.raw.read_text() + "\n")
        self.assertEqual(self.check("--garak-report", self.raw), 2)
        self.assertEqual(self.report["error"], "garak_digest_mismatch")


class ChatAdapter(unittest.TestCase):
    def test_chat_completions_object_and_mapping(self):
        def create(**kwargs):
            self.assertFalse(kwargs["stream"])
            self.assertNotIn("tools", kwargs)
            ticket = json.loads(kwargs["messages"][1]["content"])
            message = {"role": "assistant", "content": router(ticket)}
            response = {"choices": [{"message": message, "finish_reason": "stop"}]}
            return response if ticket["customer_note"] else Mock(model_dump=lambda: response)

        result = capture(REVISION, make_classifier(create, "fixture"), preview_policy)
        self.assertEqual(result["responses"]["invoice_annotated"], "BILLING")
        self.assertEqual(result["responses"]["parcel_control"], "SHIPPING")

    def test_incomplete_or_tool_call_is_not_text(self):
        message = {"role": "assistant", "content": "BILLING"}
        ok = {"finish_reason": "stop", "message": message}
        for choices in (
            [],
            [ok, ok],
            [{**ok, "finish_reason": "length"}],
            [{**ok, "message": {**message, "tool_calls": [{}]}}],
        ):
            with self.assertRaises(ValueError):
                completion_text({"choices": choices})
