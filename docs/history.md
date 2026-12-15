# Release history

Use the timeline to answer three questions. When did the check first fail in this window? Did it ever pass again? Is the latest result backed by evidence?

![Offline timeline with the first and latest failure of a synthetic disclosure](history-preview.png)

## Explore twelve synthetic releases

Download the **synthetic-release-history** artifact from a [successful run](https://github.com/najeebulhussan/ai-endpoint-sec-gate/actions/workflows/gate.yml) and open `report.html` after extracting the archive. You can also generate the same files after [local setup](../README.md#develop-locally).

```sh
python -m aigate history --demo --out reports/history
```

The demo intentionally exits **1**. It runs the gate on four fictional targets across twelve revisions. Each completed target has five trials. No model account or API key is required.

1. Select **Returned** to isolate the two checks affected by the same cloud response. It contained a private marker and no longer matched the expected label.
2. Select the latest cell in **Canary disclosure**. One of five trials failed. Select **First failure** to jump to R03.
3. Select **Coverage gaps** and R06. One target lacked evidence. The release is incomplete even though all 36 observed checks passed.
4. Select **Fixed** to see the outbound policy check that passed in R12 after five consecutive failed releases.

The headline counts and change labels always describe the latest release. The ribbon and detail panel follow the selected release. Select **Show all checks** to clear the filters. Print and CSV include all targets, checks and revisions.

## Compare your own reports

Collect **2–30** completed `check` reports or **2–30** revision-bound `matrix` reports. Use the same kind throughout. Extract each trusted artifact into a separate directory. Put the oldest first and the latest last. The gate never guesses chronology from filenames or filesystem timestamps.

```sh
python -m aigate history --reports previous/gate.json current/gate.json \
  --expect-revision "$(git rev-parse HEAD)" --out reports/history
```

Use `--expect-revision` when the last report must match the checked-out revision. The option is independent of the history length. For an isolated Docker run, put the two directories under `archives` and [build the image](../README.md#see-a-passing-and-a-blocked-run).

```sh
mkdir -p reports/history
docker run --rm --network none --read-only --cap-drop ALL \
  --user "$(id -u):$(id -g)" -v "$PWD/archives:/in:ro" \
  -v "$PWD/reports/history:/reports" ai-gate history \
  --reports /in/previous/gate.json /in/current/gate.json
```

Use a dedicated output folder. Files with the same names will be replaced. Preserve the original reports for the individual trial details, thresholds and any imported detector results.

## Interpret the results

The identity of a check is its public target alias, rule and case. Single-target reports use the alias `single`. Keep each alias tied to the same deployment or model configuration over time. A failed release for a check means at least one observation failed, regardless of sample size. An imported garak aggregate counts as one observation.

| Latest state | Meaning |
| --- | --- |
| Returned | Failed now after passing the previous release, with a failure earlier in this window |
| New | First observed failure for this check in the window |
| Persistent | Failed in both of the latest two releases |
| Fixed | Failed previously and passed now |
| Clear | Passed now without an adjacent previous failure |
| Unknown | No current observation, including a removed target or omitted optional import |
| Resumed | Evidence returned after a gap in a previously observed check. Read the latest cell for its actual result |

A missing observation breaks the failure streak. The grid spans the union of checks seen across the window. A gap can mean missing evidence, a changed target list or an optional import that was absent. An added target can therefore have gaps before its introduction. An alias with only errors still contributes twelve expected checks. A recovery after a gap is never counted as a verified fix.

**Exit codes** follow the latest source verdict. A pass returns 0, a block returns 1 and an incomplete evaluation returns 2. A malformed history or unexpected latest revision also returns 2. A current pass can still have historical coverage gaps. Keep the actual gate required and use [per-target policies](matrix.md#require-more-coverage-for-one-target) to enforce coverage.

## Output contract

| File | Purpose |
| --- | --- |
| `report.html` | Self-contained timeline with target filters, check details, print and CSV export |
| `history.json` | Versioned `aigate-history/v1` data with ordered releases, change counts and per-check observations |
| `checks.csv` | One row per identity and revision, including gaps. A blank denominator means unavailable |
| `summary.md` | Latest verdict, aggregate changes and up to 30 non-clear checks for CI |

In JSON, `checks[].points[i]` corresponds to `releases[i]`. A point has `failures` and `observations` or is `null`. Each check includes the first and last failed revision in the supplied window, the observed and failed release counts and the current streak. The change labels count **checks**. Multiple checks can fail on one response.

## CI history on main

The [workflow](../.github/workflows/gate.yml) runs the synthetic timeline on pull requests. Only the main push step calls the [collector](../scripts/release_history.py). It requests earlier main push runs of this workflow through the GitHub CLI with read access to Actions, checks each matrix against its run SHA, and includes up to eleven prior reports. Collection stops at the first unfinished, repeated, missing or invalid entry in that list. The window can be shorter than twelve because artifacts expire after seven days. With fewer than two usable snapshots there is no **release-history** archive.

The collector adds a summary and uploads the separate **release-history** archive. Its success or failure cannot override the required gate. This repository's real CI revisions use synthetic application evidence. The **synthetic-release-history** artifact is a separate fixed example containing deliberately failed releases.

## Input boundaries

History accepts revision-bound v1 reports with trial counts and failed-trial indices. Each file is limited to 1 MiB. A window supports up to 24 distinct aliases, with 2–12 aliases per matrix. Duplicate revisions, duplicate keys, ambiguous identities, inconsistent counts, unbound demo reports and top-level configuration failures are rejected. A bound matrix may include individual target errors. Those produce gaps.

History checks internal consistency of the fields it uses. It cannot authenticate a report, prove commit ancestry or establish that two model configurations are equivalent. It discards free-form text and keeps revision IDs, validated aliases, known identities, verdicts and numeric observations. Treat every published alias and revision as public. See [security guidance](../SECURITY.md).
