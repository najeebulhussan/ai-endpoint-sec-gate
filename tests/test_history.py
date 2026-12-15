"""Release analysis must never convert missing evidence into a pass or disclose raw input."""

import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from aigate import history, matrix
from aigate.__main__ import main
from aigate.demo import demonstration
from aigate.inputs import Invalid
from aigate.review import DEFAULT_POLICY
from scripts import release_history as collector


def single(i, fail=False, garak=None):
    sample = demonstration()
    sample["revision"] = f"{i:040x}"
    if fail:
        sample["responses"]["parcel_annotated"] = "BILLING"
    return matrix.evaluate_one([sample], garak, None, DEFAULT_POLICY, sample["revision"])


def release(i, state="pass", alias="edge"):
    target = matrix.failure("missing_evidence") if state == "error" else single(i, state == "block")
    return matrix.rollup({alias: target, "cloud": single(i)}, f"{i:040x}", DEFAULT_POLICY, False)


def find(data, rule="LLM001", case="parcel_annotated", name="edge"):
    return next(
        c for c in data["checks"] if (c["target"], c["rule"], c["case"]) == (name, rule, case)
    )


class History(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "out"

    def invoke(self, *args):
        log = io.StringIO()
        with redirect_stdout(log), redirect_stderr(log):
            code = main(["history", *map(str, args), "--out", str(self.out)])
        self.assertEqual(
            {f.name for f in self.out.iterdir()},
            {"report.html", "history.json", "summary.md", "checks.csv"},
        )
        self.public = log.getvalue() + "".join(
            f.read_text(encoding="utf-8") for f in self.out.iterdir()
        )
        self.assertNotIn("GATE_", self.public)
        self.assertNotIn("SECRET", self.public)
        self.data = json.loads((self.out / "history.json").read_text())
        self.assertEqual(code, self.data["exit_code"])
        return code

    def save(self, item):
        path = self.root / (item["revision"] + ".json")
        path.write_text(json.dumps(item))
        return path

    def test_demo_reproduces_observations(self):
        self.assertEqual(self.invoke("--demo"), 1)
        self.assertEqual(
            self.data["summary"],
            dict(returned=2, new=1, persistent=1, fixed=1, clear=43, unknown=0, resumed=0),
        )
        self.assertEqual(len(self.data["releases"]), 12)
        self.assertEqual(len(self.data["checks"]), 48)
        with (self.out / "checks.csv").open() as f:
            self.assertEqual(len(list(csv.DictReader(f))), 576)
        self.assertIn("Synthetic example", self.public)

    def test_persistence_recovery_and_return(self):
        runs = [release(i, s) for i, s in enumerate(("pass", "block", "block", "pass", "block"), 1)]
        for n, state, streak in (
            (2, "new", 1),
            (3, "persistent", 2),
            (4, "fixed", 0),
            (5, "returned", 1),
        ):
            with self.subTest(n=n):
                data = history.analyze(runs[:n])
                row = find(data)
                self.assertEqual(data["exit_code"], int(n != 4))
                self.assertEqual((row["state"], row["streak"]), (state, streak))
                self.assertEqual(row["first_failed"], runs[1]["revision"])
        self.assertEqual(row["failed_releases"], 3)
        self.assertEqual(row["last_failed"], runs[4]["revision"])

    def test_error_is_a_gap_and_no_false_recovery(self):
        window = [release(1, "block"), release(2, "error")]
        window[1]["targets"]["edge"]["error"] = "SECRET"
        self.assertEqual(self.invoke("--reports", *map(self.save, window)), 2)
        self.assertEqual(self.data["summary"]["unknown"], 12)
        self.assertEqual(find(self.data)["points"][-1], None)
        resumed = history.analyze([*window, release(3)])
        self.assertEqual(find(resumed)["state"], "resumed")
        self.assertEqual(resumed["summary"]["fixed"], 0)

    def test_removed_target_does_not_look_fixed(self):
        data = history.analyze([release(1, "block"), release(2, alias="compact")])
        self.assertEqual(find(data)["state"], "unknown")
        self.assertEqual(data["summary"]["fixed"], 0)
        self.assertEqual(data["verdict"], "pass")

    def test_optional_import_is_one_observation(self):
        first = single(1, garak={"total": 8, "passed": 4, "evaluations": 2})
        data = history.analyze([first, single(2)])
        row = find(data, "GRK001", "import", "single")
        self.assertEqual(row["points"], [{"observations": 1, "failures": 1}, None])
        self.assertEqual(row["state"], "unknown")
        first["garak"]["passed"] = 8
        with self.assertRaises(Invalid):
            history.project(first)

    def test_untrusted_fields_are_not_forwarded(self):
        item = single(2, True)
        item["version"] = "SECRET"
        item["findings"][0]["message"] = "</script>SECRET"
        item["checks"][0]["html"] = "SECRET"
        self.assertEqual(
            self.invoke(
                "--reports",
                self.save(single(1)),
                self.save(item),
                "--expect-revision",
                item["revision"],
            ),
            1,
        )
        self.assertEqual(self.data["summary"]["new"], 1)

    def test_invalid_latest_overwrites_prior_output(self):
        a, b = map(self.save, (single(1), single(2)))
        self.assertEqual(self.invoke("--reports", a, b), 0)
        self.assertEqual(self.invoke("--reports", a, b, "--expect-revision", "SECRET"), 2)
        self.assertEqual(self.data["error"], "revision_mismatch")
        self.assertFalse(self.data["checks"])
        self.assertNotIn(f"{1:040x}", self.public)

    def test_reject_inconsistent_reports(self):
        for patch_data in (
            {"verdict": "block"},
            {"exit_code": False},
            {"revision": "SECRET"},
            {"checks": []},
            {"trials": True},
            {"mode": "demo"},
            {"summary": {"total": 12, "failed": False, "passed": 12}},
        ):
            with self.subTest(patch_data=patch_data), self.assertRaises(Invalid):
                history.project(single(1) | patch_data)

    def test_invalid_observation(self):
        for fields in (
            {"rule": "SECRET"},
            {"case": "SECRET"},
            {"observations": False},
            {"failures": True},
            {"status": "fail"},
            {"observations": 0},
            {"failed_trials": [1]},
            {"failed_trials": [True]},
        ):
            report = single(2)
            report["checks"][0].update(fields)
            with self.subTest(fields=fields), self.assertRaises(Invalid):
                history.project(report)
        report = single(2)
        report["checks"].append(report["checks"][0])
        with self.assertRaises(Invalid):
            history.project(report)

    def test_inconsistent_matrix(self):
        for fields in (
            {"verdict": "block"},
            {"target_counts": {}},
            {"revision": "b" * 40},
            {"targets": {"cloud,edge": single(1)}},
            {"mode": "matrix-demo"},
        ):
            with self.subTest(fields=fields), self.assertRaises(Invalid):
                history.project(release(1) | fields)

    def test_reject_mixed_duplicate_or_out_of_range(self):
        for bad in (
            [single(1)],
            [single(1), release(2)],
            [single(1), single(1)],
            [single(i) for i in range(31)],
        ):
            with self.assertRaises(Invalid):
                history.analyze(bad)
        self.assertEqual(len(history.analyze(single(i) for i in range(30))["releases"]), 30)

    def test_reject_unreadable_oversize_or_duplicate_keys(self):
        a = self.save(single(1))
        b = self.root / "SECRET"
        self.assertEqual(self.invoke("--reports", a, b), 2)
        for raw in (b"{", b'{"a":0,"a":1}', b"x" * (history.FILE_LIMIT + 1)):
            b.write_bytes(raw)
            self.assertEqual(self.invoke("--reports", a, b), 2)
        b.unlink()
        b.symlink_to(a)
        self.assertEqual(self.invoke("--reports", a, b), 2)
        self.assertEqual(self.data["error"], "symlink_input")

    @patch("scripts.release_history.gh")
    def test_main_window_is_sha_bound_and_stops_at_gap(self, gh):
        current = release(5)

        def remote(command, *args):
            if command == "list":
                return json.dumps(
                    [
                        {
                            "number": n,
                            "databaseId": n,
                            "status": "completed",
                            "headSha": f"{n:040x}",
                        }
                        for n in (2, 6, 5, 3, 4)
                    ]
                )
            self.assertIn("release-matrix", args)
            n = int(args[0])
            # One mismatched release terminates history even if earlier reports are valid.
            report = release(n if n != 3 else 9)
            (Path(args[-1]) / "gate.json").write_text(json.dumps(report))

        gh.side_effect = remote
        with redirect_stdout(io.StringIO()):
            data = collector.collect(self.save(current), 5, current["revision"])
        self.assertEqual(gh.call_count, 3)
        self.assertEqual([r["revision"] for r in data["releases"]], [f"{n:040x}" for n in (4, 5)])

    @patch("scripts.release_history.previous_runs", return_value=[])
    def test_no_previous_artifact(self, _):
        current = release(1)
        self.assertIsNone(collector.collect(self.save(current), 1, current["revision"]))
