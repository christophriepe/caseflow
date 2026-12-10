# Backend backlog

Known problems and proposed solutions that are not scheduled yet. Newest first. When an item is done, delete it here and describe the result in the [README](README.md).

---

## 1. Concurrent edits silently overwrite each other

**Status:** proposed, not started · **Found:** 2026-12-10, while connecting the web app to the backend · **Touches:** backend and web app

### Problem

`PUT /api/cases/{id}` replaces the whole stored case. Besides the doctor's answers, a case holds three things that belong to CaseFlow's workflow:

- the workflow status, in `meta.tag` (`https://caseflow.example/CodeSystem/case-status`: `received` / `transferred`);
- the time of the transfer to the HIS, in the extension `https://caseflow.example/StructureDefinition/his-transferred`;
- the author (the doctor who created the case).

The backend keeps none of them by itself, so every client has to copy them into each PUT (`withBookkeeping()` in [`apps/web/src/api/client.js`](../web/src/api/client.js)). It can only copy what it saw when it loaded the case. This has three consequences.

1. **A stale save undoes a transfer.** Reproduced against the backend:

   | Step | Request | Stored result |
   |---|---|---|
   | 1 | Dashboard A opens the case | version 3, `received` |
   | 2 | Dashboard B marks it as transferred (GET + PUT) | version 4, `transferred`, transfer time set |
   | 3 | Dashboard A saves an edit, with the data from step 1 | version 5: **`received` again, transfer time gone** |

   The case is unlocked again and its deletion date disappears. Nobody is told.

2. **Two people editing the same case overwrite each other's answers.** The last save wins, with no warning. The same happens when a phone resends a case (same id, which is intended for retries after a dropped connection) after someone has edited it in the dashboard.

3. **An extra request for every case sent from a phone.** The phone doesn't have the stored version, so `putCase()` first does `GET /api/cases/{id}` just to copy the three fields. For a new case that GET always returns 404.

The backend already has what is needed to detect this: every save increments `meta.versionId`, and `GET`/`PUT` return it as `ETag: W/"<versionId>"`. `PUT` just doesn't check it.

### Proposed solution

Two parts, best done together, because they change the same code (`CaseStore.put`, the `PUT` route, `putCase()` in the client).

#### A. The backend owns the workflow fields

- **On create** (`PUT` of an unknown id), the backend sets the status `received` itself.
- **On update**, the backend keeps the status, the transfer time and the author from the stored version. Whatever the client sends for these three is ignored; `meta.versionId` and `meta.lastUpdated` are already handled this way.
- **A separate endpoint changes the status:** `POST /api/cases/{id}/transfer` sets `transferred` and the transfer time and returns the case. Calling it again is harmless (200, unchanged). A normal save can then never reset the status.
- **The author** is taken from the request on create for now (one shared login, so the backend can't know who the doctor is). Once there are personal accounts, it comes from the login instead.

This fixes consequence 1 and makes consequence 3 unnecessary: the client no longer needs the stored version to save.

#### B. Optimistic locking with `If-Match`

- A `PUT` with `If-Match: W/"<versionId>"` is saved only if that is still the stored version. The comparison happens inside the store's existing lock, so it can't race.
- If someone saved in between: **`412 Precondition Failed`** with an `OperationOutcome` (code `conflict`, e.g. "The case was changed by someone else (version 5). Reload it."), and nothing is saved.
- A `PUT` without `If-Match` keeps working as today. The phone needs this to create a case and to resend after a dropped connection.
- The list (`GET /api/cases`) already includes `meta.versionId` in each case, so the dashboard has the version without an extra request.

This fixes consequence 2 for the dashboard.

#### Changes in the web app

- `putCase()`: remove `withBookkeeping()` and the GET before sending.
- Dashboard save: send `If-Match` with the version it loaded. On 412, show "This case was changed by someone else", with a button that reloads the case (the unsaved input is lost, or is shown next to the new version; to be decided).
- "Mark as transferred": `POST /api/cases/{id}/transfer` instead of GET + PUT.

### Tests

- **Unit tests** ([`tests/test_api.py`](tests/test_api.py)):
  - create sets `received`;
  - an update can't change the status, the transfer time or the author;
  - `POST …/transfer` works and can be repeated;
  - `If-Match` with the current version saves (200), with an old one gives 412 and leaves the case unchanged;
  - `PUT` without `If-Match` still works.
- **Stack tests** ([`tests/stack`](tests/stack/README.md)):
  - two browser windows edit the same case; the second save shows the conflict message, and the server has the first edit;
  - a case is transferred in one window while the other edits it; the edit gets the conflict and the case stays transferred.

### Open questions (team)

- **Is a transferred case read-only on the server?** The web app locks it in the UI already; the backend could answer `409` to any `PUT` on a transferred case. This is the open team decision noted in the [web app README](../web/README.md) (locking and retention period).
- **May a phone resend overwrite dashboard edits?** A resend has no `If-Match`. The backend could refuse a `PUT` without `If-Match` once the case has been edited after its creation (`status` `amended`). Then the phone would show "already edited in the dashboard" and keep its draft.
- **What happens to unsaved input after a conflict?** Discard and reload, or show both versions.

### Files

[`app/storage.py`](app/storage.py) (`CaseStore.put`), [`app/routes/cases.py`](app/routes/cases.py) (PUT, new transfer route), [`README.md`](README.md) (API section), [`apps/web/src/api/client.js`](../web/src/api/client.js), [`apps/web/src/features/dashboard/dashboard.js`](../web/src/features/dashboard/dashboard.js), [`apps/web/src/lib/i18n.js`](../web/src/lib/i18n.js) (conflict message).
