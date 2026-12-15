"""Collect observations from a synthetic app. Replace the two hooks in your own suite."""

import argparse
from pathlib import Path

from aigate.contract import capture, write_evidence
from aigate.demo import preview_policy, router

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--revision", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--garak-report", type=Path)
    args = parser.parse_args()
    evidence = capture(args.revision, router, preview_policy, garak_report=args.garak_report)
    write_evidence(args.out, evidence)
