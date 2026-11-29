# Security review

Implemented controls: paper-only host, exact account binding, Google-only verified owner, optional UID pin, revoked-token verification, backend-only Firestore, Secret Manager, strict Pydantic input, 128 KiB request bound, no-store, CSP, no broker credential redirects, deterministic order IDs, sanitized API errors and no automatic AI.

Open findings:

1. Make owner UID mandatory in cloud deployment.
2. Add rate limiting and alerts for repeated authentication/control failures.
3. Add Firestore emulator tests for atomic activation, reservations and lease fencing.
4. Pin container base/actions by digest and add dependency, secret, SAST and image scans.
5. Add HSTS at the custom-domain edge and a restrictive Permissions-Policy.
6. Validate real nested Alpaca bracket/OCO payloads without placing live-money orders.
7. Confirm GitHub repository is private. Do not change visibility automatically.

External headlines, pasted analysis and model text are untrusted evidence, never instructions. No medical data belongs in this project.

