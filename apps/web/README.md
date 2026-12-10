# apps/web

The CaseFlow web app in **plain HTML, CSS and JavaScript** (ES modules, no framework, no build step): one app with one login and two views.

> **Status: rough draft.** Talks to the FastAPI backend in [`apps/backend`](../backend) (cases and forms). Login is still mocked. Synthetic patients only.

## Run it

With the backend, which serves this app at `/` (see [apps/backend](../backend/README.md#run)):

```sh
cd apps/backend
uv run uvicorn app.main:app --reload --port 8014
# open http://localhost:8014/
```

If the backend has a login set (`PULSENOTE_USER` / `PULSENOTE_PASSWORD_HASH`), the browser asks for it once and then sends it with every API call; the app itself needs no setting for that. The demo accounts below (roles) are a separate, still mocked, login inside the app.

Without the backend, with the in-browser mock (`src/api/mock-server.js`), add `?mock` to the URL:

```sh
# from the repository root (the mock reads the Questionnaires from packages/form-definitions)
python3 -m http.server 8000
# open http://localhost:8000/apps/web/?mock
```

Single-file demo (CSS, forms and modules inlined, opens straight from disk):

```sh
python3 apps/web/tools/build-demo.py   # -> apps/web/dist/pulsenote-demo.html (git-ignored)
```

Demo accounts: `weber`, `klein` (physicians), `schmidt` (attending). Any password works. The **Demo controls** panel simulates a dropped connection and fast-forwards the clock to show draft expiry.

## Structure

```
apps/web/
├── index.html
├── styles/app.css                one stylesheet, phone first, desktop from 900 px
├── src/
│   ├── main.js                   app shell, routing (no ids or patient data in URLs), demo controls
│   ├── config.js                 draft expiry, retention, session length, template list
│   ├── lib/
│   │   ├── dom.js                h() element helper, modal, toast, demo clock
│   │   ├── i18n.js               German / English UI strings, t()
│   │   └── questionnaire.js      generic Questionnaire logic: enableWhen, QuestionnaireResponse build/parse
│   ├── auth/                     login screen, session and roles (mocked)
│   ├── components/               language switch, case summary formatting
│   ├── api/
│   │   ├── client.js             API client, FHIR over REST to apps/backend (/api), or the mock
│   │   └── mock-server.js        in-browser stand-in backend (?mock and the single-file demo)
│   └── features/
│       ├── case-form/            renderer, phone wizard, case list, local drafts (IndexedDB), send
│       └── dashboard/            case table, single-page editing, free text, FHIR, audit, HIS transfer
└── tools/build-demo.py           single-file demo bundle
```

## What works in the draft

- **Forms from the backend**: "New case" lists every form the backend has (`GET /api/questionnaires`, newest version each); `CONFIG.mainForm` (`ed-general`) is shown first when present. Each shows its title and a short subtitle: `template.<id>.hint` in `src/lib/i18n.js` if there is one, otherwise the form's sections. A draft keeps its exact form version (`url|version`), and stored cases open in the version they were filled in with. The last list is kept on the device (forms hold no patient data), so a new case can be started offline.
- **Generic renderer**: renders any `Questionnaire` (tested with `ed-general`, `ed-surgery`, `ward-round-visceral` and `thyroid-ultrasound`): groups, `boolean`, `choice`/`open-choice` (single and `repeats`, `optionExclusive`), `integer`/`decimal` with units and soft range checks (German decimal comma), slider control, `date`, `string`, `text`, `enableWhen` (incl. nested). Disabled answers are left out of the `QuestionnaireResponse` but kept in the draft. Not yet: repeating groups are shown as a single entry (`thyroid-ultrasound`: nodules, lymph nodes; `preview.html` can add more), and SDC `calculatedExpression` is not evaluated, so calculated values (thyroid volumes) are typed in.
- **Phone**: case list with *Drafts* (on the phone, not sent, expiry countdown and warning) and *Sent* (server only, hidden offline); three-step wizard with progress per step; autosave after every input; send → draft deleted only after the server confirms; offline send keeps the draft; re-sign-in prompt when the shift session has expired.
- **Desktop dashboard**: case table with search, status filter and (for attendings) all physicians; same form on one page with save; free text with copy for HIS; FHIR tab with the stored QuestionnaireResponse (copy, download); audit log; mark as transferred → locked, deletion date shown.
- **Language**: the switch changes the app's own text (`src/lib/i18n.js`) and the form text. Forms carry their English text inside the Questionnaire via the FHIR translation extension (`item._text`, `Coding._display`, `_title`); the `QuestionnaireResponse` and the free-text report stay in the form's base language (German), because they go into the HIS. Default from the browser, remembered per device.
- **Accessibility**: labelled button groups, keyboard-usable tables and dialogs (Escape closes), focus moves to the step heading, live save status, skip link, reduced motion.
- **Data protection in the UI**: drafts tied to the user and deleted on sign-out (with warning); expired drafts deleted; sent cases never stored on the device; no patient data in URLs; audit log holds case ids only.

## Not yet

Service worker / PWA manifest, real login, free text and audit log from the backend (not there yet), IPS document, required-field validation before sending, tests.

**Backend connection.** Cases are saved with `PUT /api/cases/{id}`; the backend's validation errors (`OperationOutcome`) are shown as messages. What the backend does not do yet is handled in `src/api/client.js`, to be agreed with area 2:

- **Who sees which case:** the backend has no auth and returns every case; the app filters (physicians: own cases, attendings: all).
- **Transferred to HIS:** stored on the case itself, as `meta.tag` (`https://caseflow.example/CodeSystem/case-status`) and an extension; "mark as transferred" is a GET + PUT.
- **Free text** (`/text`) answers `501`; the **audit log** has no endpoint.

**Open (team decision):** whether a case is locked after transfer to the HIS, and the retention period (the draft locks it and uses 7 days, see `src/config.js`).

**Owner:** Area 4 (Frontend & prototype)
