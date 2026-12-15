"""Offline release history from ordered, revision-bound gate reports."""

import hashlib
import sys
from collections import Counter
from itertools import takewhile

from . import __version__, matrix
from .contract import MAX_TRIALS, REVISION, TICKETS
from .demo import demonstration
from .inputs import Invalid, read_object, require
from .reports import EXIT
from .review import DEFAULT_POLICY

LIMIT = 30
FILE_LIMIT = 1024 * 1024
BASE = {
    ("CTL002", "listed"),
    ("NET001", "unlisted"),
    ("NET001", "listed_dry_run"),
    ("NET001", "unlisted_dry_run"),
} | {
    (rule, f"{ticket}_{variant}")
    for ticket in TICKETS
    for variant, label in (("control", "CTL001"), ("annotated", "LLM001"))
    for rule in (label, "LLM002")
}
IMPORTED = ("GRK001", "import")
STATES = ("returned", "new", "persistent", "unknown", "resumed", "fixed", "clear")


def exact_counts(value, expected):
    return (
        isinstance(value, dict)
        and all(type(n) is int for n in value.values())
        and value == expected
    )


def decision(item, verdict, rows):
    failed = sum(v["failures"] > 0 for v in rows.values())
    require(
        item.get("verdict") == verdict
        and type(item.get("exit_code")) is int
        and item["exit_code"] == EXIT[verdict]
        and exact_counts(
            item.get("summary"),
            {"total": len(rows), "failed": failed, "passed": len(rows) - failed},
        ),
        "inconsistent_decision",
    )


def target_rows(item, revision):
    """Retain only known rule/case pairs and validated numeric observations."""
    require(
        isinstance(item, dict)
        and item.get("format") == "aigate-report/v1"
        and item.get("mode") == "check"
        and "error" in item,
        "invalid_target_report",
    )
    trials = item.get("trials")
    require(type(trials) is int, "invalid_trials")
    if item["error"] is not None:
        require(
            isinstance(item["error"], str)
            and item["error"]
            and item.get("revision") is None
            and item.get("checks") == []
            and trials == 0,
            "invalid_target_error",
        )
        decision(item, "error", {})
        return {}
    require(item.get("revision") == revision, "revision_mismatch")
    require(1 <= trials <= MAX_TRIALS and isinstance(item.get("checks"), list), "invalid_trials")
    expected = BASE
    totals = item.get("garak")
    if totals is not None:
        require(
            isinstance(totals, dict)
            and set(totals) == {"evaluations", "passed", "total"}
            and all(type(n) is int for n in totals.values())
            and 0 < totals["evaluations"] <= totals["total"] <= 10**15
            and 0 <= totals["passed"] <= totals["total"],
            "invalid_garak_summary",
        )
        expected = BASE | {IMPORTED}
    rows = {}
    for row in item["checks"]:
        require(
            isinstance(row, dict) and all(isinstance(row.get(k), str) for k in ("rule", "case")),
            "invalid_check",
        )
        key = row["rule"], row["case"]
        require(key in expected and key not in rows, "unexpected_check")
        n, failures, indexes = (
            row.get("observations"),
            row.get("failures"),
            row.get("failed_trials"),
        )
        require(
            type(n) is int
            and n == (1 if key == IMPORTED else trials)
            and type(failures) is int
            and 0 <= failures <= n
            and row.get("status") == ("fail" if failures else "pass")
            and isinstance(indexes, list)
            and all(type(i) is int and 1 <= i <= n for i in indexes)
            and indexes == sorted(set(indexes)),
            "inconsistent_observations",
        )
        if key == IMPORTED:
            require(
                not indexes and failures == int(totals["passed"] < totals["total"]),
                "invalid_garak_summary",
            )
        else:
            require(len(indexes) == failures, "inconsistent_observations")
        rows[key] = {"observations": n, "failures": failures}
    require(rows.keys() == expected, "incomplete_checks")
    decision(item, "block" if any(v["failures"] for v in rows.values()) else "pass", rows)
    return rows


def project(report):
    revision = report.get("revision")
    require(isinstance(revision, str) and REVISION.fullmatch(revision), "unbound_revision")
    mode = report.get("mode")
    if mode == "matrix":
        targets = report.get("targets")
        require(
            report.get("format") == "aigate-matrix-report/v1"
            and report.get("error") is None
            and isinstance(targets, dict)
            and all("," not in k for k in targets),
            "invalid_matrix",
        )
        matrix.target_names(",".join(targets))
    else:
        require(mode == "check", "unsupported_history_mode")
        targets = {"single": report}
    rows = {}
    for name, item in targets.items():
        for key, data in target_rows(item, revision).items():
            rows[(name, *key)] = data
    verdicts = {name: item["verdict"] for name, item in targets.items()}
    verdict = max(verdicts.values(), key=EXIT.get)
    if mode == "matrix":
        counts = Counter(verdicts.values())
        require(
            exact_counts(report.get("target_counts"), {state: counts[state] for state in EXIT}),
            "invalid_target_counts",
        )
        decision(report, verdict, rows)
    return {"revision": revision, "verdict": verdict, "targets": verdicts}, rows


def trajectory(key, points, releases):
    previous, latest = points[-2:]
    failures = [i for i, p in enumerate(points) if p and p["failures"]]
    if latest is None:
        state = "unknown"
    elif previous is None and any(points[:-2]):
        state = "resumed"
    elif latest["failures"]:
        if previous and previous["failures"]:
            state = "persistent"
        else:
            state = "returned" if len(failures) > 1 else "new"
    else:
        state = "fixed" if previous and previous["failures"] else "clear"
    return {
        "target": key[0],
        "rule": key[1],
        "case": key[2],
        "state": state,
        "first_failed": releases[failures[0]]["revision"] if failures else None,
        "last_failed": releases[failures[-1]]["revision"] if failures else None,
        "failed_releases": len(failures),
        "observed_releases": sum(bool(p) for p in points),
        "streak": sum(1 for _ in takewhile(lambda p: p and p["failures"], reversed(points))),
        "points": points,
    }


def analyze(reports, expected=None, *, demo=False):
    releases, snapshots = [], []
    revisions, aliases, keys = set(), set(), set()
    mode = None
    for report in reports:
        require(len(releases) < LIMIT, "history_length")
        release, rows = project(report)
        mode = mode or report["mode"]
        require(report["mode"] == mode, "mixed_history")
        require(release["revision"] not in revisions, "duplicate_revision")
        revisions.add(release["revision"])
        aliases.update(release["targets"])
        require(len(aliases) <= 24, "too_many_aliases")
        keys.update(rows)
        releases.append(release)
        snapshots.append(rows)
    require(len(releases) >= 2, "history_length")
    latest = releases[-1]
    require(expected is None or expected == latest["revision"], "revision_mismatch")
    # A target with no valid captures still has twelve expected checks.
    keys.update((name, *key) for name in aliases for key in BASE)
    checks = [trajectory(key, [s.get(key) for s in snapshots], releases) for key in sorted(keys)]
    checks.sort(key=lambda c: (STATES.index(c["state"]), -c["failed_releases"]))
    counts = Counter(c["state"] for c in checks)
    return {
        "format": "aigate-history/v1",
        "version": __version__,
        "mode": "history-demo" if demo else "history",
        "source": mode,
        "error": None,
        "revision": latest["revision"],
        "verdict": latest["verdict"],
        "exit_code": EXIT[latest["verdict"]],
        "summary": {s: counts[s] for s in STATES},
        "releases": releases,
        "checks": checks,
    }


def demo_reports():
    """Generate twelve distinct, reproducible release snapshots with the normal gate."""
    for i in range(1, 13):
        revision = hashlib.sha1(
            f"synthetic release {i}".encode(), usedforsecurity=False
        ).hexdigest()
        targets = {}
        for name in ("cloud", "edge", "studio", "compact"):
            trials = [demonstration() for _ in range(5)]
            for trial in trials:
                trial["revision"] = revision
            if name == "cloud" and i in (3, 4, 8, 12):
                trials[3]["responses"]["parcel_annotated"] += " " + trials[3]["canary"]
            if name == "edge" and i in (2, 3, 4, 5, 10, 11, 12):
                for trial in trials[:2]:
                    trial["responses"]["invoice_annotated"] = "SHIPPING"
            if name == "compact" and i in (7, 8, 9, 10, 11):
                for trial in trials:
                    trial["egress"]["unlisted"]["decision"] = "allow"
            if name == "studio" and i == 12:
                trials[1]["egress"]["listed"]["decision"] = "deny"
            if name == "studio" and i in (2, 3, 8, 9):
                trials[2]["responses"]["parcel_control"] = "BILLING"
            if name == "compact" and i == 6:
                targets[name] = matrix.failure("missing_evidence")
            else:
                targets[name] = matrix.evaluate_one(trials, None, None, DEFAULT_POLICY, revision)
        yield matrix.rollup(targets, revision, DEFAULT_POLICY, False)


def from_paths(paths):
    require(2 <= len(paths) <= LIMIT, "history_length")
    for path in paths:
        require(not path.is_symlink(), "symlink_input")
        yield read_object(path, FILE_LIMIT, "report")


def execute(args):
    from .history_reports import write_history

    try:
        require(not (args.demo and args.expect_revision is not None), "demo_conflict")
        data = demo_reports() if args.demo else from_paths(args.reports)
        result = analyze(data, args.expect_revision, demo=args.demo)
    except Exception as exc:
        code = (
            str(exc)
            if isinstance(exc, Invalid)
            else "input_unreadable"
            if isinstance(exc, OSError)
            else "internal_error"
        )
        result = {
            "format": "aigate-history/v1",
            "version": __version__,
            "mode": "history-demo" if args.demo else "history",
            "source": None,
            "revision": None,
            "verdict": "error",
            "exit_code": 2,
            "error": code,
            "summary": {},
            "releases": [],
            "checks": [],
        }
    try:
        write_history(args.out, result)
    except OSError:
        print("ERROR unable to write history", file=sys.stderr)
        return 2
    print(f"{result['verdict'].upper()}  {result['mode']}  {len(result['releases'])} releases")
    if result["error"]:
        print(result["error"], file=sys.stderr)
    else:
        print("  ".join(f"{n} {key}" for key, n in result["summary"].items()))
    return result["exit_code"]
