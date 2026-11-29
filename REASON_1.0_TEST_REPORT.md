# REASON 1.0 release-candidate test report

Date: 2026-11-29

Local pytest: **82 passed**, one non-failing Starlette TestClient deprecation warning.

New coverage includes deterministic indicators, warm-up/unavailable values, incomplete/future-bar exclusion, evidence hash changes, tracked breadth/regime, bounded universe selection, leveraged exposure, optional risk policies, performance/drawdown/benchmarks, point-in-time cutoff, operational incidents, AI disablement/idempotency/caps/no-retry, stale/crossed prices, idle snapshot persistence, partial-fill idempotency, account revision drift, pause preservation, unresolved-order resume blocking, lost-lease fencing, durable cash reservations, atomic activation, protocol mismatch, protective-order role separation and immutable deployment contracts.

Existing simulator/cloud/worker tests continue to pass.

Not executed or not proven: Docker build (Docker is unavailable in this workspace; CI is configured to build and probe it), Firestore emulator concurrency, real Alpaca paper orders, bracket leg events, execution-activity pagination, actual network timeout, VM restart, Cloud deployment, iPhone Safari/VoiceOver/Web Push, provider AI call, vulnerability scan and production rollback. No live-money endpoint or credential was used.

