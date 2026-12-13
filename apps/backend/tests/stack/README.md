# Stack tests

End-to-end tests of the whole CaseFlow stack. A real browser (headless Chromium, via [Playwright](https://playwright.dev/python/)) uses the web app ([`apps/web`](../../../web)) like a doctor would, and the web app talks to the real backend (this app). Nothing is mocked.

They answer one question: **does the app work for its users, with the forms we have right now?** The unit tests in [`tests/`](..) check the backend alone. These tests also catch problems between the two, such as a form the app can't render or an answer the app builds but the backend rejects.

## Run

From `apps/backend`:

```bash
uv run playwright install --with-deps chromium   # once: the browser and its system libraries
uv run pytest -m stack                            # about one minute
```

A plain `uv run pytest` skips them (they are marked `stack`; see `addopts` in [`pyproject.toml`](../../pyproject.toml)).

### Which backend they test

- **Default: their own backend.** The tests start uvicorn with the app from this folder, an empty temporary data folder and a login made up for this run (user `Doctor`, random password). No real login and no real data are needed or touched.
- **A running stack**, for example the Docker container:

  ```bash
  CASEFLOW_STACK_URL=http://localhost:8014 \
  CASEFLOW_STACK_USER=... CASEFLOW_STACK_PASSWORD=... \
  uv run pytest -m stack
  ```

  This creates, edits and transfers test cases (patients "Musterfrau" and "Dashboardtest") on that server. Don't point it at a server with real data. Never put a real password in the repository; pass it in the environment only.

## What is tested

| Test | What it checks |
|---|---|
| `test_app_shell_public_api_protected` | `/`, `/src`, `/styles` load without login. `/api` answers `401`: with the browser's login challenge for other clients, without it for the web app (`X-Requested-With`), so no browser popup appears. With the login it answers `200`. |
| `test_login` | A wrong password shows an error on the login screen and no browser dialog. The right one signs in and shows the user name. |
| `test_new_case_offers_every_form` | "New case" lists exactly the forms in `packages/form-definitions/questionnaires`, newest version of each, sorted by title. |
| `test_fill_and_send_every_form` | Runs once per form in that folder. On a phone-sized screen: start a case, fill every step of the wizard, send. Checks that the draft is gone from the phone and the case is listed under "Sent", and checks the case stored on the server: exact form version, status `completed`, author = the signed-in user, workflow status "received", **every question answered in the app arrived and nothing else**, **every repeating group arrived with both entries**, and date-time answers carry seconds and a time zone offset. For `ed-surgery` it also writes the sample case (see below). |
| `test_draft_autosave_reload_offline_and_send` | Fill a case, leave the wizard: the draft is listed. Reload the page: the app asks for the login again (the password is not kept) and the draft is still on the device. Offline: sending fails with a warning, the header shows "offline", the draft stays. Online again: sending from the draft card works, and the server has every answer. |
| `test_repeating_group_entries` | In `ed-surgery`'s allergies: a single entry has no "Remove"; add two entries; **removing an entry with answers asks first** and the entries after it move up; an empty entry is removed without asking; an entry with a reaction but no substance makes the review say **"Missing: Auslöser (Allergie 3)"**. The stored case has one item per entry, in order, and entry 1 kept its other answers. |
| `test_enable_when_inside_an_entry` | In `thyroid-ultrasound`'s nodules: a question that depends on another one inside the entry (elastography method on "elastography: yes") follows the answer **in its own entry**, not in entry 1. Sent with nodule 1 "no" and nodule 2 "yes", the **backend accepts it** (it checks each entry on its own too), and the strain score that depended on nodule 1's now hidden method is not sent. |
| `test_old_draft_answers_become_entry_1` | A draft in the format before repeating groups were supported (answers inside a group under the plain linkId, written into IndexedDB) opens with those answers in entry 1 and is sent as such. |
| `test_discard_draft` | A draft can be discarded from the case list. |
| `test_sign_out_deletes_drafts` | Signing out with a draft asks first, then deletes it from the device. After signing in again there are no drafts. |
| `test_rejected_login_returns_to_login_screen` | If the backend rejects the login later (e.g. the password was changed on the server; simulated by answering every API call with `401`), the app returns to the login screen with a message. |
| `test_language_switch` | The language button switches the app's text between German and English. |
| `test_dashboard` | On a desktop-sized screen, with a case sent from the phone: search (no match / exactly this patient), open the case (**both entries of each repeating group are shown**), **edit and save** (new version on the server, status `amended`, workflow status and author kept, **every entry of the repeating groups kept, in order**), **free text** tab (shows the backend's "not implemented yet" message), **FHIR** tab (shows the stored QuestionnaireResponse; download gives `case-<id>.fhir.json` with the same case), **mark as transferred** (server has status "transferred" and the transfer time; the case is locked: no editable fields, no save button; it moves from the "Open" to the "In HIS" filter). |

Every test also fails if the page throws a JavaScript error.

## How the forms are filled

The tests do not know any form's questions. [`filler.py`](filler.py) reads each form (`Questionnaire`) from `/api/questionnaires` and answers every **visible** question on the screen by its type, until no new questions appear:

| Question type | Answer |
|---|---|
| yes/no (`boolean`) | yes, so questions that depend on it appear and are filled too |
| choice | the first option that is not exclusive (not "none" or "normal"); a dropdown: its first entry; an ordered slider: its first step |
| open choice with several answers | as above, plus the free text "Freitext" as an "other" answer |
| number (`integer`, `decimal`) | the middle of the allowed range (`minValue`/`maxValue`), or a small number; sliders: their middle |
| `date`, `dateTime`, `time` | 2026-12-10, 2026-12-10 08:30, 08:30 |
| `string`, `text` | "Beispiel " + the question's label, in a repeating group also the entry number ("Beispiel Auslöser 2"), cut to `maxLength` |

Then it clicks "+ add" once in every visible **repeating group** and answers the second entry the same way. Fields are told apart by their answer key (`data-key`): the linkId, or `linkId~i` in entry *i* of a repeating group.

A few patient fields get realistic values, found by the FHIR element they map to (`item.definition`), not by question id: family name "Musterfrau", given name "Erika", birth date 1994-03-12, sex female.

Because of this, **a changed or new form needs no change in the tests.** If the app can't render a question or the backend rejects an answer, the test fails and says which. Hidden questions (`enableWhen` not met) are not answered, and the test checks that they are not sent.

The browser runs in German (`de-DE`, the forms' base language) and in the time zone Europe/Berlin, so date-times and titles are the same on every machine.

## The sample case for the FHIR extractor

`test_fill_and_send_every_form[ed-surgery]` writes [`tests/fixtures/ed-surgery-sample.json`](../fixtures/ed-surgery-sample.json). It is the `ed-surgery` case **exactly as the web app built it and the backend stored it**: the input for the template-based extractor (see [`app/fhir_mapping/PLAN.md`](../../app/fhir_mapping/PLAN.md)). Since every question is answered, it covers all four repeating groups with **two entries each**, free-text "other" answers and the branches that appear after "yes".

- Only its `id`, `authored` and `author` are fixed (and the server's `meta` is left out), so repeated runs give the same file and `git diff` shows real changes only.
- After a form change: run the stack tests, check the diff, commit the file.
- `test_ed_surgery_sample_is_valid` (in `tests/test_api.py`, part of the normal tests) checks that the committed file is still valid for the current form, and tells you to rerun the stack tests if not.

## When a test fails

- **"Could not answer '<linkId>' (<type>)"**: the filler found no control it knows for this question. Usually the app renders a new kind of question differently, or not at all. The message includes the question's HTML.
- **"expected a ok message, got: …"**: the app showed another message than expected, e.g. the backend's validation error after sending. The text says what was rejected.
- **The answered questions differ from the stored ones**: the app sent a different set of answers than the user gave (e.g. lost or extra answers).

## Not covered yet

- Two people editing the same case at once (no conflict detection yet; see `If-Match`).
- The free-text report and the IPS document: the backend doesn't produce them yet, so the tests only check the "not implemented yet" message.
- Forms with question types the app doesn't render yet (e.g. `quantity`, `attachment`): the test fails as soon as a form uses one.

## Files

| File | Content |
|---|---|
| [`conftest.py`](conftest.py) | Fixtures: start the backend (or use `CASEFLOW_STACK_URL`), the browser, fresh pages |
| [`support.py`](support.py) | `Stack` (URL, login, API client, forms), `login()`, screen sizes, browser settings |
| [`filler.py`](filler.py) | Answers any form's visible questions by type |
| [`test_stack.py`](test_stack.py) | The tests |
