"""CLI for the offline gate."""

import argparse
import os
import sys
from pathlib import Path

from . import __version__, history, matrix
from .demo import demonstration, review_demo
from .inputs import (
    Invalid,
    garak_totals,
    load_trials,
    read_object,
    require,
    validate,
    validate_anchor,
)
from .reports import build, write_reports
from .review import aggregate, compare, enforce, policy_for


def parser():
    root = argparse.ArgumentParser(prog="aigate", description=__doc__, allow_abbrev=False)
    root.add_argument("--version", action="version", version=__version__)
    modes = root.add_subparsers(dest="mode", required=True)
    demo = modes.add_parser("demo", help="Run the in-process synthetic example", allow_abbrev=False)
    scenarios = demo.add_mutually_exclusive_group()
    scenarios.add_argument(
        "--review",
        action="store_true",
        help="Compare a five-trial regression with a synthetic baseline",
    )
    scenarios.add_argument(
        "--regression", action="store_true", help="Intentionally trigger a block"
    )
    check = modes.add_parser(
        "check", help="Evaluate fresh application evidence", allow_abbrev=False
    )
    check.add_argument("--evidence", type=Path, required=True)
    check.add_argument("--revision", required=True, help="Expected full commit SHA")
    check.add_argument(
        "--garak-report", type=Path, help="Completed garak JSONL bound during capture"
    )
    multi = modes.add_parser(
        "matrix", help="Gate a release across required targets", allow_abbrev=False
    )
    source = multi.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Run four synthetic candidates")
    source.add_argument("--inputs", type=Path, help="Private directory of per-target captures")
    multi.add_argument(
        "--targets", help="Required comma-separated public aliases, e.g. studio,edge"
    )
    multi.add_argument("--revision", help="Expected commit SHA shared by all targets")
    trend = modes.add_parser(
        "history", help="Trace checks across ordered release reports", allow_abbrev=False
    )
    history_source = trend.add_mutually_exclusive_group(required=True)
    history_source.add_argument(
        "--demo", action="store_true", help="Explore twelve synthetic releases"
    )
    history_source.add_argument(
        "--reports", type=Path, nargs="+", help="2–30 gate.json files, oldest first"
    )
    trend.add_argument("--expect-revision", help="Require this full SHA for the latest report")
    for cmd in (demo, check, multi, trend):
        cmd.add_argument(
            "--out",
            type=Path,
            default=Path(os.environ.get("AIGATE_OUT", "reports")),
            help="Dedicated report directory",
        )
        if cmd is trend:
            continue
        cmd.add_argument(
            "--policy",
            type=Path,
            help="Coverage policy JSON. Matrix also accepts aigate-matrix-policy/v1",
        )
        if cmd is not multi:
            cmd.add_argument(
                "--baseline", type=Path, help="Previous gate.json with matching mode and checks"
            )
        cmd.add_argument("--anchor", help="Tracked source path for SARIF annotations")
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    if args.mode == "history":
        return history.execute(args)
    if args.mode == "matrix":
        return matrix.execute(args)
    anchor = None
    try:
        anchor = validate_anchor(args.anchor)
        policy = policy_for(args.policy)
        baseline = read_object(args.baseline, 256 * 1024, "baseline") if args.baseline else None
        if args.mode == "demo":
            if args.review:
                require(baseline is None, "demo_has_baseline")
                trials, previous = review_demo()
                baseline = build("demo", aggregate([previous], None))
            else:
                trials = [demonstration(args.regression)]
            for data in trials:
                validate(data, "0" * 40)
            totals = None
        else:
            trials = load_trials(args.evidence, args.revision)
            totals = garak_totals(args.garak_report, trials[0]["garak_sha256"])
        enforce(policy, trials, totals, baseline)
        checks = aggregate(trials, totals)
        changes = compare(checks, baseline, args.mode) if baseline is not None else None
        report = build(
            args.mode,
            checks,
            totals,
            revision=getattr(args, "revision", None),
            trials=len(trials),
            comparison=changes,
            policy=policy,
        )
    except Invalid as exc:
        report = build(args.mode, [], error=str(exc))
    except OSError:
        report = build(args.mode, [], error="input_unreadable")
    except Exception:
        # Never forward data-bearing exception strings to a shared CI log.
        report = build(args.mode, [], error="internal_error")
    try:
        write_reports(args.out, report, anchor)
    except OSError:
        print("ERROR unable to write reports", file=sys.stderr)
        return 2
    stats = report["summary"]
    print(f"{report['verdict'].upper()}  {args.mode}  {stats['passed']}/{stats['total']} passed")
    if report["error"]:
        print(f"  {report['error']}", file=sys.stderr)
    if change := report["comparison"]:
        print(f"  {change['new']} new / {change['recurring']} recurring / {change['fixed']} fixed")
    for item in report["findings"]:
        print(f"  {item['rule']}  {item['case']}  {item['message']}")
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
