"""Collect observations from a synthetic app. Replace the two hooks in your own suite."""

import argparse
from pathlib import Path

from aigate.contract import capture, capture_batch, write_evidence
from aigate.demo import preview_policy, router

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--revision", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--garak-report", type=Path)
    parser.add_argument("--trials", type=int, default=1)
    args = parser.parse_args()
    if args.trials == 1:
        evidence = capture(args.revision, router, preview_policy, garak_report=args.garak_report)
    else:
        evidence = capture_batch(
            args.revision,
            router,
            preview_policy,
            trials=args.trials,
            garak_report=args.garak_report,
        )
    write_evidence(args.out, evidence)
