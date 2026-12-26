# REASON paper execution — 1.0 release-candidate notes

This branch has not been deployed. Read `REASON_1.0_STATUS.md`, `docs/PRODUCTION_CHECKLIST.md`, and `docs/ROLLBACK.md` before any owner-authorized deployment.

Project: `reason-512120` • Region: `us-central1` • Owner: `tripodi@directlinemedical.app`

## What this release does

- Keeps owner-only Google sign-in, server-only Firestore access and the dedicated Alpaca PAPER account binding.
- Adds Alpaca IEX stock snapshots to exported market-call packets, labeled as a single-exchange feed. Missing news, social search, consolidated indicators and benchmark history remain explicit.
- Validates and automatically activates complete `reason.trade-card.v1` cards. Cards are paper-only, regular-session, long-only, whole-share and cash-only. Long inverse/leveraged ETFs are supported. Existing shorts can be closed to zero but cannot be enlarged or flipped long in one card.
- Runs one persistent e2-small Compute Engine worker independently of the phone. It uses a Firestore lease, 10-second loop, deterministic Alpaca client order IDs and durable order intents.
- Submits new/increased long exposure as paper bracket limit orders with broker-resident stop and take-profit legs. A network timeout becomes `UNKNOWN`; the worker reconciles by client ID and pauses new entries instead of sending a fresh order.
- Adds Pause entries, Resume and confirmation-protected Close all. Pause allows risk-reducing orders. Close all cancels only REASON-owned orders and closes inherited long and short paper positions; it never silently cancels manual orders.
- Records recent REASON fills, worker events, sanitized errors and order uncertainty for copyable diagnostics.
- Makes no scheduled or automatic paid AI calls. **Ask AI remains disconnected and costs nothing.**

Live-money endpoints, live credentials, options and crypto are absent. The API cannot submit an order itself; verify the API and worker secret permissions separately before release.

## Offline acceptance

Run `bash deploy/fixture-smoke.sh` after installing development dependencies. It uses an in-memory API, simulated next-session clock, existing holding and protective exit. No broker connectivity, Firebase identity, Firestore, hosting, worker provision or deployment is involved. Use [the release checklist](docs/PRODUCTION_CHECKLIST.md) before considering any live action. Cost and current deployment require authorized inspection.

Do not use buying power as the budget. Validation counts retained long holdings, pending limit buys and targets against equity. Inherited shorts should be transitioned to zero explicitly; REASON does not treat their proceeds as free long-only cash.

## Current boundaries

- IEX is one exchange rather than the consolidated market. Deterministic completed-bar calculations now exist, but their scheduled cloud refresher has not been deployed or integration-tested. Streaming, licensed social data, durable benchmark curves and push delivery remain future work.
- Executable cards are regular-session only. Orders may remain unfilled; target weights are instructions, not guaranteed fills.
- New/increased positions get bracket exits. Imported holdings remain inherited unless a later card changes them. Release 0.3 never invents exits for imported holdings.
- Partial/final fills are reconciled from Alpaca execution activities with a durable cursor. A partially filled REASON bracket is canceled through a restart-safe migration and the filled quantity receives a deterministic OCO only after cancel acknowledgement. This remains mock-verified only; controlled Alpaca paper testing is required before unattended use. Imported/manual quantities are never silently adopted into that exit plan.
- Firestore leasing plus deterministic client IDs reduce duplicate risk; they cannot create mathematical exactly-once delivery across a broker boundary.
- The worker VM is a single point of interruption. Broker-resident bracket legs continue at Alpaca, but unsubmitted conditional entries depend on the worker.

## Recovery and diagnostics

If the dashboard says **WORKER STOPPED / STALE**, copy diagnostics and inspect:

```bash
gcloud compute instances get-serial-port-output reason-worker-1 \
  --project=reason-512120 \
  --zone=us-central1-a \
  --port=1 | tail -n 120
```

Do not reset a worker during diagnosis. Follow [rollback](docs/ROLLBACK.md) and reconcile any open orders first.

An `ORDER UNCERTAIN` error automatically pauses new entries. Check Alpaca using the displayed client order ID before resuming. Never create a replacement manually until the original ID is reconciled.

## Verification

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt -r requirements-cloud.txt
.venv/bin/python -m pytest -q
.venv/bin/python tests/smoke_http.py
node --input-type=module --check < cloud-web/cloud.js
for file in deploy/*.sh; do bash -n "$file" || exit 1; done
bash deploy/fixture-smoke.sh
```

Local tests use injected identity, storage, market and broker fakes. They never touch Alpaca, Google Cloud or Direct Line. Real paper-order behavior must be verified with the controlled lifecycle after deployment.
