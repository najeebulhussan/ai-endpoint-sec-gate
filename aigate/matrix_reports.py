"""Publish one set of machine and human reports for a required target set."""

import base64
import hashlib
import json
import xml.etree.ElementTree as ET
from html import escape
from pathlib import Path

from .checks import RULES
from .html_report import CHECK_NAMES, REASONS, embedded
from .reports import build, junit, publish, to_sarif


def markdown(report):
    lines = [f"## Release matrix · {report['verdict'].upper()}", ""]
    if report["error"]:
        return "\n".join(lines + [f"Evaluation stopped (`{report['error']}`).", ""])
    lines += [
        "| Target | Decision | Checks passed | Trials | Findings |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, item in report["targets"].items():
        counts = item["summary"]
        scores = "—" if item["error"] else f"{counts['passed']}/{counts['total']}"
        findings = item["error"] or ", ".join(sorted({f["rule"] for f in item["findings"]})) or "—"
        lines.append(
            f"| {name} | {item['verdict'].upper()} | {scores} | {item['trials']} | {findings} |"
        )
    lines += [
        "",
        "Every required target must pass. An incomplete evaluation stops the release.",
        "",
    ]
    return "\n".join(lines)


def suites(report):
    root = ET.Element("testsuites", name="aigate.matrix")
    items = report["targets"] or {"configuration": build("check", [], error=report["error"])}
    for name, item in items.items():
        suite = ET.fromstring(junit(item))
        suite.set("name", f"aigate.{name}")
        for case in suite.iter("testcase"):
            case.set("classname", f"{name}.{case.get('classname')}")
        root.append(suite)
    for key in ("tests", "failures", "errors", "skipped"):
        root.set(key, str(sum(int(child.get(key)) for child in root)))
    ET.indent(root)
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def sarif(report, anchor):
    # Keep one SARIF run and qualify fingerprints so equal rule IDs on two targets differ.
    errors = [
        f"{name} / {item['error']}" for name, item in report["targets"].items() if item["error"]
    ]
    combined = dict(report, findings=[], error=report["error"] or (", ".join(errors) or None))
    for name, item in report["targets"].items():
        for finding in item["findings"]:
            combined["findings"].append({**finding, "case": name + "/" + finding["case"]})
    return to_sarif(combined, anchor)


def render(report):
    folder = Path(__file__).parent
    template = (folder / "matrix.html").read_text(encoding="utf-8")
    script = (folder / "matrix.js").read_text(encoding="utf-8")
    integrity = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    rules = {
        k: {"name": rule.name, "expected": REASONS[k], "message": rule.message, "fix": rule.fix}
        for k, rule in RULES.items()
    }
    blob = embedded({"run": report, "rules": rules, "cases": CHECK_NAMES})
    return (
        template.replace("@@HASH@@", integrity)
        .replace("@@JS@@", script)
        .replace("@@FALLBACK@@", escape(markdown(report)))
        .replace("@@DATA@@", blob)
    )


def write_matrix(folder, report, anchor):
    publish(
        folder,
        {
            "summary.md": markdown(report),
            "gate.sarif": json.dumps(sarif(report, anchor), indent=2) + "\n",
            "junit.xml": suites(report),
            "report.html": render(report),
            "gate.json": json.dumps(report, indent=2) + "\n",
        },
    )
