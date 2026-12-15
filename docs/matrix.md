# Release matrix

Run the gate once for a group of required targets at the **same commit**. Each column can represent a deployment, model configuration or application variant. A target must pass its own checks. Extra successes elsewhere cannot offset a failure.

![Synthetic matrix report](matrix-preview.png)

## Try a blocked release

The offline demo uses four fictional targets and five trials each. It needs no account or network at evaluation time. After [building the Docker image](../README.md#see-a-passing-and-a-blocked-run), save the report on your machine.

**Windows PowerShell**

```powershell
New-Item -ItemType Directory -Force -Path reports | Out-Null
docker run --rm --network none --mount "type=bind,source=$PWD/reports,target=/reports" ai-gate matrix --demo
Start-Process .\reports\report.html
```

**Linux or macOS**

```sh
mkdir -p reports
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$PWD/reports:/reports" ai-gate matrix --demo
```

Exit code 1 is expected. Select **Failures** in the report and open the cloud column's **Canary disclosure** cell. The fourth marker in the trial strip shows the failed observation. The extra text also violated the expected label, so the same answer produced two findings.

## Run a clean comparison

Use Python 3.12 and the [local setup](../README.md#develop-locally). This example collects two independent batches from the same synthetic router.

```sh
set -eu
work="$(mktemp -d)"
rev="$(git rev-parse HEAD)"
for target in edge cloud; do
  python -m examples.collect --revision "$rev" --trials 3 --out "$work/$target.json"
done
python -m aigate matrix --inputs "$work" --targets edge,cloud --revision "$rev" \
  --policy examples/matrix-policy.json --out reports
```

Expect 24 passed checks. The [example policy](../examples/matrix-policy.json) requires at least three trials per target. Check identities count once per target even when repeated.

## Require more coverage for one target

The [per-target policy](../examples/target-policy.json) sets a common floor of three trials and requires five for cloud. The workflow exercises this policy. Each required alias must appear exactly once. An empty object inherits all shared settings.

```json
{
  "format": "aigate-matrix-policy/v1",
  "defaults": {"min_trials": 3},
  "targets": {
    "edge": {},
    "cloud": {"min_trials": 5}
  }
}
```

Use a new, empty capture directory for this example.

```sh
work="$(mktemp -d)"
rev="$(git rev-parse HEAD)"
python -m examples.collect --revision "$rev" --trials 3 --out "$work/edge.json"
python -m examples.collect --revision "$rev" --trials 5 --out "$work/cloud.json"
python -m aigate matrix --targets edge,cloud --inputs "$work" --revision "$rev" \
  --policy examples/target-policy.json --out reports/targets
```

Apply the same four [coverage settings](integration.md) in `defaults` and each target entry. Overrides can increase any minimum or require a baseline. Lowering a shared minimum or disabling a required baseline returns 2. Omitting a target or naming an extra target also returns 2. Each target still needs its own evidence.

The root `policy` records the common settings. `effective_policies` shows every target's requirements, including targets that failed validation. Individual completed reports carry the effective policy. Existing shared `aigate-policy/v1` files remain supported.

Save `gate.json` for the [release history](history.md) view. Use the same public aliases on subsequent revisions.

## Supply your own captures

Use the [collection hooks](integration.md#use-your-application) separately for each target. Supply a dedicated private directory and a trusted, comma-separated list of 2–12 unique aliases. Choose public aliases starting with a lowercase ASCII letter, followed by lowercase letters, digits or hyphens. Each may be up to 32 characters. Spaces and path components are invalid.

| Input for alias `edge` | Purpose |
| --- | --- |
| `edge.json` | Required application capture or batch, matching the workflow SHA |
| `edge.report.jsonl` | Completed garak report, required when its digest is present in the capture |
| `edge.baseline.json` | Optional earlier single-target report, required if the policy says so |

Only declared targets are evaluated. The evaluator checks each file independently. It rejects reused trial markers across targets, missing or stale evidence, mismatched digests and malformed policies. A supplied baseline must have the same rule and case identities as its target. A recurring failure still blocks the release.

The matrix checks application-level regressions. A passing column reflects the supplied samples. It cannot establish that a particular endpoint served the responses. Keep provider access in the trusted application test process.

## GitHub Actions

Use the [complete checkout example](integration.md#use-the-action-from-another-repository) and replace the capture and gate steps. Have the application test step write a fresh capture per alias under `$RUNNER_TEMP/targets`. The following steps assume that collection has succeeded and the gate repository is checked out at `.ci/gate`.

```yaml
- name: Require all targets
  id: release_gate
  uses: ./.ci/gate
  with:
    matrix-targets: edge,cloud
    evidence: ${{ runner.temp }}/targets
    policy: .ci/gate/examples/matrix-policy.json
    anchor: tests/capture_gate.py
- name: Archive the release report
  if: always() && steps.release_gate.outputs.directory != ''
  uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
  with:
    name: release-matrix
    path: ${{ steps.release_gate.outputs.directory }}/
    if-no-files-found: error
    retention-days: 7
```

The action stages only named files. Keep single-target `baseline` and `garak-report` inputs empty in matrix mode. The action reports `verdict`, `blocked-targets`, `incomplete-targets`, `directory` and, on completed evaluations, `failed`. The workflow must treat any nonzero exit as a failed job. See [the repository workflow](../.github/workflows/gate.yml).

## Interpret the result

| Exit | Meaning |
| --- | --- |
| 0 | Every required target passed |
| 1 | Every target was evaluated and at least one failed |
| 2 | The configuration is invalid or a target could not be evaluated. Any completed findings remain available |

The JSON format is `aigate-matrix-report/v1`. Read `target_counts` for release coverage, `summary` for checks from completed targets, and `targets.<alias>` for each single-target report. A configuration error appears in the root `error` field. Per-target errors appear under that target. The SARIF report qualifies results by alias. JUnit creates a suite per target, and Markdown summarizes the overall verdict.

The HTML **Differences** filter compares the number of failures and observations, including differences in sample count. A gray cell means the check was absent, for example when an optional garak report was supplied only for another target. Require minimum garak coverage to make that import mandatory everywhere.

**Export CSV** includes all checks across every column, even when the view is filtered. **Download target JSON** saves the selected single-target report. After review, a completed non-demo report can be used as a baseline by renaming it to `<alias>.baseline.json`. A baseline never exempts an observed failure.
