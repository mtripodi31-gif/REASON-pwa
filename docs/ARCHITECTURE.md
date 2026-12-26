# Architecture

The browser is an owner-only PWA. It authenticates with Firebase and calls a public Cloud Run shell whose private endpoints verify the Firebase ID token server-side. Browser Firestore access is denied. Cloud Run reads/writes durable state; it cannot place orders. A persistent singleton worker reads validated cards and uses only the bound Alpaca paper credentials.

Deterministic boundaries:

- `reason/intelligence.py`: completed-bar calculations and regime evidence.
- `reason/market_data.py`: bounded universe and intelligence snapshot assembly.
- `reason/risk.py`: mandatory mandate checks plus nullable owner policy.
- `reason/analytics.py`: replayable return/benchmark math.
- `reason/incidents.py`: health-state to incident derivation.
- `reason/ai.py`: disabled-by-default, explicit, idempotent paid-request boundary.
- `reason/cloud.py`: authentication, packets, card validation and controls.
- `reason/paper.py`: paper broker adapter and execution worker.

Paper broker writes are guarded by a renewable Firestore lease generation immediately before each external mutation. Entry notional is reserved transactionally until the order appears in the broker snapshot. Execution fills come from the paginated Alpaca activity ledger and advance a durable watermark only after a complete bounded read.

Replacement cards cancel obsolete unfilled entries first. Alpaca bracket exits remain held until the entry fills completely, so a partial entry is treated as unprotected: REASON pauses entries, persists a migration before canceling the remainder, waits for cancel acknowledgement, and then submits a deterministic OCO for the filled quantity. The migration survives restart and is not complete until the OCO is visible in a broker snapshot. Missing exit prices or later loss of the visible OCO fail closed.

AI output never talks to the worker or broker. Any future provider result must pass the same strict Trade Card validator as manual paste. The phone is observational/control UI only; closing it must not affect server operation.

Current data path is REST polling. Streaming is deferred until recovery semantics are proven. Cached intelligence is read from `system/intelligence_snapshot`; unavailable data is reported, never fabricated.

