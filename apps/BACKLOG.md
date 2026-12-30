# Backlog

`- [ ]` open, `- [x]` done, `- [?]` to check or decide first. Add a line to add an item.

Lines under an item that start with a word and a colon are notes on it, not tasks. They are kept
in this order: `Today:` how it is now, `Researched:` what was looked up, `Decided:` what was
agreed, `Idea:` a proposal that is not agreed yet, `Open:` a question, `Needs:` what it depends
on, `Related:` what else it touches.

Every item has an id: the short name of its section plus a number, e.g. `WEB-1`. A sub-task is
referred to by its position, e.g. `WEB-1.2`. For a new item take the next free number of its
section; ids are not reused or renumbered when an item is done or removed.

Finished items are moved to [BACKLOG-DONE.md](BACKLOG-DONE.md), and the new behaviour is
described in the README of the part it changes.

## Overview

The sections below are sorted by the part of the project. These items belong together across
sections:

- **Saving a case safely**: BUG-1, backend and web app together.

## Bugs (BUG)

- [ ] **BUG-1** Concurrent edits silently overwrite each other
  - Today: `PUT /api/cases/{id}` replaces the whole stored case. Besides the answers, a case holds
    three things that belong to CaseFlow's workflow: the status in `meta.tag`
    (`https://caseflow.example/CodeSystem/case-status`: `received` / `transferred`), the time of
    the transfer to the HIS (extension
    `https://caseflow.example/StructureDefinition/his-transferred`) and the author. The backend
    keeps none of them by itself, so every client copies them into each PUT (`withBookkeeping()`
    in `apps/web/src/api/client.js`), and it can only copy what it saw when it loaded the case.
  - Today: every save increments `meta.versionId`, and `GET`/`PUT` return it as
    `ETag: W/"<versionId>"`, but `PUT` does not check it.
  - Researched (10 Dec): reproduced against the backend, found while connecting the web app:
    1. A stale save undoes a transfer. Dashboard A opens the case (version 3, `received`);
       dashboard B marks it as transferred (version 4, transfer time set); A saves an edit with
       the data it loaded: version 5 is `received` again and the transfer time is gone. The case
       is unlocked again, its deletion date disappears, and nobody is told.
    2. Two people editing the same case overwrite each other's answers: the last save wins. The
       same happens when a phone resends a case (same id, meant for retries after a dropped
       connection) after someone edited it in the dashboard.
    3. Every case sent from a phone costs an extra request: `putCase()` first does
       `GET /api/cases/{id}` only to copy the three fields. For a new case it always returns 404.
  - Idea: the backend owns the workflow fields. On create (`PUT` of an unknown id) it sets
    `received` itself; on update it keeps status, transfer time and author from the stored
    version and ignores what the client sends for them, as it already does for `meta.versionId`
    and `meta.lastUpdated`. A separate `POST /api/cases/{id}/transfer` sets `transferred` and the
    transfer time and returns the case; calling it again is harmless (200, unchanged). The author
    is taken from the request on create for now (one shared login), later from the login. This
    fixes 1 and makes the extra GET of 3 unnecessary.
  - Idea: optimistic locking. A `PUT` with `If-Match: W/"<versionId>"` is saved only if that is
    still the stored version, checked inside the store's lock. Otherwise `412 Precondition
    Failed` with an `OperationOutcome` (code `conflict`, e.g. "The case was changed by someone
    else (version 5). Reload it."), and nothing is saved. A `PUT` without `If-Match` keeps
    working, which the phone needs to create and to resend. `GET /api/cases` already has
    `meta.versionId` in each case. This fixes 2 for the dashboard.
  - Idea: in the web app, `putCase()` drops `withBookkeeping()` and the GET before sending; the
    dashboard save sends `If-Match` with the version it loaded and on 412 shows "This case was
    changed by someone else" with a button that reloads the case; "Mark as transferred" calls
    `POST …/transfer` instead of GET + PUT.
  - Idea: tests. Unit tests (`apps/backend/tests/test_api.py`): create sets `received`; an update
    cannot change status, transfer time or author; `POST …/transfer` works and can be repeated;
    `If-Match` with the current version saves (200), with an old one gives 412 and leaves the case
    unchanged; `PUT` without `If-Match` still works. Stack tests (`apps/backend/tests/stack`): two
    browser windows edit the same case and the second save shows the conflict while the server
    keeps the first edit; a case transferred in one window while the other edits it stays
    transferred.
  - Open: is a transferred case read-only on the server? The web app locks it in the UI already;
    the backend could answer `409` to any `PUT` on it. This is the open team decision on locking
    and the retention period in `apps/web/README.md`.
  - Open: may a phone resend overwrite dashboard edits? A resend has no `If-Match`. The backend
    could refuse a `PUT` without `If-Match` once the case was edited after its creation (status
    `amended`); the phone would then show "already edited in the dashboard" and keep its draft.
  - Open: what happens to unsaved input after a conflict: discarded and reloaded, or shown next to
    the new version?
  - Needs: backend and web app changed together (`apps/backend/app/storage.py` `CaseStore.put`,
    `apps/backend/app/routes/cases.py`, `apps/web/src/api/client.js`,
    `apps/web/src/features/dashboard/dashboard.js`, the conflict text in
    `apps/web/src/lib/i18n.js`, the API section of `apps/backend/README.md`).

- [ ] **BUG-3** Transferred cases are never deleted, although the dashboard says so
  - Today: after "Mark as transferred to HIS" the dashboard says that CaseFlow deletes the case after
    7 days (`retentionDays` in `apps/web/src/config.js`) and shows the date. Nothing does it: the web
    app only calculates the date, and no one calls `DELETE /api/cases/{id}`. Patient data stays on
    the server.
  - Idea: the backend deletes them, at startup and then regularly: every case with the tag
    `transferred` whose transfer time (extension `his-transferred`) is older than the retention
    period. The period becomes a backend setting, so that the date shown and the deletion agree.
  - Open: the retention period, a team decision (see `apps/web/README.md`).
  - Related: BUG-1. A stale save can remove the transfer mark; the case would then never be deleted.

## Web app (WEB)

- [?] **WEB-2** Decide when unsent drafts expire
  - Today: a draft is deleted from the phone 12 hours after it was created, about one shift
    (`draftTtlMs` in `apps/web/src/config.js`). The app warns one hour before.
  - Open: 12 or 24 hours?

## Backend (API)

- [?] **API-2** Final sign-off and version history of a case
  - Today: a case can be edited until it is marked as transferred to the HIS. After that the web app
    locks it, the server does not. `meta.versionId` counts the saves, but only the latest version is
    stored.
  - Open: is there a final sign-off that locks a case, separate from the transfer?
  - Open: is a history of the edits needed (who changed what, and when)?
  - Related: BUG-1, which asks whether a transferred case is read-only on the server.

## FHIR export (FHIR)

## Forms and terminology (FORM)

- [?] **FORM-1** `ed-surgery`: ask for the arrival time (for area 1, forms)
  - Today: the form does not ask when the patient arrived. The FHIR export uses `authored`, the time
    the draft was created on the phone, as the start of the visit (`Encounter.period.start`).
  - Idea: an optional question "Arrival time"; without an answer, `authored` is used as now. Only
    the form and its `tpl-encounter` template change, not the backend.
  - Open: ask in the form, or take it from the HIS later?
  - Related: M2 in `docs/mapping/ed-surgery.csv`.

## Docs (DOC)
