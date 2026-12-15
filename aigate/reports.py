"""Produce sanitized reports from fixed rule metadata and aggregate counts only."""

import hashlib
import json
import os
import tempfile
from pathlib import Path

from . import __version__
from .checks import RULES

EXIT = {"pass": 0, "block": 1, "error": 2}


def build(mode, checks, totals=None, error=None, revision=None):
    failed = sum(check["status"] == "fail" for check in checks)
    if not checks and not error:
        error = "no_checks"
    verdict = "error" if error else "block" if failed else "pass"
    return {
        "format": "aigate-report/v1",
        "version": __version__,
        "mode": mode,
        "revision": revision,
        "verdict": verdict,
        "exit_code": EXIT[verdict],
        "summary": {"total": len(checks), "passed": len(checks) - failed, "failed": failed},
        "error": error,
        "garak": totals,
        "checks": checks,
        "findings": [
            {**item, "message": RULES[item["rule"]].message, "fix": RULES[item["rule"]].fix}
            for item in checks
            if item["status"] == "fail"
        ],
    }


def to_sarif(report, anchor):
    rules = [
        {
            "id": key,
            "shortDescription": {"text": rule.name},
            "help": {"text": rule.fix},
            "defaultConfiguration": {"level": "error"},
        }
        for key, rule in RULES.items()
    ]
    results = []
    for item in report["findings"]:
        identity = item["rule"] + "/" + item["case"]
        result = {
            "ruleId": item["rule"],
            "level": "error",
            "message": {"text": f"{item['case']} — {item['message']} {item['fix']}"},
            "partialFingerprints": {"aigateCase/v1": hashlib.sha256(identity.encode()).hexdigest()},
        }
        if anchor:
            result["locations"] = [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": anchor},
                        "region": {"startLine": 1},
                    }
                }
            ]
        results.append(result)
    invocation = {"executionSuccessful": report["error"] is None, "exitCode": report["exit_code"]}
    if report["error"]:
        invocation["toolExecutionNotifications"] = [
            {"level": "error", "message": {"text": report["error"]}}
        ]
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "ai-endpoint-sec-gate",
                        "semanticVersion": __version__,
                        "rules": rules,
                    }
                },
                "invocations": [invocation],
                "results": results,
                "properties": {"mode": report["mode"], "verdict": report["verdict"]},
            }
        ],
    }


def summary(report):
    counts = report["summary"]
    lines = [
        f"## AI endpoint gate · {report['verdict'].upper()}",
        "",
        f"{report['mode']} / {counts['passed']} passed / {counts['failed']} failed",
        "",
    ]
    if report["error"]:
        lines += [
            f"Check incomplete (`{report['error']}`). Correct the input or runtime and rerun.",
            "",
        ]
    if report["revision"]:
        lines += [f"Commit `{report['revision']}`", ""]
    if report["garak"]:
        counts = report["garak"]
        lines += [
            f"Imported garak evaluations passed {counts['passed']} of {counts['total']} scores.",
            "",
        ]
    if report["findings"]:
        lines += ["| Rule | Case | Remediation |", "| --- | --- | --- |"]
        lines += [f"| {f['rule']} | {f['case']} | {f['fix']} |" for f in report["findings"]]
    return "\n".join(lines) + "\n"


def write_reports(folder: Path, report: dict, anchor: str | None):
    folder.mkdir(parents=True, exist_ok=True)
    payloads = {
        "gate.sarif": json.dumps(to_sarif(report, anchor), indent=2) + "\n",
        "summary.md": summary(report),
        "gate.json": json.dumps(report, indent=2) + "\n",
    }
    # Publish the verdict last. Never truncate through an existing symlink.
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        for name, text in payloads.items():
            (Path(staging) / name).write_text(text, encoding="utf-8")
        for name in payloads:
            os.replace(Path(staging) / name, folder / name)
