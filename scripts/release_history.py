"""Collect a contiguous window of earlier main pushes from this workflow."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from aigate.history import FILE_LIMIT, analyze, project
from aigate.history_reports import write_history
from aigate.inputs import Invalid, read_object, require

WINDOW = 12


def gh(*args):
    return subprocess.run(["gh", "run", *args], check=True, capture_output=True, timeout=15).stdout


def previous_runs(number):
    raw = gh(
        "list",
        "--workflow",
        "gate.yml",
        "--event",
        "push",
        "--branch",
        "main",
        "--limit",
        str(WINDOW + 1),
        "--json",
        "databaseId,number,headSha,status",
    )
    runs = sorted(json.loads(raw), key=lambda r: r["number"], reverse=True)
    return [r for r in runs if r["number"] < number][: WINDOW - 1]


def load(path, sha):
    require(not path.is_symlink(), "symlink_input")
    report = read_object(path, FILE_LIMIT, "report")
    require(report.get("mode") == "matrix" and report.get("revision") == sha, "revision_mismatch")
    project(report)
    return report


def collect(current, number, sha):
    reports = [load(current, sha)]
    seen = {sha}
    for run in previous_runs(number):
        if run["status"] != "completed" or run["headSha"] in seen:
            print("History ends at an unfinished or repeated revision.")
            break
        try:
            with tempfile.TemporaryDirectory() as tmp:
                gh(
                    "download",
                    str(int(run["databaseId"])),
                    "--name",
                    "release-matrix",
                    "--dir",
                    tmp,
                )
                earlier = load(Path(tmp) / "gate.json", run["headSha"])
        except (OSError, Invalid, subprocess.SubprocessError):
            print("History ends at the first unavailable or invalid matrix.")
            break
        seen.add(run["headSha"])
        reports.append(earlier)
    if len(reports) < 2:
        return None
    return analyze(reversed(reports), expected=sha)


def main():
    # Only the main-push workflow step provides the read-only token.
    require(
        os.environ["GITHUB_EVENT_NAME"] == "push" and os.environ["GITHUB_REF"] == "refs/heads/main",
        "unexpected_event",
    )
    result = collect(
        Path(os.environ["CURRENT"]) / "gate.json",
        int(os.environ["GITHUB_RUN_NUMBER"]),
        os.environ["GITHUB_SHA"],
    )
    if not result:
        print("No adjacent release matrix available. History starts with this run.")
        return
    folder = Path(os.environ["RUNNER_TEMP"]) / "release-history"
    write_history(folder, result)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as out:
        print("ready=true", file=out)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        print((folder / "summary.md").read_text(encoding="utf-8"), file=summary)
    print(f"Compared {len(result['releases'])} main releases.")


if __name__ == "__main__":
    main()
