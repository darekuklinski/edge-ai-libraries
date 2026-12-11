# Web Write risk assessment

Assessment date: 2026-12-08.

**Recommendation: do not enable general-purpose web writing yet.** Risk is
**critical before safeguards** and remains high for arbitrary websites even
with them. Likelihood depends on the eventual destinations, credentials and
actions; this assessment assumes an LLM can use retrieved content and propose
outbound requests. No executor exists today.

| Risk | Impact | Essential safeguards |
|---|---|---|
| Prompt injection from pages or documents | The model sends private data or performs an attacker-directed action. | Treat retrieved content and model output as untrusted; enforce policy outside the model; require a human to approve the exact request. |
| Incorrect or irreversible actions | Wrong recipient, publication, deletion, purchase or other costly change. | Start with narrowly defined, low-impact operations; show destination and exact payload; block high-impact actions. |
| Data and credential leakage | Conversation content, documents, tokens or personal data reach third parties. | Data classification and minimization; explicit disclosure preview; scoped credentials in a vault; never let the model choose or expose secrets. |
| Unauthorized or redirected destination | Writes reach internal services or an attacker-controlled endpoint. | Admin-controlled destination, path and method allowlists; public-address validation and connection pinning, TLS verification, egress restrictions; disable redirects initially. |
| Excessive authority or compromised account | An attacker uses an approved account or administrator privileges to write. | Recheck authorization and policy immediately before sending; enforce per-action approval, session security and revocation; rate and spending limits. |
| Duplicate or uncertain execution | Retries repeat an action or users assume a failed response means no action occurred. | Idempotency keys where supported; no automatic retry after uncertain outcomes; reconcile with the destination and clearly mark unknown outcomes. |
| Audit exposure or tampering | Sensitive submitted data leaks, or actions cannot be investigated reliably. | Durable audit before sending, fail closed, restricted access, encryption, retention limits, tamper-evident records and alerting. Keep credentials out of logs even if payload logging is required. |

## Repository-specific gaps

- [web_policy.py](../app/web_policy.py) stores per-user write rules but does not
  enforce them. User-editable URL and phrase rules alone are not sufficient
  authorization for a write; the future executor needs independent
  administrator-controlled method, destination and action constraints.
- [roles.py](../app/roles.py) and [server.py](../app/server.py) give
  administrators all permissions. Decide explicitly whether Web Write should
  be an exception requiring separate approval even for admins.
- [web_write.py](../app/web_write.py) provides audit storage, not enforced
  audit-before-send or tamper resistance; its `sent` status alone would not
  prove the remote action succeeded. The admin view exposes only the latest
  100 entries.
- [chain.py](../app/chain.py) feeds retrieved web and document content to the
  model, making indirect prompt injection a central design concern. The
  existing [read-only fetcher](../app/read_only_web.py) has useful network
  protections, but they must be deliberately applied and tested for any write
  transport.

## Release gate

Define the supported destinations and actions first; implement an isolated,
default-deny executor with exact-payload human approval and durable auditing;
then test injection, authorization changes, DNS/redirect handling, duplicate
delivery, failures and sensitive-data leakage before a limited rollout.
