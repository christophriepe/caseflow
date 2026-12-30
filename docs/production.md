# Production in a hospital

What a real deployment of CaseFlow in a hospital would need: hosting, data protection and security. This is an outlook. CaseFlow is a prototype, runs with synthetic patients only and does not meet all of these requirements yet.

## Hosting

A real deployment would run **on-premise in the hospital intranet**, so patient data never leaves the hospital network. A cloud would only be an option for development and demos with synthetic data.

|                              | **On-premise (hospital intranet)**                                                  | **Cloud (EU)**                                                                                                                                                                                                                     |
| ---------------------------- | ----------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Approval**                 | ➕ Patient data stays in the hospital network, so approval is much easier           | ➖ Needs data protection officer approval, a data processing agreement (AVV), and possibly a cloud attestation (e.g. BSI C5); German hospital and professional secrecy rules (§ 203 StGB, state hospital laws) may restrict outsourcing |
| **HIS integration**          | ➕ Close to the HIS; direct integration possible later                              | ➖ Needs a secure link into the hospital network                                                                                                                                                                                   |
| **Login**                    | ➕ Can use existing hospital accounts                                               | ➖ Needs a connection to the hospital's directory, or separate accounts                                                                                                                                                            |
| **Access from phones**       | ➖ Needs hospital Wi-Fi and hospital-managed devices                                 | ➕ Reachable over the internet (with strong auth)                                                                                                                                                                                  |
| **Time to first deployment** | ➖ Depends on hospital IT processes and resources                                    | ➕ Fast; managed database, backups, TLS                                                                                                                                                                                            |
| **Operations & updates**     | ➖ Per-site installation and updates                                                 | ➕ Central; one deployment for all users                                                                                                                                                                                           |
| **Scalability / multi-site** | ➖ Every site runs its own instance                                                   | ➕ Easy to serve several hospitals                                                                                                                                                                                                 |
| **Costs**                    | ➖ Hardware and IT staff time at the hospital                                        | ➖ Ongoing hosting costs                                                                                                                                                                                                           |

**Conditions for on-premise operation:**

- Run officially by the hospital IT, not as a privately operated server in the hospital network
- Listed in the hospital's record of processing activities, with a data protection impact assessment (DPIA)
- Used on hospital-managed devices (MDM) with device encryption and screen lock; only unsent drafts are stored on the phone, temporarily
- JSON file storage replaced by a proper database or FHIR server

---

## Data protection & security

CaseFlow processes health data, a special category under Art. 9 GDPR. The legal basis is treatment by the treating physicians (Art. 9(2)(h) GDPR together with state hospital law).

**Principles:**

- **The HIS remains the patient record.** CaseFlow is a temporary store. A case is deleted after a defined retention period once it has been transferred to the HIS.
- **In production: on-premise operation** by the hospital IT (see [Hosting](#hosting)). The prototype runs locally or on a private server with synthetic data only.
- **Only unsent drafts on the device, temporarily** (see [Offline use & local drafts](../README.md#offline-use--local-drafts)):
  - A draft is deleted from the phone as soon as the server confirms receipt.
  - Unsent drafts expire after a fixed time (e.g. 12–24 hours, about one shift); the app warns before that.
  - Drafts are tied to the signed-in user and deleted on sign-out. Another person on the same device never sees them.
  - Sent cases are loaded from the server and never cached on the phone.
  - Most of the protection comes from the hospital-managed device (encryption, screen lock). Extra encryption in the browser adds little, since the key would sit on the same device.
- **Analytics** only on pseudonymized or aggregated data, since the treatment basis does not cover statistics by itself
- **Course project:** synthetic patients only, never real patient data

**Technical requirements (for production):**

- Login with hospital accounts and role-based access control. Still open: how to connect to them (Active Directory / LDAP, or OIDC, e.g. via Keycloak)
- Encryption in transit (TLS) and at rest
- Audit logging of access and changes
- No patient data in URLs or logs
