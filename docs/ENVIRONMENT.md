# Environment reference

| Variable | Component | Required | Purpose |
|---|---|---:|---|
| `GOOGLE_CLOUD_PROJECT` | API/worker | yes | Dedicated project (`reason-512120`) |
| `REASON_OWNER_EMAIL` | API | yes | Exact verified owner email |
| `REASON_OWNER_UID` | API | required for deployment | Pins the Firebase identity, not only email |
| `FIREBASE_WEB_API_KEY` | browser config | yes | Public Firebase web identifier, not a secret |
| `FIREBASE_WEB_APP_ID` | browser config | yes | Public Firebase app identifier |
| `REASON_ACCOUNT_ID` | API/worker | yes | Exact Alpaca paper account UUID |
| `ALPACA_PAPER_KEY` | local test only | no | Prefer Secret Manager in cloud |
| `ALPACA_PAPER_SECRET` | local test only | no | Prefer Secret Manager in cloud |
| `REASON_MARKET_DATA_FEED` | worker | no | Defaults to `iex`; never claim consolidated data |
| `REASON_EXECUTION_ENABLED` | worker | yes | Must be exactly `true` to start paper worker |
| `LOG_LEVEL` | worker | no | Sanitized logging level |
| `REASON_BUILD_SHA` | API/worker | deployment supplied | Exact Git commit shown in health/heartbeat diagnostics |

Reserved future AI settings must be server-only: provider key secret name, `AI_ENABLED=false`, allowlisted profile/model mappings, prices with verification date, maximum input/output tokens, per-request cap and monthly cap. Never expose provider credentials or permit a browser-selected arbitrary model.

