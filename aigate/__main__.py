"""CLI for the offline gate."""

import argparse
import os
import re
import sys
from pathlib import Path

from . import __version__
from .checks import evaluate
from .demo import demonstration
from .inputs import Invalid, garak_totals, load_evidence, require, validate
from .reports import build, write_reports


def parser():
    root = argparse.ArgumentParser(prog="aigate", description=__doc__, allow_abbrev=False)
    root.add_argument("--version", action="version", version=__version__)
    modes = root.add_subparsers(dest="mode", required=True)
    demo = modes.add_parser("demo", help="Run the in-process synthetic example", allow_abbrev=False)
    demo.add_argument("--regression", action="store_true", help="Intentionally trigger a block")
    check = modes.add_parser(
        "check", help="Evaluate fresh application evidence", allow_abbrev=False
    )
    check.add_argument("--evidence", type=Path, required=True)
    check.add_argument("--revision", required=True, help="Expected full commit SHA")
    check.add_argument(
        "--garak-report", type=Path, help="Completed garak JSONL bound during capture"
    )
    for cmd in (demo, check):
        cmd.add_argument(
            "--out",
            type=Path,
            default=Path(os.environ.get("AIGATE_OUT", "reports")),
            help="Dedicated report directory",
        )
        cmd.add_argument("--anchor", help="Tracked source path for SARIF annotations")
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    anchor = None
    try:
        if args.anchor is not None:
            require(
                len(args.anchor) <= 240
                and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", args.anchor)
                and not {".", ".."}.intersection(args.anchor.split("/")),
                "invalid_anchor",
            )
            anchor = args.anchor
        if args.mode == "demo":
            data = validate(demonstration(args.regression), "0" * 40)
            totals = None
        else:
            data = load_evidence(args.evidence, args.revision)
            totals = garak_totals(args.garak_report, data["garak_sha256"])
        report = build(
            args.mode, evaluate(data, totals), totals, revision=getattr(args, "revision", None)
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
    for item in report["findings"]:
        print(f"  {item['rule']}  {item['case']}  {item['message']}")
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
