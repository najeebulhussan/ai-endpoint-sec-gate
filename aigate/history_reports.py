"""Portable history artifacts. All inputs have passed history.project."""

import base64
import csv
import hashlib
import io
import json
from pathlib import Path

from .checks import RULES
from .html_report import CHECK_NAMES, embedded
from .reports import publish


def csv_text(data):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        (
            "release",
            "revision",
            "target",
            "rule",
            "case",
            "result",
            "failures",
            "observations",
            "latest_state",
        )
    )
    for c in data["checks"]:
        for i, point in enumerate(c["points"]):
            result = "unknown" if not point else "fail" if point["failures"] else "pass"
            writer.writerow(
                (
                    i + 1,
                    data["releases"][i]["revision"],
                    c["target"],
                    c["rule"],
                    c["case"],
                    result,
                    point["failures"] if point else "",
                    point["observations"] if point else "",
                    c["state"],
                )
            )
    return stream.getvalue()


def summary(data):
    lines = [f"## Release history · {data['verdict'].upper()}", ""]
    if data["error"]:
        return "\n".join([*lines, f"History unavailable · `{data['error']}`", ""])
    if data["mode"] == "history-demo":
        lines.extend(["Synthetic example", ""])
    lines.extend(
        [
            f"{len(data['releases'])} releases through `{data['revision']}`",
            "",
            " · ".join(f"**{n}** {key}" for key, n in data["summary"].items()),
            "",
        ]
    )
    rows = [c for c in data["checks"] if c["state"] != "clear"]
    if rows:
        lines.extend(
            [
                "| Target | Check | Latest | Change | First failure in window |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for c in rows[:30]:
            p = c["points"][-1]
            outcome = "unknown" if not p else "fail" if p["failures"] else "pass"
            lines.append(
                f"| {c['target']} | {c['rule']} / {c['case']} | {outcome} | {c['state']} | {(c['first_failed'] or '—')[:10]} |"
            )
        if len(rows) > 30:
            lines.extend(
                [
                    "",
                    f"Showing 30 of {len(rows)} changes and coverage gaps. See the report for all checks.",
                ]
            )
    lines.extend(["", "The verdict is from the latest gate. A gap never counts as a fix.", ""])
    return "\n".join(lines)


def render(data, table):
    folder = Path(__file__).parent
    template = (folder / "history.html").read_text(encoding="utf-8")
    script = (folder / "history.js").read_text(encoding="utf-8")
    integrity = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    rules = {key: {"name": value.name, "fix": value.fix} for key, value in RULES.items()}
    payload = {"run": data, "rules": rules, "cases": CHECK_NAMES, "csv": table}
    return (
        template.replace("@@HASH@@", integrity)
        .replace("@@JS@@", script)
        .replace("@@DATA@@", embedded(payload))
    )


def write_history(folder, data):
    table = csv_text(data)
    publish(
        folder,
        {
            "report.html": render(data, table),
            "checks.csv": table,
            "summary.md": summary(data),
            "history.json": json.dumps(data, indent=2) + "\n",
        },
    )
