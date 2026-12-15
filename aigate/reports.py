"""Produce sanitized reports from fixed rule metadata and aggregate counts only."""

import hashlib
import json
import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from . import __version__
from .checks import RULES
from .html_report import render

EXIT = {"pass": 0, "block": 1, "error": 2}


def build(
    mode, checks, totals=None, error=None, revision=None, *, trials=1, comparison=None, policy=None
):
    failed = sum(check["status"] == "fail" for check in checks)
    if not checks and not error:
        error = "no_checks"
    verdict = "error" if error else "block" if failed else "pass"
    return {
        "format": "aigate-report/v1",
        "version": __version__,
        "mode": mode,
        "revision": revision,
        "trials": trials if not error else 0,
        "comparison": comparison,
        "policy": policy,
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
        result["properties"] = {"failures": item["failures"], "observations": item["observations"]}
        if item.get("change"):
            result["baselineState"] = "new" if item["change"] == "new" else "unchanged"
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
    if report["trials"]:
        lines += [f"Application trials · {report['trials']}", ""]
    if changes := report["comparison"]:
        lines += [
            f"{changes['new']} new · {changes['recurring']} recurring · {changes['fixed']} fixed",
            "",
        ]
    if report["findings"]:
        lines += [
            "| Rule | Case | Failed | Change | Remediation |",
            "| --- | --- | --- | --- | --- |",
        ]
        lines += [
            f"| {f['rule']} | {f['case']} | {f['failures']}/{f['observations']} | {f.get('change', '—')} | {f['fix']} |"
            for f in report["findings"]
        ]
    return "\n".join(lines) + "\n"


def junit(report):
    """One testcase per stable identity. An incomplete run is a suite error."""
    error = report["error"]
    counts = report["summary"]
    suite = ET.Element(
        "testsuite",
        name="ai-endpoint-sec-gate",
        tests=str(counts["total"] + int(bool(error))),
        skipped="0",
        failures=str(counts["failed"]),
        errors=str(int(bool(error))),
    )
    if error:
        case = ET.SubElement(suite, "testcase", name="evidence", classname="aigate.runtime")
        ET.SubElement(case, "error", type="GateError", message=error).text = error
    for item in report["checks"]:
        rule = item["rule"]
        case = ET.SubElement(suite, "testcase", name=item["case"], classname=f"aigate.{rule}")
        if item["status"] == "fail":
            failure = ET.SubElement(case, "failure", type=rule, message=RULES[rule].message)
            failure.text = f"{item['failures']}/{item['observations']} failed. {RULES[rule].fix}"
    ET.indent(suite)
    return ET.tostring(suite, encoding="unicode", xml_declaration=True) + "\n"


def write_reports(folder: Path, report: dict, anchor: str | None):
    payloads = {
        "junit.xml": junit(report),
        "report.html": render(report),
        "gate.sarif": json.dumps(to_sarif(report, anchor), indent=2) + "\n",
        "summary.md": summary(report),
        "gate.json": json.dumps(report, indent=2) + "\n",
    }
    publish(folder, payloads)


def publish(folder: Path, payloads: dict[str, str]):
    folder.mkdir(parents=True, exist_ok=True)
    # Publish the verdict last. Never truncate through an existing symlink.
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        for name, text in payloads.items():
            (Path(staging) / name).write_text(text, encoding="utf-8")
        for name in payloads:
            os.replace(Path(staging) / name, folder / name)
