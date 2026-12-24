# REASON review build

## Chad handoff

Save these instructions in the subject chat once. The subsequent request is **Chad, give me the REASON market read.**

> Use timestamped current Alpaca market data for SPY, DIA, QQQ and the six leveraged ETFs. Verify the regular session and quote time. Explain trend, counterevidence, exposure, gap risk and missing data. You cannot see my account. Return one raw JSON object matching reason.read.v1 in a separate copyable block. Use a unique read- ID, current UTC time and explicit expiry. Pick HOLD at zero or one eligible ETF at 1–75 integer percent of paper equity. A positive weight requests immediate entry with a 6% stop and 12% take from the app's activation ask. Never invent prices or times. With stale data or uncertain timing provide analysis only. For portfolio changes use the supplied private packet and its full schema.

The exact keys follow. Replace both timestamp placeholders with timezone-aware ISO 8601 strings and the ID with a fresh one. The assessment must contain 1–1800 characters. No extra keys. ID suffix is 1–64 ASCII letters, digits, underscores or hyphens. Paste within 15 minutes. Expiry must be after activation and at most 96 hours after generation.

```json
{"schema_version":"reason.read.v1","mode":"paper","card_id":"read-UNIQUE","generated_at":"UTC_NOW","expires_at":"UTC_EXPIRY","symbol":"HOLD","weight_pct":0,"assessment":"No new entries."}
```

HOLD replaces the prior card and suppresses new math entries through expiry. Existing broker exits persist and obsolete unfilled entries can be canceled. ETF choices are TQQQ, SQQQ, UPRO, SPXU, UDOW or SDOW. Positive compact reads require a flat account with no open orders. For portfolio decisions use Copy private account packet once and paste it into the trusted chat. That packet contains account information, a revision and a complete reason.trade-card.v1 schema. Never transmit keys or tokens. No public account endpoint or paid model call is involved.

Use only this inert fixture to test the paste path. It requires owner authentication and never writes a card or contacts the broker.

```json
{"schema_version":"reason.test.v1","mode":"paper","action":"validate"}
```

## Research result and boundaries

REASON_MOMENTUM defaults off. Leave it off. If enabled after review, an unexpired external card always takes precedence, including HOLD. After expiry the worker first reconciles pending entries. Math waits for a flat account without open orders, active regular session, enabled execution, resumed entries and usable quotes. It ranks aligned 5- and 20-session benchmark returns by absolute sum with a 2% minimum absolute 20-session move. It attempts a single 75% cash-funded position in the corresponding 3x daily ETF with 6% stop and 12% take. The worker allows overnight and weekend holdings. Bracket exits are GTC. Stops can gap, leveraged funds reset daily and a stopped worker cannot withdraw an outstanding entry. Pause and close-all are separate controls.

Replay with python -m reason.replay raw.json. Use Alpaca IEX 1Day raw data for all nine symbols from 2023-11-01 through 2024-12-31, keyed by symbol then NY session date with [open, high, low, close] values. The script adjusts three apparent reverse splits using the raw series discontinuities. Verify corporate actions independently before relying on the numbers. The full 252-session 2024 sample uses prior closes only, next open entries, whole shares, $100k starting equity, 10 bp slippage plus 1 bp fees each side, gap stops and adverse intrabar ordering. Benchmarks buy at the first open with entry cost. End values are marked to close.

| Series | Return | Worst daily drawdown |
| --- | ---: | ---: |
| Math, 24 entries | -35.50% | -43.25% |
| SPY | +23.99% | -8.40% |
| DIA | +13.30% | -6.08% |
| QQQ | +25.85% | -13.54% |

At 20 bp per side math lost 37.53% with a 44.67% drawdown. This is a single historical price-only sample. It excludes dividends, tax, idle interest, order queue, actual spread filters, partial fills and worker outages. Daily opens approximate fills. No evidence here supports outperformance. Require separate multi-regime out-of-sample and shadow evaluation before any activation.

## Release gates

1. Inspect only project reason-512120. Record API traffic split, immutable API and worker digests, worker service identity, bound paper account identifier, existing heartbeat, pause state, positions, order intents and cost baseline. Check Firestore and worker costs before enabling anything. Reconcile draft PR 19 on partial fills before trading.
2. Keep https://reason.directlinemedical.app as the origin. No DNS move proposed. Confirm Firebase authorized domains include reason.directlinemedical.app and reason-512120.firebaseapp.com. Verify the Google client allows the production origin and https://reason-512120.firebaseapp.com/__/auth/handler for the current popup flow. Check hosting routes for /api/**, /cloud.js, /sw.js and /healthz against the intended revision. The public /healthz returned a Google 404 and /health returned HTML during review.
3. Stage the immutable build without traffic, with isolated fixtures and execution disabled. Verify public config and anonymous 401. Owner tests sign-in directly on Safari and the installed PWA using secure handoff, then the inert fixture. Check sign-out, reconnect, expiry and stale UI. No credentials in chat. Run python -m pytest -q, python tests/smoke_http.py and python tests/mobile_cloud.py with Playwright Chromium installed.
4. Require Mike's review, cost clearance, real Safari verification, Firestore concurrency tests and order reconciliation before rollout. Keep entries paused. Avoid simultaneous old and new workers. Roll back by pausing entries, reconciling outstanding broker orders and restoring recorded digests and traffic. Preserve Firestore history and protective exits. Never switch to a live endpoint.
