# REASON PWA

Private trading desk for REASON. Owner: `tripodi@directlinemedical.app`. Dedicated Google project: `reason-512120`.

## REASON 1.0 release-candidate branch

This repository now includes deterministic completed-bar intelligence, independent risk and performance math, server-derived operational incidents, stricter Trade Card/account freshness checks, partial-fill observations and a disabled-by-default owner-triggered AI gateway foundation. See [REASON_1.0_STATUS.md](REASON_1.0_STATUS.md) for the honest readiness verdict.

**Do not deploy this branch as unattended paper execution yet.** Local tests do not prove Firestore concurrency, Alpaca bracket behavior or deployed recovery. No live-money support exists.

## Operations visibility 0.4

The owner dashboard now polls authenticated status every 30 seconds while visible, refreshes when reopened, and offers a Check now action. An in-app operational alert panel distinguishes a stale/stopped worker, missing credentials, stale broker snapshot, entry pause, close-all pending, and uncertain broker orders. It shows status age and explicitly marks that push/email delivery is not present. Alerts are derived from the existing authorized status API; this phase does not change order execution, AI billing, or the broker account. No automatic orders or AI calls are triggered by polling.

## Paper execution 0.3

Google owner sign-in, Firestore state, IEX-evidence packet export, automatically activated Trade Cards and a persistent **Alpaca PAPER-only** worker. Paid AI remains manual-only and disconnected. New/increased paper positions use deterministic bracket limit orders with broker-resident stop/take exits; pause, resume, close-all, fills, activity and diagnostics are visible in the PWA.

Run `bash deploy/fixture-smoke.sh` with the development dependencies installed for an offline overnight-holding acceptance test. The release scripts are offline checklist validators. See [review gates](docs/PRODUCTION_CHECKLIST.md), [recovery](docs/ROLLBACK.md) and [Chad instructions](docs/DESK.md). Never use production configuration helpers for staging.

## Local simulation preview 0.1

Requires Python 3.12+:

```bash
bash run-preview.sh
```

Open the local URL printed by the launcher and use its preview access code. Click Load demo, then Validate & activate to exercise simulated entries, fills, retained exits, pause/resume and close-all. The fictional $100,000 account and prices are not market evidence. Ctrl+C stops this local worker; account state persists in the ignored data directory.

The local simulator is separate from the cloud implementation. It uses SQLite and a process-local loop; it cannot connect to Alpaca or run as Cloud Run's production API. Its asset set and immediate/above/below/stop/take rules are intentionally limited. Its successful tests do not establish production broker exactly-once execution, distributed worker safety, or investment returns.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt -r requirements-cloud.txt
.venv/bin/python -m pytest -q
.venv/bin/python tests/smoke_http.py
```

See [BUILD_SPECIFICATION.md](BUILD_SPECIFICATION.md) for the agreed design and [TEST_REPORT.md](TEST_REPORT.md) for verification scope. The repository contains no live-money broker integration, secrets or automatic deployment workflow.
