# Production deployment checklist

- [ ] PR reviewed and explicit owner approval recorded.
- [ ] All CI tests/scans pass; no credentials in repository/history.
- [ ] Required P0 items in `REASON_1.0_STATUS.md` closed.
- [ ] Owner UID, paper account ID and least-privilege service accounts verified.
- [ ] Worker image pinned by digest; API/worker protocol compatibility verified.
- [ ] Previous Cloud Run revision and worker digest recorded.
- [ ] Firestore backup/export and migration rehearsal complete.
- [ ] Budget/log/image cleanup policies reviewed.
- [ ] Deploy new API with no traffic, run authenticated readiness, then promote.
- [ ] Start exactly one fenced worker after confirming old controller cannot restart.
- [ ] Complete controlled paper validation; never substitute a health endpoint for it.

