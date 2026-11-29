# Firestore schema and migration notes

Browser rules deny all direct access. Only authorized backend identities access these collections.

- `system/control`: pause, close-all and generation state.
- `system/worker`: heartbeat/build state.
- `system/worker_lease`: current owner, generation and expiry.
- `system/paper_snapshot`: last broker truth; `pre_submission` identifies a snapshot taken before mutations.
- `system/intelligence_snapshot`: versioned deterministic evidence cache.
- `system/active_card`: currently evaluated validated card.
- `packets`, `cards`: immutable decision inputs and activation audit.
- `order_intents`: deterministic broker-write intent and reconciliation state.
- `system/cash_reservations`: transactionally fenced notional reserved between intent creation and broker visibility.
- `system/execution_cursor`: last completely processed Alpaca activity ID plus the initial bounded bootstrap timestamp.
- `system/protection_migrations`: durable partial-bracket cancel/OCO migration state, including source entry, filled quantity, exits and protective client order ID.
- `fills`: immutable execution-activity records keyed from Alpaca activity IDs.
- `events`, `errors`: append-only operational audit.
- `ai_requests`: explicit idempotent request records. No full secret or bearer token.

This branch adds fields without destructive migration. Older records remain readable. Deploying code before schema completion is not approved. Risk policies, analytics observations and incidents require versioned documents and emulator-tested idempotent migrations. Add TTL policies only to derived/ephemeral records after confirming legal/audit retention needs; never expire unresolved order intents, active cash reservations, execution cursors or incomplete protection migrations automatically.

