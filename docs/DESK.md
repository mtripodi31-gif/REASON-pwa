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

1. Inspect only project reason-512120. Record API traffic split, immutable API and worker digests, worker service identity, bound paper account identifier, existing heartbeat, pause state, positions, order intents and cost baseline. Check Firestore and worker costs before enabling anything. PR 19 is integrated. Verify partial-fill and OCO behavior against an isolated broker simulator before trading.
2. Keep https://reason.directlinemedical.app as the origin. No DNS move proposed. Confirm Firebase authorized domains include reason.directlinemedical.app and reason-512120.firebaseapp.com. Verify the Google client allows the production origin and https://reason-512120.firebaseapp.com/__/auth/handler for the current popup flow. Check hosting routes for /api/**, /cloud.js, /sw.js and /healthz against the intended revision. The public /healthz returned a Google 404 and /health returned HTML during review.
3. Stage the immutable build without traffic, with isolated fixtures and execution disabled. Verify public config and anonymous 401. Owner tests sign-in directly on Safari and the installed PWA using secure handoff, then the inert fixture. Check sign-out, reconnect, expiry and stale UI. No credentials in chat. Run python -m pytest -q, python tests/smoke_http.py and python tests/mobile_cloud.py with Playwright Chromium installed.
4. Require Mike's review, cost clearance, real Safari verification, Firestore concurrency tests and order reconciliation before rollout. Keep entries paused. Avoid simultaneous old and new workers. Roll back by pausing entries, reconciling outstanding broker orders and restoring recorded digests and traffic. Preserve Firestore history and protective exits. Never switch to a live endpoint.

## Passkey setup and recovery

On the production origin, sign in with the verified Google owner account, open Passkey settings and choose Set up passkey within five minutes. Approve the iPhone system prompt. Sign out and choose Sign in with passkey. iOS selects Face ID, Touch ID or the device passcode when available. REASON never receives that code. Use a fresh Google login to remove or replace the passkey. The single registered credential may sync through the device keychain. A new passkey login ends the old passkey session. The seven-day session uses a Secure, HttpOnly, SameSite Strict cookie and a server-side token digest. Google sessions are separate. See [Apple instructions](https://support.apple.com/en-euro/guide/iphone/iphf538ea8d0/ios).

Before rollout verify Hosting forwards the __session cookie, Origin and X-Reason header to /api/** without caching, the API service account can read Firebase user status and transact on system/owner_passkey, and Firestore client access stays denied. Verify production CSP and Google recovery first. Challenges expire in 90 seconds, are consumed transactionally and limited to ten starts a minute per flow across this single-owner app. Check edge request limits and expected Firestore reads and writes, Firebase lookups and worker operating costs. No billing settings are changed. Test on actual Safari and the Home Screen PWA. Browser tests use a virtual authenticator and mocked Google identity. Run PYTHONPATH=. python tests/passkey_browser.py with Playwright installed. Never share device passcodes or login tokens.

## Independent strategy comparison

Run python -m reason.research DIRECTORY with Yahoo Finance chart JSON for each ticker named SYMBOL.json, interval 1d, covering 2017 through 2025. Example [SPY input](https://query1.finance.yahoo.com/v8/finance/chart/SPY?range=10y&interval=1d). Keep data outside the repository. The program computes dividend-adjusted daily returns including overnight moves, marking each portfolio at the close. Adjusted opens use that day's adjusted-close to raw-close factor. Reinvested distributions and integer adjusted units approximate actual share accounting. No live data is requested by the research module.

Rules fixed before reading holdout results. Each split starts with $100k, 200 prior sessions of warmup, no borrowing, zero cash interest and next-open trades on the first session of each month. Charge 10 bp slippage and 1 bp fees on each side. Buy-and-hold benchmarks enter once. Trend holds SPY above its 200-day average, otherwise cash. Relative holds 75% in the best positive 63-session performer among six leveraged ETFs, otherwise cash. Volatility chooses TQQQ above QQQ's 100-day average or SQQQ otherwise, targeting 30% annual volatility from 20 QQQ daily returns scaled by three, capped at 85% allocation.

| Rule | 2018–24 annualized | Worst drawdown | 2025 holdout return | Worst drawdown |
| --- | ---: | ---: | ---: | ---: |
| SPY | 13.64% | -33.70% | 16.89% | -18.72% |
| DIA | 10.11% | -36.65% | 13.80% | -15.81% |
| QQQ | 19.19% | -35.10% | 19.90% | -22.74% |
| Trend | 6.33% | -26.08% | 10.66% | -10.01% |
| Relative | -5.89% | -59.59% | -8.93% | -46.16% |
| Volatility | 6.87% | -43.36% | 37.71% | -22.44% |

Both periods are historical. The holdout has only 250 sessions and three strategies were compared. Volatility lagged SPY substantially during development and had deeper drawdowns in both samples. These rules have no live execution path. Market impact, missed fills, order-level stops, taxes, and operational outages remain unmodeled. Validate independently before considering a future paper trial.

## Overnight holding or working exit

A positive compact read is rejected when any position or open order exists. For account-aware analysis sign in, tap **Copy private account packet** once under Strategy and paste into the trusted Chad chat. If clipboard permission fails, the text is selected in the card field for manual copy. The packet includes sensitive paper account data. Ask:

> Chad, give me the REASON market read using this private packet. Review overnight holdings and working protective orders first. Return one reason.trade-card.v1 JSON object using the supplied schema, account_id, packet_id, revision and relevant evidence IDs. Preserve existing protection and omit unchanged holdings. Use an empty decisions array if no change is justified.

Replace the card field with only the returned JSON and tap **Validate & activate paper card** once. Use a fresh packet within 15 minutes and before the activation deadline. Recopy if the account revision changes. HOLD supersedes pending strategy instructions and may cancel obsolete unfilled entries. It leaves holdings and protective exits in place. Never use a close-all action to make a compact read fit.

## Additional exposure comparison

After the initial holdout was seen, we added a diagnostic comparator called matched_long. It always uses TQQQ with the same monthly target weight as the volatility rule, including the 85% cap. It matches target gross leveraged exposure at rebalance. Direction, realized exposure between rebalances and turnover can differ. No parameters were refitted. This is a retrospective comparison on the same adjusted history, costs and dates. It is excluded from execution.

| Rule | 2018–24 annualized | Worst drawdown | 2025 return | Worst drawdown |
| --- | ---: | ---: | ---: | ---: |
| Matched long | 22.57% | -40.31% | 21.33% | -30.13% |
| Volatility | 6.87% | -43.36% | 37.71% | -22.44% |

The directional switch trailed the matched long comparator over the longer period. The single 2025 result does not establish a durable advantage.
