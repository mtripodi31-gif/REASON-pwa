# Rollback plan

Rollback must not blindly restore an older worker while an order is uncertain.

1. Pause new entries and inspect Alpaca open orders/positions.
2. Reconcile every unresolved deterministic client order ID.
3. Stop the current worker and verify its lease expires; do not run two controllers.
4. Route Cloud Run to the recorded previous revision.
5. Restore the previous worker **image digest**, not a mutable tag.
6. Verify API/worker schema compatibility and owner authentication.
7. Start one worker, confirm heartbeat and fresh snapshot, then keep entries paused.
8. Resume only after paper account and protective exits reconcile.

Firestore changes on this branch are additive. Never delete audit/order-intent records during rollback.

The deployment scripts print an exact `gcloud run services update-traffic ... --to-revisions=<previous>=100` command after promotion. Record it with the image digest before changing the worker.

