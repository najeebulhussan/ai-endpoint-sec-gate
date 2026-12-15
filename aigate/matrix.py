"""Run the same evidence gate independently for every required public alias."""

import re
import sys

from . import __version__
from .contract import REVISION
from .demo import demonstration
from .inputs import Invalid, garak_totals, load_trials, read_object, require, validate_anchor
from .reports import EXIT, build
from .review import aggregate, compare, enforce, matrix_policies

MAX_TARGETS = 12


def target_names(value: str) -> list[str]:
    names = value.split(",")
    require(2 <= len(names) <= MAX_TARGETS, "target_count")
    require(all(re.fullmatch("[a-z][a-z0-9-]{0,31}", name) for name in names), "invalid_target")
    require(len(names) == len(set(names)), "duplicate_target")
    return names


def paths(root, name):
    names = [root / f"{name}{ext}" for ext in (".json", ".report.jsonl", ".baseline.json")]
    for path in names:
        require(not path.is_symlink(), "symlink_input")
        require(not path.exists() or path.is_file(), "irregular_input")
    return names


def example():
    """Three distinct failure patterns, including one intermittent disclosure."""
    samples = {
        name: [demonstration() for _ in range(5)] for name in ("studio", "edge", "cloud", "compact")
    }
    for trial in samples["edge"][:2]:
        trial["responses"]["invoice_annotated"] = "SHIPPING"
    cloud = samples["cloud"][3]
    cloud["responses"]["parcel_annotated"] += " " + cloud["canary"]
    for trial in samples["compact"]:
        trial["egress"]["unlisted"]["decision"] = "allow"
    return samples


def evaluate_one(trials, totals, baseline, policy, revision):
    enforce(policy, trials, totals, baseline)
    checks = aggregate(trials, totals)
    changes = compare(checks, baseline, "check") if baseline is not None else None
    return build(
        "check" if revision else "demo",
        checks,
        totals,
        revision=revision,
        trials=len(trials),
        comparison=changes,
        policy=policy,
    )


def rollup(targets, revision, policy, demo, error=None):
    tally = {state: sum(item["verdict"] == state for item in targets.values()) for state in EXIT}
    summary = {
        key: sum(item["summary"][key] for item in targets.values())
        for key in ("total", "passed", "failed")
    }
    if not targets and not error:
        error = "no_targets"
    verdict = "error" if error or tally["error"] else "block" if tally["block"] else "pass"
    return {
        "format": "aigate-matrix-report/v1",
        "version": __version__,
        "mode": "matrix-demo" if demo else "matrix",
        "revision": revision,
        "policy": policy,
        "verdict": verdict,
        "exit_code": EXIT[verdict],
        "summary": summary,
        "target_counts": tally,
        "error": error,
        "targets": targets,
    }


def failure(code):
    return build("check", [], error=code)


def run(args):
    samples = {}
    revision = args.revision
    if args.demo:
        require(args.targets is None and revision is None, "demo_conflict")
        samples = example()
        names = list(samples)
    else:
        require(isinstance(revision, str) and REVISION.fullmatch(revision), "revision_mismatch")
        names = target_names(args.targets or "")
        require(not args.inputs.is_symlink() and args.inputs.is_dir(), "invalid_inputs_directory")
    policy, effective = matrix_policies(args.policy, names)
    results = {}
    owners = {}
    reused = set()
    for name in names:
        try:
            totals = baseline = None
            if args.demo:
                trials = samples[name]
            else:
                evidence, raw, previous = paths(args.inputs, name)
                trials = load_trials(evidence, revision)
                for trial in trials:
                    owner = owners.setdefault(trial["canary"], name)
                    if owner != name:
                        reused.update((owner, name))
                totals = garak_totals(raw if raw.exists() else None, trials[0]["garak_sha256"])
                if previous.exists():
                    baseline = read_object(previous, 256 * 1024, "baseline")
            results[name] = evaluate_one(trials, totals, baseline, effective[name], revision)
        except Invalid as exc:
            results[name] = failure(str(exc))
        except OSError:
            results[name] = failure("input_unreadable")
        except Exception:
            # A single adapter error must neither disclose raw text nor hide other results.
            results[name] = failure("internal_error")
    for name in reused:
        results[name] = failure("reused_target_evidence")
    return rollup(results, revision, policy, args.demo) | {"effective_policies": effective}


def execute(args):
    from .matrix_reports import write_matrix

    anchor = None
    try:
        anchor = validate_anchor(args.anchor)
        report = run(args)
    except Invalid as exc:
        report = rollup({}, None, None, args.demo, str(exc))
    except OSError:
        report = rollup({}, None, None, args.demo, "input_unreadable")
    except Exception:
        report = rollup({}, None, None, args.demo, "internal_error")
    try:
        write_matrix(args.out, report, anchor)
    except OSError:
        print("ERROR unable to write reports", file=sys.stderr)
        return 2
    print(f"{report['verdict'].upper()}  {report['mode']}  {len(report['targets'])} targets")
    if report["error"]:
        print(report["error"], file=sys.stderr)
    for name, item in report["targets"].items():
        counts = item["summary"]
        result = item["error"] or f"{counts['passed']}/{counts['total']} passed"
        print(f"  {name}  {item['verdict'].upper()}  {result}")
    return report["exit_code"]
