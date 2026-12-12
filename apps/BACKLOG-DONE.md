# Backlog: done

Finished items, moved here from [BACKLOG.md](BACKLOG.md) with their ids. Newest first within a
section. Each item says `Was:` what the problem was, `Done:` what changed and `Tests:` what checks
it. `To verify:` names a check that is still open although the work is done.

## Bugs (BUG)

- [x] **BUG-2** The dashboard deleted all but the last entry of a repeating group when it saved
  - Was: `answersFromResponse()` (`apps/web/src/lib/questionnaire.js`) stored a case's answers by
    linkId, so with several entries of a repeating group each one overwrote the one before. The
    dashboard showed only the last entry, and saving sent only that one. The backend accepts
    several entries, so such a case could come from `preview.html` or any API client.
  - Done (11 Dec, with WEB-1): `answersFromResponse(qr, q)` reads the entries as `linkId~0`,
    `linkId~1`, …; every caller passes the form. The dashboard shows one box per entry and saves
    them all.
  - Tests: `test_dashboard` (stack tests): a case with two entries per repeating group, sent from
    the phone, shows both entries of the medications in the dashboard; after an edit and save every
    repeating group has the same entries in the same order.

## Web app (WEB)

- [x] **WEB-1** Repeating groups: more than one entry
  - Was: the web app ignored `repeats` on groups: one entry per allergy, medication, past condition,
    past surgery (`ed-surgery`), nodule and lymph node (`thyroid-ultrasound`), with no way to add
    another. Physicians either left the rest out or typed several into one field, which extraction
    would turn into one wrong `MedicationStatement` or `AllergyIntolerance`.
  - Done (11 Dec):
    - Answer keys per entry (`apps/web/src/lib/questionnaire.js`): `linkId~i` inside entry *i*,
      `linkId~i~j` for nested repeating groups; `isEnabled` resolves a condition's question to the
      same entry (`keyFrom`), a question outside the group to its single answer.
    - Renderer (`apps/web/src/features/case-form/renderer.js`): one numbered box per entry,
      "+ add" below, "Remove" when there are several. Removing an entry with answers asks first; the
      entries after it move up (`removeEntry`). Phone wizard and dashboard.
    - `buildItems()`: one `QuestionnaireResponse.item` per entry, with the same linkId; empty
      entries left out.
    - Progress counts each entry; the review lists required fields missing in an entry, by the
      backend's rule (`missingRequired`, e.g. "Auslöser (Allergie 3)"). It warns, it does not
      block sending.
    - Drafts saved before this keep answers inside a group under the plain linkId; they are read
      as entry 1 (`migrateAnswers`, on opening and on sending).
    - Decided (open questions of the item): removing an entry asks only if it has answers; one
      empty entry is shown by default, as before.
  - Tests (stack tests): the filler gives every repeating group a second entry, so every form is
    sent with two and `test_fill_and_send_every_form` checks both arrive; the sample fixture
    `apps/backend/tests/fixtures/ed-surgery-sample.json` has two entries in each group.
    `test_repeating_group_entries` (add, remove with and without asking, move up, the review's
    missing field, order on the server), `test_enable_when_inside_an_entry` (`thyroid-ultrasound`
    nodules), `test_old_draft_answers_become_entry_1`.

## Backend (API)

- [x] **API-1** The validation checked `enableWhen` across all entries of a repeating group
  - Was: `ResponseValidator` (`apps/backend/app/validation.py`) collected the answers of a linkId
    from the whole response and decided once per linkId whether an item is enabled, while the web
    app decides per entry (WEB-1). With `=` this was only too lenient; with `!=`, `exists` false or a
    required item that depends on its entry, valid cases were rejected (e.g. a required "paused
    since" in every medication as soon as one was paused).
  - Done (11 Dec): `enabled(link_id, entries)` carries the response items of the repeating-group
    entries an item is in; a condition on a question in one of those groups is checked against the
    same entry (`_given`), a question outside them against its single answer. Required items count
    per entry.
  - Done (11 Dec), found while testing it: the web app counted the answer of a hidden question
    (kept in the draft) in further conditions, so it sent answers the backend rejected as disabled
    (thyroid: nodule 1's strain score after switching nodule 1's elastography to "no"). Now an
    answer of a disabled question counts as not given in the web app too (`conditionHolds` in
    `apps/web/src/lib/questionnaire.js`), as it already did in the backend.
  - Tests: `test_enable_when_per_entry` (`apps/backend/tests/test_api.py`) with the test form's
    `meds` group: an `=` condition with a required item and a `!=` condition, valid and invalid per
    entry. `test_enable_when_inside_an_entry` (stack tests) sends a thyroid case whose nodules
    differ and checks that the backend accepts it.

## FHIR export (FHIR)

## Forms and terminology (FORM)

## Docs (DOC)
