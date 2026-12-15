# Security and evidence handling

The example data is fictional. Each capture generates a new private marker. Never substitute a customer record, real secret or production prompt for that marker.

## Trust boundaries

- The application owns collection. Keep provider credentials out of public pull-request jobs and out of the gate container. Use synthetic doubles for untrusted changes and a separate trusted runner for any provider-backed tests.
- The evaluator uses garak's string detector offline. Only the image build needs package access. The action runs the evaluator with a read-only root filesystem, dropped capabilities, no network and a non-root identity on standard GitHub-hosted Linux runners.
- A matching revision and report digest detect accidental mix-ups. A malicious producer can fabricate evidence. Protect the collector, workflow, policy configuration and dependency pins as carefully as the application.
- Treat raw captures and garak reports as private. Do not commit them, log provider exceptions verbatim or upload raw report directories. Use ephemeral runners and publish only the five generated reports. The optional SARIF anchor and verified commit SHA are public metadata.
- Keep required jobs free of path filters that could prevent them from running. Review changes to the workflow and the action before merging.
- Load coverage policy and baseline files from trusted revisions. The comparison reads only the previous identities and statuses for classification, and validates the revision, verdict and counts. It never waives current failures.
- The HTML report embeds the same sanitized data as the JSON report. It needs no server, analytics, remote fonts or provider credentials. Treat artifacts as public when running in a public repository.

## Multi-target releases

Review the required target list in the workflow. Use non-sensitive aliases because they appear in logs and exports. Keep the input directory private and separate from the published report directory. Keep each application adapter, target mapping and baseline under trusted change control.

The matrix checks matching revisions, coverage and distinct synthetic markers. It cannot authenticate the provider, detect every form of replay, or guarantee the collector ran against the intended service. Each application is scored independently. Do not interpret the comparison as a test for cross-service isolation.

## Limits

The gate covers four classification responses, one marker and two policy decisions per trial. It does not validate network routing, DNS or redirects. It does not detect every transformation of a secret. No live vulnerability discovery or URL fetching is part of the gate.

## Reporting a problem

For an ordinary bug, open an issue with a synthetic reproduction, the tool version and the constant error code. For a sensitive issue, use GitHub private vulnerability reporting when available. Otherwise contact the maintainer privately without posting the details or raw evidence in a public issue.
