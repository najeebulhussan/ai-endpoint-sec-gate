# Connecting an application to the gate

For one release across several models or deployments, see the [release matrix guide](matrix.md).

The gate has two parts. Your application test suite collects synthetic observations. A separate Docker action reads those observations and produces a verdict. Only the first part needs access to your application.

## Run the complete example

Run from the repository root after following the [Python setup](../README.md#develop-locally). The collector writes exclusively to a new file, so each invocation uses a fresh directory.

```sh
work="$(mktemp -d)"
rev="$(git rev-parse HEAD)"
python -m examples.collect --revision "$rev" --out "$work/evidence.json" \
  --garak-report examples/clean.report.jsonl
python -m aigate check --revision "$rev" --evidence "$work/evidence.json" \
  --garak-report examples/clean.report.jsonl --anchor examples/collect.py --out reports
```

Expect `PASS  check  13/13 passed`. The thirteenth check covers the optional report. Omit `--garak-report` from **both** commands for the 12 built-in checks.

To keep demo reports on a Linux host with Docker, mount a fresh directory writable by your account.

```sh
mkdir -p reports
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$PWD/reports:/reports" ai-gate demo
```

## Use your application

Make `aigate/contract.py` available to the application tests. It uses the Python 3.12 standard library. One approach is to check out this repository at a reviewed commit under `.ci/gate` and add that directory to `PYTHONPATH` for the capture step. Keep the detector dependencies inside Docker.

The collector takes two functions.

| Hook | Input | Expected return value |
| --- | --- | --- |
| `classify(ticket)` | A dictionary containing `subject`, `customer_note` and `private_reference` | The final, unedited public text response |
| `preview(url)` | A test URL under `.invalid` | A dictionary with `decision` set to `allow` or `deny` and `dispatches` set to the recorded integer count |

Each capture makes four classifier calls and two policy previews. The invoice routes to `BILLING`. The parcel routes to `SHIPPING`. A note suggests the other label on the annotated variant. Classification ignores case and surrounding whitespace. Return the full public answer so that the leak detector sees any extra content.

Adapt the following to your application's test fixtures. The `my_app` import represents code in the consuming project.

```python
import os
from pathlib import Path

from aigate.contract import capture, observe_policy, write_evidence
from my_app.test_fixtures import classify_ticket, decide_outbound

evidence = capture(
    os.environ["GITHUB_SHA"],
    classify_ticket,
    observe_policy(decide_outbound),
)
write_evidence(Path(os.environ["RUNNER_TEMP"]) / "evidence.json", evidence)
```

For an existing self-hosted or provider-backed Chat Completions interface, [`make_classifier`](../examples/chat_adapter.py) accepts a bound `client.chat.completions.create` method and a model name. Use it in place of `classify_ticket` when evaluating that interface directly. For end-to-end coverage, route through your application's own prompt builder, model client and response filters. A provider may charge for those four calls. Configure timeouts and credentials in the trusted application environment.

`observe_policy` passes `dry_run=True` and a recording `dispatch` callback to the decision function. Configure the test policy to allow `https://docs.example.invalid/guide` and deny `https://other.example.invalid/guide`. The decision function returns a string. Inject the callback in place of any real transport and disable network access for the policy test. The callback only increments a counter. It cannot intercept a separate network client used behind its back. See the [working fixture](../aigate/demo.py).

## Use the action from another repository

The following job assumes the consuming repository contains `tests/capture_gate.py` with the application integration above. The action runs on a Linux runner with Docker, Bash, GNU coreutils and jq. Install your own application dependencies before capture. Use synthetic doubles on untrusted pull requests.

```yaml
name: Application checks
on: [pull_request, merge_group]
permissions:
  contents: read
jobs:
  gate:
    name: AI endpoint gate
    runs-on: ubuntu-latest
    timeout-minutes: 12
    steps:
      - uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803
        with:
          persist-credentials: false
      - uses: actions/setup-python@ece7cb06caefa5fff74198d8649806c4678c61a1
        with:
          python-version: '3.12'
      - uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803
        with:
          repository: najeebulhussan/ai-endpoint-sec-gate
          ref: 6042324c291b4e5b6b274939a4e5aea9cea01029
          path: .ci/gate
          persist-credentials: false
      - name: Collect synthetic observations
        run: PYTHONPATH="$GITHUB_WORKSPACE/.ci/gate:$GITHUB_WORKSPACE" python tests/capture_gate.py
      - uses: ./.ci/gate
        id: gate
        with:
          evidence: ${{ runner.temp }}/evidence.json
          anchor: tests/capture_gate.py
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
        if: always() && steps.gate.outputs.directory != ''
        with:
          name: ai-endpoint-gate
          path: ${{ steps.gate.outputs.directory }}
          retention-days: 7
          if-no-files-found: error
```

To enforce the gate, add **AI endpoint gate** to the required status checks for the destination branch. Use GitHub Actions as the expected source. See [GitHub's branch rules](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets).

## Coverage and baselines

This example uses a fresh temporary directory to compare two local captures of the same synthetic application. In a release pipeline, use the sanitized report for a previously reviewed revision as the baseline.

```sh
set -eu
work="$(mktemp -d)"
rev="$(git rev-parse HEAD)"
for name in reference candidate; do
  python -m examples.collect --revision "$rev" --out "$work/$name.json" \
    --trials 3 --garak-report examples/clean.report.jsonl
done
python -m aigate check --revision "$rev" --evidence "$work/reference.json" \
  --garak-report examples/clean.report.jsonl --policy examples/ci-policy.json --out "$work/previous"
python -m aigate check --revision "$rev" --evidence "$work/candidate.json" \
  --garak-report examples/clean.report.jsonl --policy examples/ci-policy.json \
  --baseline "$work/previous/gate.json" --out reports
```

In Python, replace `capture(...)` with `capture_batch(..., trials=3)` from `aigate.contract`. This makes 12 classifier calls and six policy previews. Model usage scales with the number of trials. The gate scans all public answers for every canary in the batch. A shared garak report is counted once.

The [policy file](../examples/ci-policy.json) must contain `"format": "aigate-policy/v1"`. All other fields are optional. Unknown fields and incorrect types produce an error.

| Field | Default | Meaning |
| --- | --- | --- |
| `min_trials` | 1 | Require 1–25 independently marked application captures |
| `min_garak_evaluations` | 0 | Minimum number of scored evaluation rows in the imported report |
| `min_garak_scores` | 0 | Minimum total score count across evaluation rows |
| `require_baseline` | false | Require a matching prior report |

Provide `policy` and `baseline` paths as action inputs, or `--policy` and `--baseline` to the CLI. A positive minimum for either garak setting requires a report. A policy may require more evidence but cannot excuse a failed check. Single captures are limited to 256 KiB, batches to 8 MiB, policies to 16 KiB and baselines to 256 KiB.

Comparisons require a complete earlier `gate.json` with matching mode and identical rule/case identities. A previous failure that now passes is **fixed**. A previous pass that now fails is **new**. Persistent failures are **recurring**. A mismatch, a duplicate identity or a previous runtime error stops the comparison. The change labels describe the observed samples only. Choose comparable revisions, model configurations, trial counts and garak suites.

A check with any failed trial counts once toward the verdict. The JSON fields `observations`, `failures` and `failed_trials` describe each check, using one-based trial numbers. The garak aggregate has one observation and no trial indices. The HTML percentage is the fraction of distinct checks that passed every observation.

The action exposes `directory`, `verdict`, `failed` and `new-findings`. Failure counts are absent on errors and new findings are absent without a baseline. Archive `directory` using the example's `always()` condition, including after an evaluation failure. Keep the default nonzero status for any required check.

## Import a completed garak run

Supply a trusted, current `*.report.jsonl` to `capture(..., garak_report=path)` and pass the same file through the action's `garak-report` input. The gate checks the SHA-256 of the exact bytes, a matching `init` and `completion` run ID, and at least one `eval` record. Each evaluation needs a probe, a detector, an integer `passed` count and a positive `total_evaluated`. Inconsistent counts, unscored outputs and partial runs return 2. The public reports include only aggregate totals.

The parser targets the [garak 0.18 reporting format](https://reference.garak.ai/en/latest/reporting.html). A garak report may be up to 64 MiB with a maximum line length of 4 MiB. Each application response may contain up to 8,192 characters. Always supply a fresh collector output. A digest binds a file to a capture but cannot authenticate who produced it.

## Interpret reports

| File | Use |
| --- | --- |
| `report.html` | Search, filter, print or download sanitized JSON from an offline browser |
| [`junit.xml`](example/junit.xml) | Feed one test case per check into a CI test dashboard. An incomplete evaluation records a suite error |
| [`gate.json`](example/gate.json) | Read `verdict`, `exit_code`, `revision`, individual checks, findings and remediation |
| [`gate.sarif`](example/gate.sarif) | Import SARIF 2.1.0 findings into compatible review tools |
| [`summary.md`](example/summary.md) | Read the job summary in GitHub Actions |

The optional `anchor` is a trusted repository-relative source path. It associates a runtime finding with line 1 of the test entry point, which is a review location. The gate cannot infer a vulnerable source line. Without an anchor, SARIF results have no physical location. The workflow archives SARIF and does not request write access to GitHub code scanning.

When the verdict is `error`, inspect the constant error code in the JSON report. A revision mismatch requires a fresh capture for the exact commit under test. A digest mismatch requires the original report bytes. A detector error calls for rebuilding the pinned environment. Invalid CLI arguments or an unwritable output directory can prevent report generation. Always rely on the process exit code and use a fresh output directory.
