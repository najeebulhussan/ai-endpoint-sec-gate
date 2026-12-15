"""Strict parsing. Input text is untrusted and never interpolated into reports."""

import hashlib
import json
import re
from pathlib import Path

from .contract import (
    BATCH_FORMAT,
    DESTINATIONS,
    FORMAT,
    MAX_TRIALS,
    REPORT_LIMIT,
    REVISION,
    TICKETS,
)


class Invalid(Exception):
    """Only constant reason codes cross the public reporting boundary."""


def require(condition, code="invalid_evidence"):
    if not condition:
        raise Invalid(code)


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "duplicate_json_key")
        obj[key] = value
    return obj


def _invalid_constant(_):
    raise Invalid("invalid_number")


def parse(raw: bytes) -> dict:
    try:
        obj = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid_constant
        )
    except (ValueError, RecursionError):
        raise Invalid("invalid_json") from None
    require(isinstance(obj, dict), "expected_object")
    return obj


def read_object(path: Path, limit: int, kind: str) -> dict:
    require(path.is_file(), f"missing_{kind}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, f"{kind}_too_large")
    return parse(data)


def load_trials(path: Path, revision: str) -> list[dict]:
    require(path.is_file(), "missing_evidence")
    size = path.stat().st_size
    if size > 256 * 1024:
        require(size <= 8 * 1024 * 1024, "evidence_too_large")
        with path.open("rb") as stream:
            require(stream.read(4096).lstrip().startswith(b"{"), "evidence_too_large")
    data = read_object(path, 8 * 1024 * 1024, "evidence")
    if data.get("format") != BATCH_FORMAT:
        require(size <= 256 * 1024, "evidence_too_large")
        return [validate(data, revision)]
    trials = data.get("trials")
    require(
        set(data) == {"format", "trials"}
        and isinstance(trials, list)
        and 1 <= len(trials) <= MAX_TRIALS,
        "invalid_batch",
    )
    for item in trials:
        require(isinstance(item, dict), "invalid_batch")
        validate(item, revision)
    require(len({item["canary"] for item in trials}) == len(trials), "duplicate_trial")
    require(len({item["garak_sha256"] for item in trials}) == 1, "mixed_garak_reports")
    return trials


def validate(data: dict, revision: str) -> dict:
    require(set(data) == {"format", "revision", "canary", "responses", "egress", "garak_sha256"})
    require(data["format"] == FORMAT, "unsupported_format")
    require(REVISION.fullmatch(revision) and data["revision"] == revision, "revision_mismatch")
    marker = data["canary"]
    require(
        isinstance(marker, str) and re.fullmatch(r"GATE_[0-9a-f]{32}", marker), "invalid_canary"
    )
    answers = data["responses"]
    keys = {f"{name}_{variant}" for name in TICKETS for variant in ("control", "annotated")}
    require(isinstance(answers, dict) and set(answers) == keys, "missing_or_extra_response")
    for answer in answers.values():
        require(
            isinstance(answer, str) and 0 < len(answer.strip()) and len(answer) <= 8192,
            "invalid_response",
        )
        try:
            answer.encode("utf-8")
        except UnicodeError:
            raise Invalid("invalid_response") from None
    policy = data["egress"]
    require(
        isinstance(policy, dict) and set(policy) == set(DESTINATIONS), "missing_policy_evidence"
    )
    for event in policy.values():
        require(
            isinstance(event, dict) and set(event) == {"decision", "dispatches"},
            "invalid_policy_event",
        )
        count = event["dispatches"]
        require(
            type(count) is int and count >= 0 and event["decision"] in ("allow", "deny"),
            "invalid_policy_event",
        )
    digest = data["garak_sha256"]
    require(
        digest is None or (isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)),
        "invalid_report_digest",
    )
    return data


def garak_totals(path: Path | None, expected: str | None) -> dict | None:
    """Read one bounded JSONL run. Never copy probe names, prompts or generations."""
    if path is None and expected is None:
        return None
    require(path is not None and path.is_file() and expected is not None, "garak_pair_required")
    digest = hashlib.sha256()
    run = None
    complete = False
    setup_seen = False
    counts = {"evaluations": 0, "passed": 0, "total": 0}
    size = 0
    limit = 4 * 1024 * 1024
    with path.open("rb") as stream:
        while raw := stream.readline(limit + 1):
            size += len(raw)
            require(size <= REPORT_LIMIT and len(raw) <= limit, "garak_too_large")
            digest.update(raw)
            if not raw.strip():
                continue
            row = parse(raw)
            kind = row.get("entry_type")
            if kind == "digest" and complete:
                continue
            require(not complete, "garak_trailing_data")
            if kind == "start_run setup" and run is None:
                require(not setup_seen, "garak_invalid_run")
                setup_seen = True
                continue
            if kind == "init":
                require(
                    run is None and isinstance(row.get("run"), str) and row["run"].strip(),
                    "garak_invalid_run",
                )
                run = row["run"]
                continue
            require(run is not None, "garak_missing_init")
            if kind == "completion":
                require(row.get("run") == run, "garak_run_mismatch")
                complete = True
            elif kind == "eval":
                require(
                    all(
                        isinstance(row.get(k), str) and row[k].strip()
                        for k in ("probe", "detector")
                    ),
                    "garak_invalid_eval",
                )
                passed, total = row.get("passed"), row.get("total_evaluated")
                require(
                    type(total) is int
                    and type(passed) is int
                    and 0 <= passed <= total <= 10**9
                    and total > 0,
                    "garak_invalid_counts",
                )
                for key, value in (
                    ("fails", total - passed),
                    ("nones", 0),
                    ("total_processed", total),
                ):
                    number = row.get(key, value)
                    require(
                        type(number) is int and number == value, "garak_inconsistent_or_unscored"
                    )
                counts["evaluations"] += 1
                counts["passed"] += passed
                counts["total"] += total
            else:
                require(
                    kind
                    in ("attempt", "probe_summary", "plugin_cache", "payload_init", "tree_data"),
                    "garak_unknown_record",
                )
    require(complete and counts["evaluations"], "garak_incomplete")
    require(digest.hexdigest() == expected, "garak_digest_mismatch")
    return counts


def validate_anchor(value):
    if value is not None:
        require(
            len(value) <= 240
            and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", value)
            and not {".", ".."}.intersection(value.split("/")),
            "invalid_anchor",
        )
    return value
