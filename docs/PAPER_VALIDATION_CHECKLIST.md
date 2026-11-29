# Controlled Alpaca paper validation

- [ ] Verify account UUID, $100k reset state and PAPER banner in both systems.
- [ ] Verify worker heartbeat/build/digest, fresh broker snapshot and regular market session.
- [ ] Activate one small liquid-symbol card with coherent stop/take.
- [ ] Confirm exactly one deterministic parent order and correct broker-resident legs.
- [ ] Exercise partial fill, cancel, restart and reconciliation without duplicate order.
- [ ] Confirm pause preserves exits and blocks increased exposure.
- [ ] Create a controlled unknown/timeout simulation; confirm pause and no retry.
- [ ] Replace a card; verify obsolete entry handling and exit coverage.
- [ ] Run close-all; verify state remains pending until broker is flat.
- [ ] Compare REASON fills/orders/positions with Alpaca and retain diagnostics.
- [ ] Observe through at least several sessions before unattended paper operation.

