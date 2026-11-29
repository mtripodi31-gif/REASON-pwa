# REASON 1.0 release-candidate status

Updated: 2026-11-29. Base audited: `main` at `17f73c1`.

## Verdict

This branch is a meaningful 1.0 foundation, **not production-ready and not yet paper-trading-ready for unattended use**. It has not been deployed and has made no Alpaca, Google Cloud, or paid AI calls. The decisive remaining work is Firestore concurrency proof, close-all acknowledgement, controlled bracket/OCO lifecycle validation, and deployed paper recovery testing.

## Completed on this branch

- Deterministic completed-bar intelligence: SMA, EMA, Wilder RSI, MACD, Wilder ATR, VWAP, relative volume, returns, rolling ranges, tracked-universe breadth and explainable regime labels.
- Explicit Alpaca/IEX provenance, non-consolidated limitation labels, bounded historical-bar pagination, full-payload evidence hashes, and prioritized 30-symbol universe selection.
- Execution reference freshness/crossed-quote rejection and broker-state revision recheck at card activation.
- Shared semantic entry validation: conditional prices are mandatory; immediate entries cannot carry a price; conditional entry must sit between stop and take.
- Independent risk analysis for cash-only gross exposure, leveraged/inverse effective exposure, optional position/order/spread/freshness controls. Optional values default to `null`/unenforced.
- Performance math for returns, drawdown, Sharpe, Sortino, win rate, aligned benchmark comparison and point-in-time replay cutoff.
- Server-computed operational ages and session-aware incident severity foundation.
- Fill activities are consumed in ascending, bounded pages using Alpaca activity IDs as a durable cursor. Immutable activity IDs make crash/replay idempotent; idle ticks persist broker snapshots.
- Trade Card activation preserves owner/risk/uncertainty pauses. Resume is blocked while an order intent is unresolved.
- Firestore activation/control updates are transactional. Worker writes carry a renewable lease generation, recheck fencing immediately before broker writes, and reserve entry cash durably until Alpaca exposes the order.
- API and worker publish an explicit protocol/build identity; mismatches become critical incidents. Deployment scripts use commit tags resolved to immutable image digests.
- Cloud Run scripts deploy a tagged no-traffic candidate, verify its public health/protocol response, then promote the exact revision and print the prior-revision rollback command.
- Replacement cards cancel obsolete unfilled entry orders and wait for broker disappearance before submitting.
- Because Alpaca holds bracket exits until the entry is completely filled, a partial bracket entry pauses new exposure, durably records a migration, cancels the remaining parent, waits for broker acknowledgement, and submits a deterministic OCO for the filled shares. Restart recovery retries the cancel safely, discovers terminal partials, and never reports protection restored until the OCO is visible in the broker snapshot. Lost protection fails closed.
- Close-all remains pending until a later broker snapshot verifies flat instead of claiming completion at submission.
- Provider-abstracted AI gateway foundation with explicit enablement, server profiles, upper-bound cost estimation, idempotency, monthly cap and no automatic retry. It is not connected to a paid provider.
- iPhone UI consumes server-derived incidents; offline commands disable and no command queue/replay was added.

## Partially complete

- Historical bars and intelligence calculations exist, but no separately scheduled deployed intelligence refresher has been validated. Packets consume a cached `system/intelligence_snapshot` when present and declare it missing otherwise.
- Analytics functions exist, but the durable portfolio/benchmark observation ledger and dashboard charts are not complete.
- Partial-fill/OCO migration is implemented against mocked Alpaca contracts, but real paper behavior, visibility timing, cancel races and bracket leg shapes remain unproven.
- AI request controls are implemented and tested with fakes. A real provider, verified model/pricing configuration, Secret Manager wiring and UI confirmation are intentionally disabled.
- Operational incidents are derived and visible in-app. Web Push/email delivery and independent external heartbeat evaluation are not implemented.

## Remaining P0 work

1. Firestore-emulator concurrency tests for transactional activation, cash reservations and lease takeover.
2. Validate bracket/OCO partial-fill migration and visibility timing against controlled Alpaca paper orders; do not infer success from mocks.
3. Complete protective-exit resizing for later position reductions and unexpected OCO cancellation/rejection recovery.
4. Close-all cancellation acknowledgement, fractional-position contract validation and verified-flat integration test.
5. Exercise the no-traffic/candidate promotion and rollback against the actual Google project.
6. Gated deployed lifecycle against the dedicated Alpaca paper account.

## Verification

- 88 pytest tests passed locally.
- HTTP smoke, JavaScript syntax, Python compile, shell syntax and Docker build remain required in final CI verification.
- No tests failed in the last local pytest run.
- One dependency warning remains: Starlette TestClient reports its httpx compatibility layer as deprecated.

Mocks do not prove Firestore transaction behavior, Alpaca bracket behavior, network recovery, iPhone Web Push, or a healthy deployed worker.

## Architecture decisions

- Paper-only, long-only, cash-only remains a hard mandate. Approved inverse ETFs express negative directional exposure without direct shorting.
- Deterministic arithmetic and risk checks remain outside AI.
- IEX is always labeled non-consolidated.
- Manual packet/card workflow remains the zero-paid-AI default.
- Paid AI can only be an explicit owner action; background code has no AI provider path.
- No new numerical portfolio cap is silently imposed. Optional controls require owner configuration.

## Security findings

Owner verification, Google provider enforcement, denied browser Firestore access, Secret Manager usage, no-store responses and broker-host allowlists are strong. Remaining material gaps are required UID pinning in deployment, server rate limiting, immutable supply-chain pins, vulnerability/secret scanning, Firestore transaction tests and repository privacy confirmation. Recommendation: keep the repository private.

## Estimated costs

Baseline target remains approximately $20–30/month, but this must be checked against the actual billing export. The persistent VM and Cloud NAT/network egress are likely dominant. Cloud Run, Firestore and logs should stay low at single-owner traffic. AI cost is $0 while disabled; real prices must be verified from official provider documentation immediately before configuration.

## Required owner actions

- Review this PR; do not merge or deploy yet.
- Decide optional risk-policy values only after observing advisory reports.
- Confirm repository privacy and Google Cloud budget alerts.
- After P0 completion, authorize a controlled deployment and execute the paper validation checklist.

## Readiness

- Production deployment readiness: **NO**.
- Unattended paper execution readiness: **NO**.
- Local review/test readiness: **YES**.

