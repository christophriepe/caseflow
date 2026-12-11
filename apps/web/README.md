# apps/web

The CaseFlow web app in **plain HTML, CSS and JavaScript** (ES modules, no framework, no build step): one app with one login and two views.

> **Status: rough draft.** Talks to the FastAPI backend in [`apps/backend`](../backend), which also serves it. Synthetic patients only.

## Run it

The backend serves this app at `/` (see [apps/backend](../backend/README.md#run)). With Docker:

```sh
cd apps/backend
cp .env.example .env        # set CASEFLOW_USER and CASEFLOW_PASSWORD_HASH (python3 -m app.passwords)
docker compose up -d --build
# open http://localhost:8014/
```

Or without Docker: `uv run uvicorn app.main:app --reload --port 8014` in `apps/backend`.

## Login

One login, the backend's: the username and password set by `CASEFLOW_USER` / `CASEFLOW_PASSWORD_HASH` in `apps/backend/.env`. The app's login screen checks them against the backend (`GET /api/questionnaires`) and then sends them as HTTP Basic auth (`Authorization` header) with every API call.

- The app's own files (`/`, `/src`, `/styles`) load without login, so the app can show its login screen. Everything under `/api` needs the login.
- API calls carry `X-Requested-With: XMLHttpRequest`, so the backend answers a wrong login with a plain `401` and the browser shows no login popup of its own.
- The password is kept in memory only: after a page reload, sign in again. Drafts stay on the device and come back after signing in with the same username.
- If the backend rejects the login later (e.g. the password was changed), the app returns to the login screen.
- There are no roles: everyone sees and may edit every case. The username is stored as the case's author.

## Structure

```
apps/web/
├── index.html
├── styles/app.css                one stylesheet, phone first, desktop from 900 px
├── src/
│   ├── main.js                   app shell, routing (no ids or patient data in URLs)
│   ├── config.js                 API base, draft expiry, retention, session length
│   ├── lib/
│   │   ├── dom.js                h() element helper, modal, toast, clock
│   │   ├── i18n.js               German / English UI strings, t()
│   │   └── questionnaire.js      generic Questionnaire logic: enableWhen, QuestionnaireResponse build/parse
│   ├── auth/                     login screen, session (the backend's login)
│   ├── components/               language switch, case summary formatting
│   ├── api/client.js             API client, FHIR over REST to apps/backend (/api)
│   └── features/
│       ├── case-form/            renderer, phone wizard, case list, local drafts (IndexedDB), send
│       └── dashboard/            case table, single-page editing, free text, FHIR, HIS transfer
```

## What works in the draft

- **Forms from the backend**: "New case" lists exactly the forms in [`packages/form-definitions/questionnaires`](../../packages/form-definitions/questionnaires), as the backend loaded them (`GET /api/questionnaires`, newest version of each, sorted by title). A new form needs no change in the app. Each shows its title and a short subtitle: `template.<id>.hint` in `src/lib/i18n.js` if there is one, otherwise the form's sections. A draft keeps its exact form version (`url|version`), and stored cases open in the version they were filled in with. The last list is kept on the device (forms hold no patient data), so a new case can be started offline.
- **Generic renderer**: renders any `Questionnaire` (tested with `ed-surgery`, `ward-round-visceral` and `thyroid-ultrasound`): groups, `boolean`, `choice`/`open-choice` (single and `repeats`, `optionExclusive`), `integer`/`decimal` with units and soft range checks (German decimal comma), slider control, `date`, `string`, `text`, `enableWhen` (incl. nested). Disabled answers are left out of the `QuestionnaireResponse` but kept in the draft. Not yet: SDC `calculatedExpression` is not evaluated, so calculated values (thyroid volumes) are typed in.
- **Repeating groups** (allergies, medications, past conditions and surgeries in `ed-surgery`; nodules and lymph nodes in `thyroid-ultrasound`): one numbered box per entry, "+ add" below, "Remove" on each entry when there are several (asks first if the entry has answers; the entries after it move up). Inside entry *i* an answer is stored under `linkId~i` (`src/lib/questionnaire.js`), and `enableWhen` inside an entry refers to the question in the same entry (the backend checks it the same way). The answer of a hidden question stays in the draft but counts as not given, so it does not enable further questions. The `QuestionnaireResponse` has one item per entry, with the same linkId; empty entries are left out. The dashboard reads every entry back, so saving keeps them all. Drafts from before this keep their answers as entry 1. Progress and the review count each entry; the review names required fields missing in an entry ("Auslöser (Allergie 2)").
- **Phone**: case list with *Drafts* (on the phone, not sent, expiry countdown and warning) and *Sent* (server only, hidden offline); wizard with one step per form section and progress per step; autosave after every input; send → draft deleted only after the server confirms; offline send keeps the draft; re-sign-in prompt when the shift session has expired.
- **Desktop dashboard**: all cases on the server, with search and status filter; same form on one page with save; free text with copy for HIS (once the backend has it); FHIR tab with the stored QuestionnaireResponse (copy, download); mark as transferred → locked, deletion date shown.
- **Language**: the switch changes the app's own text (`src/lib/i18n.js`) and the form text. Forms carry their English text inside the Questionnaire via the FHIR translation extension (`item._text`, `Coding._display`, `_title`); the `QuestionnaireResponse` and the free-text report stay in the form's base language (German), because they go into the HIS. Default from the browser, remembered per device.
- **Accessibility**: labelled button groups, keyboard-usable tables and dialogs (Escape closes), focus moves to the step heading, live save status, skip link, reduced motion.
- **Data protection in the UI**: drafts tied to the username and deleted on sign-out (with warning); expired drafts deleted; sent cases never stored on the device; no patient data in URLs; password kept in memory only.

## Not yet

Service worker / PWA manifest, personal accounts and roles (needs a user store in the backend), free text and audit log (not in the backend yet), IPS document. Required fields don't block sending: the review lists the missing ones (by the backend's rule: only in sections and entries that are filled in), and the backend rejects the case with a message. Tests: see the stack tests in [`apps/backend/tests/stack`](../backend/tests/stack/README.md).

**Backend connection.** Cases are saved with `PUT /api/cases/{id}`; the backend's validation errors (`OperationOutcome`) are shown as messages. What the backend does not do yet is handled in `src/api/client.js`, to be agreed with area 2:

- **Transferred to HIS:** stored on the case itself, as `meta.tag` (`https://caseflow.example/CodeSystem/case-status`) and an extension; "mark as transferred" is a GET + PUT.
- **Free text** (`/text`) answers `501`; the tab shows the backend's message.

**Open (team decision):** whether a case is locked after transfer to the HIS, and the retention period (the draft locks it and uses 7 days, see `src/config.js`).

**Owner:** Area 4 (Frontend & prototype)
