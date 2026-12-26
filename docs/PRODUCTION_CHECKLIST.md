# Release review

## Safe local path

With development dependencies installed, run `bash deploy/fixture-smoke.sh`. It accepts no options and runs only an in-process FastAPI fixture with fake identity, storage, clock and broker. It opens no listening port. Use `python -m pytest -q` for the full suite. The two former release entry points, paper-execution.sh and refresh-api-only.sh, reject empty arguments, --no-traffic, --release and --promote. Their sole supported mode is offline review, for example `bash deploy/paper-execution.sh --check-plan /outside/repository/plan.json`. Neither script has any cloud operations. A successful check means only that the checklist has the expected shape.

The production bootstrap, account connection and Firebase configuration helpers require explicit production arguments. They can modify IAM, paid resources, credentials, routes or data access. Never use them for preview or routine upgrades. Public health confirms liveness only. A tagged no-traffic revision may still use production credentials, Firestore and billing.

## Gates before promotion

1. Inspect only reason-512120 with authorized read access. Capture actual traffic percentages and tags, immutable API and worker image digests, startup configuration, paused state, lease, rollback owner, secret version references and costs. Verify the dedicated Alpaca PAPER ID, paper-only host and least-privilege IAM. Keep secrets out of the plan. Obtain owner review of the exact commit, projected cost and rollback before any production mutation.
2. Check CI and independent acceptance. Rehearse [rollback](ROLLBACK.md). Confirm data compatibility, backups, authorization, broker-held exits, order reconciliation, single controller and a persistent entry pause. No migration, worker replacement, new billing or automatic enablement is bundled with the API.
3. A separate approved, reversible origin test is needed before general release. Use an owner-only routing mechanism on https://reason.directlinemedical.app with an isolated fixture backend, no broker bindings and no production data writes. Verify real iPhone Safari and installed Home Screen Google recovery, passkey enrollment, reentry, logout and removal at that exact origin. A revision URL cannot validate this relying party. If isolated owner routing is unavailable, stop and design it before promotion. Remove test routing and credentials afterward.
4. Confirm authenticated readiness, anonymous account denial, correct build and protocol, Firebase origin and cookie handling, worker compatibility and rollback readiness. Record owner approval separately. No script here implements promotion. Keep execution and momentum off. Any worker change or future activation needs separate explicit owner approval and validation.

## Offline plan schema

Keep the JSON outside the checkout. Use project `reason-512120`, origin `https://reason.directlinemedical.app`, commit equal to the clean checkout HEAD, protocol `reason.paper-protocol.v1`, execution and momentum both false. Provide candidate_image, previous_api_image and previous_worker_image as full immutable REASON registry digest references. Supply traffic as the previous revision-to-percentage mapping totaling 100. Include evidence for every key in `deploy/review_plan.py` CHECKS with fields commit, origin and ref. Use opaque review record IDs of 6–100 letters, numbers, underscores or hyphens. See the synthetic structure in tests/test_deployment_contract.py. Reviewers must independently authenticate every record. Test data, a green build and public health are insufficient for release.

## Zero-cost private browser rehearsal

Preflight on an isolated checkout with Python 3.12, requirements-dev.txt, Python Playwright and a trusted Chromium binary already installed. Run from the repository root with CHROMIUM_PATH set to the absolute executable path.

```bash
bash deploy/private-fixture.sh
```

The runner accepts no deployment arguments. It creates a disposable home, clears inherited credentials, disables service workers and intercepts browser requests inside a fresh context. https://reason-fixture.test exists only inside that process. No DNS record, certificate, port, tunnel or public test login is created. The FastAPI fixture blocks outbound connections and binds, serves synthetic identity and paper data from memory, and tests the separate relying party with a virtual authenticator. The overnight smoke runs separately without network credentials. Browser exit discards credentials and state. The shell removes its temporary directory on exit. No cloud resources, recurring services or production routes are involved. Incremental cloud cost cap is $0.

This exercises browser mechanics only. Do not send the reserved test URL to an iPhone. A physical phone needs an independently isolated HTTPS origin with trusted TLS and owner-only access. No such endpoint is verified here. Seek approval solely to inspect an existing private HTTPS route between Mike's Mac and iPhone for zero-cost suitability. Require dedicated hostname, existing device-only access restrictions, no public sharing and no production cookies, identity or data. Stop if anything requires provisioning, trust changes or charges. Never forward this simulated-login runner to a network. Any future phone fixture needs a separate authenticated entry gate and an expiring sandbox. Shut it down and remove test credentials and local PWA state after the test.

If safe origin isolation is unavailable, defer exact-origin validation to a separately approved controlled release with execution disabled, the existing worker safely reconciled and an immediate rollback available. Mike would enroll once at https://reason.directlinemedical.app in Safari, sign out and verify reentry in Safari and the installed Home Screen app. Keep activation separately gated. This alternative requires explicit owner approval of the revised release sequence before any traffic change.
