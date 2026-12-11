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

- **Repeating groups**: WEB-1 and BUG-2 in one go. Both change how the web app maps answers to
  `QuestionnaireResponse` items (`buildItems`, `answersFromResponse` in
  `apps/web/src/lib/questionnaire.js`).
- **Saving a case safely**: BUG-1, backend and web app together. Its `If-Match` part also stops the
  dashboard from saving over a case that was changed meanwhile, including one with several
  entries (BUG-2).

## Bugs (BUG)

- [ ] **BUG-2** The dashboard deletes all but the last entry of a repeating group when it saves
  - Today: `answersFromResponse()` (`apps/web/src/lib/questionnaire.js`) stores the answers of a
    case by linkId. A repeating group appears in the `QuestionnaireResponse` once per entry, with
    the same linkIds, so each entry overwrites the one before. The dashboard shows only the last
    entry, and saving builds a response with that one entry only: the others are gone, without a
    warning.
  - Today: the web app itself never sends more than one entry (WEB-1), so this needs a case from
    another source. The backend accepts several entries (`apps/backend/app/validation.py` allows
    a repeated linkId for a repeating group); `packages/form-definitions/preview.html` builds them,
    and so can any API client or a later web app version.
  - Researched (11 Dec): found while checking whether `preview.html` can be dropped. Read in the
    code, not reproduced in the running app.
  - Idea: read several items with the same linkId as entries `~0`, `~1`, … (the keys of WEB-1),
    so the dashboard keeps every entry. A stack test: a case with two medications stored through
    the API, opened in the dashboard, another field edited, saved; both medications are still
    there.
  - Needs: the answer keys of WEB-1; best fixed together with it.
  - Related: WEB-1.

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
  - Related: BUG-2.

## Web app (WEB)

- [ ] **WEB-1** Repeating groups: more than one entry
  - Today: a repeating group (`"type": "group", "repeats": true`) holds a list, one entry per
    allergy, medication, nodule and so on. The web app ignores `repeats` on groups: it shows the
    group once, with no way to add an entry, and keeps one answer per linkId
    (`apps/web/src/features/case-form/renderer.js`, `apps/web/src/lib/questionnaire.js`).
    Affected: `ed-surgery` (`allergy`, `past-condition`, `past-surgery`, `medication-entry`) and
    `thyroid-ultrasound` (nodules, lymph nodes).
  - Today: ED patients with several allergies or long-term medications are the normal case. The
    physician records only the first entry, with no warning, or types all of them into one field
    ("Ramipril 5 mg, Metformin 1000 mg, ASS 100"). Extraction then builds one `MedicationStatement`
    or `AllergyIntolerance` from all of them, wrong in the FHIR bundle and in the IPS document,
    while the free-text report still reads fine.
  - Today: the docs read as if it works. `apps/web/README.md` lists it under "Not yet", but the
    mapping table (`docs/mapping/ed-surgery.csv`, G7) marks repeating entries as done, which is
    true for `preview.html` only. The extractor plans one resource per entry
    (`apps/backend/app/fhir_mapping/PLAN.md`), and the stack tests fill one entry, so it never
    gets a real case with several.
  - Researched (11 Dec): `packages/form-definitions/preview.html` does all of it except drafts and
    can serve as the model (`instance()`, `entries()`, `removeEntry()`, `buildItems()`).
  - [ ] Answer keys per entry: an answer inside entry *i* is stored under `linkId~i` (nested
    groups `linkId~i~j`), as in `preview.html`.
  - [ ] Renderer: one numbered box per entry, "+ add" below, "Remove" on each entry when there are
    several. Phone wizard and dashboard both use it; labels in `apps/web/src/lib/i18n.js`.
  - [ ] `enableWhen` inside an entry refers to the question in the same entry (e.g.
    `past-condition-active` of entry 2), not to entry 1.
  - [ ] `buildItems()`: one `QuestionnaireResponse.item` per entry, with the same linkId; empty
    entries left out.
  - [ ] Required fields and progress per entry: the first field of each entry is required
    (mapping table G4).
  - [ ] Drafts (`apps/web/src/features/case-form/drafts.js`): drafts stored by plain linkId are
    read as entry `~0`, so none is lost.
  - [ ] Stack tests: two entries in each repeating group of `ed-surgery`, giving two items per
    group; removing an entry in the middle keeps the others' answers; `enableWhen` in entry 2
    depends on entry 2 only; an old draft opens with its answers in entry 1. The fixture
    `apps/backend/tests/fixtures/ed-surgery-sample.json` gets two entries in at least one group,
    so the extractor's golden-file tests cover several.
  - [ ] Docs: the "Not yet" list in `apps/web/README.md`, G7 in the mapping table.
  - Open: removing an entry: at once, or ask first when it has answers?
  - Open: an empty first entry by default (as now), or only the "+ add" button once the yes/no
    question is answered "yes"?
  - Related: BUG-2 (fixed together).

## Backend (API)

## FHIR export (FHIR)

## Forms and terminology (FORM)

## Docs (DOC)
