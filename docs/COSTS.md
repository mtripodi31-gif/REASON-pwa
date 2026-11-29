# Cost controls

No resources are provisioned by this branch. Expected single-owner baseline remains roughly $20–30/month, subject to actual Google Cloud billing:

- Persistent e2-small worker: likely largest compute charge.
- Cloud NAT/networking: inspect carefully; a continuously billed gateway can dominate a small system.
- Cloud Run: request-based and low at this usage.
- Firestore/Secret Manager/Artifact Registry/logging: normally low, but unbounded retention and images can accumulate.

Before deployment: enable budget alerts, label resources, set Artifact Registry cleanup, set log retention, review Firestore read cadence, and compare VM/NAT cost to a managed singleton alternative. Do not add paid data vendors without owner approval.

AI remains $0 while disabled. The gateway needs verified, dated official price entries before it can be enabled; estimates are upper bounds, not promises. Manual ChatGPT copy/paste remains supported.

