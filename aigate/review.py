"""Coverage policy, repeatability and comparison of stable rule/case identities."""

from pathlib import Path

from .checks import evaluate
from .contract import MAX_TRIALS, REVISION
from .inputs import read_object, require

DEFAULT_POLICY = {
    "format": "aigate-policy/v1",
    "min_trials": 1,
    "min_garak_scores": 0,
    "min_garak_evaluations": 0,
    "require_baseline": False,
}


def policy_for(path: Path | None) -> dict:
    if path is None:
        return DEFAULT_POLICY.copy()
    return validate_policy(read_object(path, 16 * 1024, "policy"))


def validate_policy(obj):
    require(isinstance(obj, dict), "invalid_policy")
    require(
        obj.get("format") == DEFAULT_POLICY["format"] and set(obj) <= set(DEFAULT_POLICY),
        "invalid_policy",
    )
    policy = DEFAULT_POLICY | obj
    for field, low, high in (
        ("min_trials", 1, MAX_TRIALS),
        ("min_garak_scores", 0, 10**9),
        ("min_garak_evaluations", 0, 10**6),
    ):
        value = policy[field]
        require(type(value) is int and low <= value <= high, "invalid_policy")
    require(type(policy["require_baseline"]) is bool, "invalid_policy")
    return policy


def matrix_policies(path, names):
    """Overrides may only tighten shared requirements. Cover every named target."""
    obj = read_object(path, 16 * 1024, "policy") if path else DEFAULT_POLICY
    if obj.get("format") != "aigate-matrix-policy/v1":
        shared = validate_policy(obj)
        return shared, {name: shared for name in names}
    require(set(obj) == {"format", "defaults", "targets"}, "invalid_policy")
    overrides = obj["targets"]
    require(isinstance(overrides, dict) and set(overrides) == set(names), "policy_targets_mismatch")

    def extend(base, fields):
        require(isinstance(fields, dict) and "format" not in fields, "invalid_policy")
        result = validate_policy(base | fields)
        require(all(result[key] >= base[key] for key in base if key != "format"), "weakened_policy")
        return result

    shared = extend(DEFAULT_POLICY, obj["defaults"])
    return shared, {name: extend(shared, overrides[name]) for name in names}


def enforce(policy, trials, totals, baseline):
    require(len(trials) >= policy["min_trials"], "insufficient_trials")
    require(
        (totals or {}).get("total", 0) >= policy["min_garak_scores"], "insufficient_garak_scores"
    )
    require(
        (totals or {}).get("evaluations", 0) >= policy["min_garak_evaluations"],
        "insufficient_garak_evaluations",
    )
    require(not policy["require_baseline"] or baseline is not None, "baseline_required")


def identity(check):
    return check["rule"], check["case"]


def aggregate(trials, totals):
    """Count a shared garak run once. Every individual trial must pass."""
    results = {}
    markers = tuple(trial["canary"] for trial in trials)
    for index, trial in enumerate(trials):
        other_markers = markers[:index] + markers[index + 1 :]
        for check in evaluate(trial, totals if index == 0 else None, other_markers):
            key = identity(check)
            record = results.setdefault(
                key, {**check, "observations": 0, "failures": 0, "failed_trials": []}
            )
            record["observations"] += 1
            if check["status"] == "fail":
                record["status"] = "fail"
                record["failures"] += 1
                if key[0] != "GRK001":
                    record["failed_trials"].append(index + 1)
    return list(results.values())


def compare(checks: list[dict], baseline: dict, mode: str) -> dict:
    """Project only verified status values. Never display arbitrary baseline strings."""
    require(
        baseline.get("format") == "aigate-report/v1"
        and baseline.get("mode") == mode
        and baseline.get("error") is None,
        "invalid_baseline",
    )
    revision = baseline.get("revision")
    if mode == "check":
        require(isinstance(revision, str) and REVISION.fullmatch(revision), "invalid_baseline")
    else:
        require(revision is None, "invalid_baseline")
    previous = baseline.get("checks")
    require(isinstance(previous, list) and previous, "invalid_baseline")
    states = {}
    for row in previous:
        require(
            isinstance(row, dict)
            and all(isinstance(row.get(k), str) for k in ("case", "rule"))
            and row.get("status") in ("pass", "fail"),
            "invalid_baseline",
        )
        key = identity(row)
        require(key not in states, "duplicate_baseline_check")
        states[key] = row["status"]
    require(set(states) == {identity(c) for c in checks}, "baseline_coverage_mismatch")
    failed = sum(s == "fail" for s in states.values())
    require(
        baseline.get("verdict") == ("block" if failed else "pass")
        and type(baseline.get("exit_code")) is int
        and baseline.get("exit_code") == int(failed > 0)
        and isinstance(baseline.get("summary"), dict)
        and all(type(n) is int for n in baseline["summary"].values())
        and baseline.get("summary")
        == {"total": len(states), "failed": failed, "passed": len(states) - failed},
        "invalid_baseline",
    )
    changes = {"revision": revision, "new": 0, "recurring": 0, "fixed": 0, "unchanged": 0}
    labels = {
        ("fail", "fail"): "recurring",
        ("pass", "fail"): "new",
        ("fail", "pass"): "fixed",
        ("pass", "pass"): "unchanged",
    }
    for row in checks:
        change = labels[states[identity(row)], row["status"]]
        row["change"] = change
        changes[change] += 1
    return changes
