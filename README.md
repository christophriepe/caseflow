<!-- Logo: CaseFlow wordmark, light and dark variants in docs/brand/. -->
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/caseflow-wordmark-dark.svg">
    <img src="docs/brand/caseflow-wordmark-light.svg" alt="CaseFlow" width="360">
  </picture>
</p>

<p align="center">
  Structured, mobile-first documentation forms for physicians in the emergency department (ED).
</p>

<p align="center">
  <a href="https://hl7.org/fhir/R4/"><img src="https://img.shields.io/badge/FHIR-R4-2563EB" alt="FHIR R4"></a>
  <a href="https://hl7.org/fhir/uv/ips/"><img src="https://img.shields.io/badge/IPS-aligned-2563EB" alt="IPS aligned"></a>
  <img src="https://img.shields.io/badge/status-prototype-64748B" alt="Status: prototype">
  <a href="https://caseflow.mijas.space"><img src="https://img.shields.io/badge/demo-live-16A34A" alt="Live demo"></a>
</p>

CaseFlow lets ED physicians record history and physical examination at the bedside on their phone. Data is stored temporarily in a central repository. On a desktop PC, the same web app offers a dashboard where cases can be reviewed, edited and transferred into the hospital information system (HIS), either as **HL7 FHIR R4 resources** with standard terminologies or as a **free-text report**.

Forms are defined as **FHIR `Questionnaire`s**, as data rather than code. Each case's answers become standard FHIR resources, aligned with the **International Patient Summary (IPS)**. An IPS document generated from these resources is planned. In German hospitals, the path into the HIS would be **ISiK**.

**The HIS remains the patient record.** CaseFlow is an input tool: it holds a case only until it has been transferred to the HIS.

> **Status:** Prototype in development. A demo is live at [caseflow.mijas.space](https://caseflow.mijas.space) (synthetic patients only). Working today: the case form, the dashboard and the backend with case store, validation and login, plus the export of `ed-surgery` cases as FHIR R4 resources through the API. Not implemented yet: the IPS document, the free-text report and opening the app offline.

> **This repository** is the shared monorepo for the whole project: frontend (`apps/web`), backend (`apps/backend`) and shared packages (`packages/`). See [Repository structure](#repository-structure).

## Outline

- [Workflow](#workflow)
- [Features](#features)
  - [Case form (optimized for phones)](#case-form-optimized-for-phones)
  - [Offline use & local drafts](#offline-use--local-drafts)
  - [Dashboard (optimized for desktop)](#dashboard-optimized-for-desktop)
- [Team & responsibilities](#team--responsibilities)
  - [Shared contracts](#shared-contracts)
  - [Working agreements](#working-agreements)
- [Architecture](#architecture)
  - [FHIR as the shared data model](#fhir-as-the-shared-data-model)
  - [API](#api)
  - [Repository structure](#repository-structure)
- [FHIR data model](#fhir-data-model)
  - [IPS document](#ips-document)
  - [Vital signs (LOINC + UCUM)](#vital-signs-loinc--ucum)
  - [Terminologies](#terminologies)
- [Hosting](#hosting)
- [Data protection & security](#data-protection--security)
- [Getting started](#getting-started)
- [Disclaimer](#disclaimer)
- [License](#license)

---

## Workflow

1. **At the bedside:** The physician signs in to CaseFlow on their phone, opens a new case and picks the template that fits the patient (e.g. ED surgery or ward round).
2. **Documentation:** They work through the form step by step, in the surgery form: patient → history → examination → assessment. Every input is saved locally on the phone right away, so nothing is lost if the app is closed or the connection drops.
3. **Store:** When the case is complete, the phone's web app creates it on the central CaseFlow backend. Without a connection, it stays on the phone as an unsent draft until it can be sent. Later edits on the phone update the case on the backend _(optional)_.
4. **Review on the desktop (any time):** The physician signs in to the same web app on a desktop PC with the same credentials.
   - **Load & view:** open and review cases from the backend.
   - **Update:** complete or correct a case on the backend _(optional)_.
   - **Free text:** the desktop web app requests a free-text report for a case from the backend and copies it straight into the HIS.
   - **Patient document:** either web app can request the case as a patient document from the backend's export endpoint: FHIR R4 resources coded with SNOMED CT, LOINC and UCUM (plus ICD-10-GM for diagnoses), or an IPS document. In the future this file could be imported into the HIS, where the HIS only supports file import.
   - **Direct access:** the backend offers the same export endpoints to other systems, so an HIS could also fetch the data directly, without the web app.
5. **Hand-over to the HIS:** Once the case is in the HIS, the HIS entry is the official record. CaseFlow deletes the case after a defined retention period.
6. **Analytics (planned):** statistics across cases, by accessing the backend directly, based on pseudonymized or aggregated data.

```mermaid
flowchart LR
    subgraph CF [CaseFlow]
        direction LR
        P[Web app on the phone]
        B[Backend<br/>case store, provide api endpoints]
        D[Web app on the desktop]
    end
    F[Analytics]
    H[HIS<br/>official patient record]

    P -- "create / update case" --> B
    B ~~~ D
    D -- "load / update case<br/>get free text<br/>get patient FHIR document" --> B
    D -- "copy free text" --> H
    D -. "import patient FHIR document" .-> H
    B -. "export endpoints (future)" .-> H
    F -. "direct access (planned)" .-> B
```

---

## Features

CaseFlow is **one web app with one login**, for phone and desktop. On the phone, a case can be filled in without a connection once the app is open. Installing it as a Progressive Web App (PWA) is planned. It has two views:

- the **case form**, optimized for phones
- the **dashboard**, optimized for desktop monitors

Both views render the same form definitions, stored as FHIR `Questionnaire`s (see [`packages/form-definitions`](packages/form-definitions/README.md)). A case entered on the phone looks and validates the same way when it is edited on the PC.

### Case form (optimized for phones)

Each template is a wizard with one step per section of the form. After the last step the physician sends the case to the backend. On the PC, the same fields are shown on a single page for editing.

**Case list on the phone:** The phone shows the physician's own cases of the current shift in two groups:

- **Drafts:** cases stored locally on the phone that have not been sent yet, clearly marked as "not sent"
- **Sent:** cases already on the server. They are loaded fresh from the server each time and are not stored on the phone, so they are only visible with a connection.

Older cases are available in the dashboard on the PC.

| Step | Contents (example: ED surgery) |
| ---- | ------------------------------ |
| **1. Patient** | Case number, sex, name, date of birth, triage, location (room, stretcher number) |
| **2. History** | Chief complaint, pain, vegetative history, allergies, past medical and surgical history, long-term medication and anticoagulants, pregnancy, last endoscopies, last meal, GP, referring physician, social history (care level, legal guardian, nursing home, insurance) |
| **3. Examination** | Height, weight, vital signs, general and nutritional condition, heart, lungs, abdomen, digital rectal examination, lab findings, other findings |
| **4. Assessment** | Working diagnosis, plan |

Templates available in the prototype:

| Template | Form | State |
| -------- | ---- | ----- |
| **ED surgery** | `ed-surgery` | Version 1.0.0, with FHIR export |
| **Ward round, visceral surgery** | `ward-round-visceral` | Draft, no FHIR export yet |
| **Thyroid ultrasound** | `thyroid-ultrasound` | Draft, no FHIR export yet |

Possible next templates: internal medicine, orthopedics, neurology, pediatrics.

**Beyond the ED (outlook):** Because forms are data, the same app can serve other settings, such as ward rounds or doctors' practices, with new `Questionnaire`s instead of new code. Only the form and the type of `Encounter` change.

### Offline use & local drafts

Connectivity in the ED is unreliable, and losing ten minutes of history taking is not acceptable. Once the app is open, a case can therefore be filled in and saved without a connection. Opening or reloading the app still needs one, because there is no service worker yet:

| What                  | Offline | How                                                                                     |
| --------------------- | ------- | --------------------------------------------------------------------------------------- |
| Open or reload the app | ❌ _(planned)_ | Needs a service worker that caches the app, and a sign-in, which only works online |
| Fill in a case        | ✅      | The app keeps the last loaded form definitions on the device |
| Save drafts           | ✅      | Autosave after every input to IndexedDB in the browser                                   |
| Send a case           | ❌      | Needs a connection; the draft stays on the phone until then                              |
| See sent cases        | ❌      | Loaded from the server only, by design                                                   |

**Things to watch:**

- **Session:** Signing in again is impossible offline. The session lasts a full shift, and drafts stay editable even if the session has expired. Signing in again is only needed to send.
- **Older form versions:** A draft may be sent after a form was updated. The backend therefore accepts cases built with older form versions.
- **No duplicates:** Each case gets its ID on the phone, so sending it again after a dropped connection does not create a second copy.
- **iOS (once the app can be installed):** Safari and the home-screen app have separate storage. Physicians should then always use the installed app.
- **Native app:** Not needed. If native features are needed later (secure system storage, wristband barcode scanning, distribution via the hospital's device management), the same web app can be wrapped with [Capacitor](https://capacitorjs.com/).

### Dashboard (optimized for desktop)

Saved cases are reviewed, edited and exported in the dashboard. It works on a phone, but it is designed for monitors.

- **Case view**: browse and open saved cases
- **Editing**: complete or correct a case using the same fields as the case form
- **FHIR view**: the stored `QuestionnaireResponse` to copy or download. The extracted FHIR R4 resources are available through the [API](#api) so far.
- **Free-text report** _(planned)_: generate the report and copy it into the HIS

---

## Team & responsibilities

CaseFlow is a student team project. The work is divided into four areas, which the documentation refers to by number:

| # | Area | Responsibilities |
| - | ---- | ---------------- |
| 1 | **Medical domain & use case** | Clinical problem and user needs, clinical content of the forms (fields, answer options, templates), free-text report content and wording, test cases and sample patients, dashboard KPIs |
| 2 | **Backend & FHIR / IPS modelling** | API, data model and storage, extraction from `QuestionnaireResponse` to FHIR resources, IPS document, validation, free-text generation in code, deployment |
| 3 | **Terminologies** | SNOMED CT, LOINC, UCUM, ICD-10-GM, ATC; ValueSets for every answer option; ConceptMaps; code bindings in the FHIR resources; IPS "absent/unknown" codes |
| 4 | **Frontend & prototype** | Web app in HTML, CSS and JavaScript (case form and dashboard), login UI, mobile and desktop UX, demo build |

### Shared contracts

Most problems happen where two areas meet, so these interfaces are agreed on together and changed only by agreement:

| Contract                                                                             | Between          | Format                                                      |
| ------------------------------------------------------------------------------------ | ---------------- | ----------------------------------------------------------- |
| **Form definition**: fields, types, answer options and their codes             | 1 ↔ 3 ↔ 4 ↔ 2 | FHIR `Questionnaire` in [`packages/form-definitions`](packages/form-definitions/README.md) |
| **Terminology bindings**: which code and ValueSet goes into which FHIR element | 3 ↔ 2           | Mapping table in the repo                                   |
| **Extraction mapping**: which answer becomes which FHIR resource and IPS section | 2 ↔ 1 ↔ 3      | SDC extraction templates in the `Questionnaire`, documented in the mapping table ([decision 0002](docs/decisions/0002-template-based-extraction.md)) |
| **API**: endpoints for creating, updating, fetching and exporting cases, incl. free text | 4 ↔ 2   | OpenAPI spec, generated by FastAPI (see [API](#api))        |
| **Free-text report**: structure and wording of the HIS text                    | 1 ↔ 2           | Template with example output                                |

### Working agreements

- Pull requests that touch another area are **reviewed by the people working on that area**.
- The **form definition comes first**: every area depends on it, so areas 1 and 3 define fields *with codes* together, before parallel work starts.
- Architecture decisions (e.g. the storage format) are made by the whole team and recorded as short decision records in `docs/decisions/`.

---

## Architecture

CaseFlow is a **prototype**. The stack is kept deliberately simple:

| Layer    | Technology                                                                                                                      |
| -------- | ------------------------------------------------------------------------------------------------------------------------------- |
| Frontend | One web app for phone and desktop in **plain HTML, CSS and JavaScript**: no framework, no build step. One shared login; drafts are stored on the phone. An installable, offline-capable PWA is planned. |
| Backend  | **Python + [FastAPI](https://fastapi.tiangolo.com/)**, run in **Docker**                                                        |
| Storage  | **JSON files** on disk, one file per case (alternatively one single file). No database, since this is only a prototype.        |
| Hosting  | Locally for the presentation, or on a private personal server (see [Hosting](#hosting))                                        |

### FHIR as the shared data model

The FHIR data model is **defined once** in this repository: the `Questionnaire`s (forms), the resources extracted from them, and the ValueSets behind every answer option (see [FHIR data model](#fhir-data-model)). Every part of the system uses this one model:

- **The web apps speak FHIR.** On phones and desktops, the web app creates, updates and fetches FHIR resources on/from the server. There is no internal format to translate, so the web apps and the server are interoperable by design.
- **The server provides an API endpoint for every function** described in this README, including free-text generation. The web apps contain no business logic of their own beyond rendering the forms and keeping local drafts.
- **Other services can use the same API.** The endpoints are not tied to the web apps, so other systems (e.g. an HIS interface or an analytics tool) can create and read cases the same way.
- **FHIR export runs through the API.** The backend returns a bundle with all extracted resources of a case; an IPS document is planned.

```mermaid
flowchart LR
    P[Web app on the phone<br/>case form, local drafts] -- FHIR over REST --> API
    D[Web app on the PC<br/>dashboard] <-- FHIR over REST --> API
    O[Other services] <-. FHIR over REST .-> API
    API[FastAPI backend<br/>Docker] <--> S[(JSON files<br/>one per case)]
    API -- export --> X[FHIR bundle / IPS document<br/>free-text report]
```

A dedicated FHIR server (e.g. [HAPI FHIR](https://hapifhir.io/)) was considered as storage. For a prototype it adds too much operational effort (Java server, memory, upgrades). Because the data is FHIR already, it can be added later as a storage or export target without changing the web apps.

Form versioning: each `QuestionnaireResponse` refers to the exact `Questionnaire` version it was filled in with.

### API

Draft. FastAPI generates the full OpenAPI spec at `/api/docs`. Details (validation, versions, storage): [`apps/backend`](apps/backend/README.md).

| Endpoint                         | Purpose                                         |
| -------------------------------- | ----------------------------------------------- |
| `GET /api/cases`                 | List cases                                      |
| `GET /api/cases/{id}`            | Load a case                                     |
| `PUT /api/cases/{id}`            | Create or update a case                         |
| `DELETE /api/cases/{id}`         | Delete a case                                   |
| `GET /api/cases/{id}/text`       | Get the free text _(not implemented yet)_       |
| `GET /api/cases/{id}/export`       | Get the case as FHIR resources (IPS document later) |
| `GET /api/questionnaires[/{id}]` | Get the form definitions                        |

### Repository structure

The project is a single repository (monorepo). Everything that runs and is deployed lives in `apps/`. Data and libraries shared by several apps live in `packages/`.

```
caseflow/
├── apps/
│   ├── BACKLOG.md              # known problems and proposed solutions for web and backend (done: BACKLOG-DONE.md)
│   ├── web/                    # web app in HTML, CSS, JS: case form + dashboard (area 4)
│   └── backend/                # FastAPI backend in Docker, incl. docker-compose.yml (area 2)
│       ├── app/fhir_mapping/   # QuestionnaireResponse → FHIR resources, IPS (area 2)
│       └── app/free_text/      # FHIR resources → free-text report with an LLM (planned; areas 1 + 2)
├── packages/
│   ├── form-definitions/       # FHIR Questionnaires (area 1, codes with area 3)
│   └── terminology/            # ValueSets, ConceptMaps (area 3)
├── docs/
│   └── decisions/              # architecture decision records
└── README.md
```

Case data is not part of the repository. The backend writes it as JSON files to a Docker volume that is ignored by git.

---

## FHIR data model

> New to FHIR or the IPS? Start with the [FHIR & IPS guide](docs/fhir-ips-guide.md): the concepts, the field-by-field [mapping table](docs/fhir-ips-guide.md#7-the-mapping-table) and [where to look up codes](docs/fhir-ips-guide.md#where-to-look-things-up). This section is the summary. The mapping table is the detailed version. Where a form has extraction templates (`ed-surgery`), the templates in the `Questionnaire` are binding.

CaseFlow uses FHIR R4 on two layers: **capture** with `Questionnaire` / `QuestionnaireResponse` (see [guide, section 3](docs/fhir-ips-guide.md#3-forms-questionnaire-and-questionnaireresponse)), and **clinical data** with standard resources (see [guide, section 4](docs/fhir-ips-guide.md#4-clinical-resources)). The output targets (IPS, ISiK, KBV, free text) are described in [`packages/form-definitions`](packages/form-definitions/README.md).

```
Questionnaire                 form definition as data, one per template
     │  filled in by the physician
     ▼
QuestionnaireResponse         raw answers of one case
     │  extraction (FHIR SDC, templates in the Questionnaire)
     ▼
Encounter · Patient · Observation · Condition ·
AllergyIntolerance · MedicationStatement · Procedure · Flag  (IPS-aligned)
     │  depending on the target
     ▼
IPS document · ISiK (HIS in German hospitals) · free-text report
```

- **ED documentation** lives in the extracted resources: an `Encounter` for the ED visit (class `EMER`), plus `Observation`s for vital signs, symptoms and examination findings. This covers everything the form records, including the physical examination.
- **IPS alignment:** Wherever an IPS profile exists (`Patient`, `Condition`, `AllergyIntolerance`, `MedicationStatement`, `Procedure`, results), the extracted resources follow it (see [guide, section 5](docs/fhir-ips-guide.md#5-profiles-and-the-ips-profiles)).
- **IPS document:** For further treatment, e.g. at transfer or discharge, an IPS document can be generated from the same resources (planned).
- **Free-text report (planned):** A large language model (LLM) writes the German report for the HIS from the extracted resources. The text is then checked against the data, corrected once if needed, and stored until the data changes. The MVP tests different models through OpenRouter with synthetic patients only; in regular operation the model would be self-hosted in the hospital. Procedure, writing rules and evaluation: [`app/free_text`](apps/backend/app/free_text/README.md).
- **ISiK:** The German FHIR interface specifications for hospital information systems, published by gematik. A real import into a German HIS would most likely go through ISiK. This is an outlook beyond the course project. The ways CaseFlow could be connected to the HIS, directly, through the hospital's communication server or launched from the HIS, are described in [HIS integration](docs/his-integration.md).

### IPS document

The IPS ([hl7.org/fhir/uv/ips](http://hl7.org/fhir/uv/ips)) is a short, international summary of a person's key health data for further treatment. An IPS document is a `Bundle` of type `document`. Its first entry is a `Composition` with LOINC `60591-5` (*Patient summary Document*). After it come the resources that the Composition's sections reference. CaseFlow does not create it yet: `GET /api/cases/{id}/export` returns the extracted resources as a transaction Bundle.

- [Form content in the IPS](docs/ips-mapping.md): which form content belongs to which IPS section, and what is not part of the IPS
- [Guide, section 6](docs/fhir-ips-guide.md#6-fhir-documents-and-the-ips-document): how an IPS document is built
- [Decision 0001](docs/decisions/0001-ips-export.md): IPS version and open questions

### Vital signs (LOINC + UCUM)

| Measurement                        | LOINC                    | UCUM unit  |
| ---------------------------------- | ------------------------ | ---------- |
| Blood pressure panel               | `85354-9`              | –         |
| ↳ Systolic                        | `8480-6`               | `mm[Hg]` |
| ↳ Diastolic                       | `8462-4`               | `mm[Hg]` |
| Heart rate                         | `8867-4`               | `/min`   |
| Respiratory rate                   | `9279-1`               | `/min`   |
| Oxygen saturation (pulse oximetry) | `2708-6` + `59408-5` | `%`      |
| Body temperature                   | `8310-5`               | `Cel`    |
| Body height                        | `8302-2`               | `cm`     |
| Body weight                        | `29463-7`              | `kg`     |

### Terminologies

| Terminology         | Used for                                                                                                           |
| ------------------- | ------------------------------------------------------------------------------------------------------------------ |
| **SNOMED CT** | Problems, symptoms, findings, allergies, procedures, medication. Germany has a national license through the BfArM. |
| **LOINC**     | IPS section codes, vital signs, lab results                                                                        |
| **UCUM**      | All units of measure                                                                                               |
| **ICD-10-GM** | Additional coding for diagnoses (German context)                                                                   |
| **ATC**       | Medication classes                                                                                                 |
| **IPS Absent and Unknown Data** | "No known allergies", "no information about medications" and similar, for the required IPS sections |

Every answer option in the `Questionnaire`s is backed by a **ValueSet**, so the form, the extracted resources, the FHIR export and the free-text report all use the same codes. Where to look up each code system: see the [guide](docs/fhir-ips-guide.md#where-to-look-things-up).

---

## Hosting

The prototype is only run for the presentation, either **locally** (`docker compose up`) or on a **private personal server**. What a hospital would need instead is described in [Production in a hospital](docs/production.md).

---

## Data protection & security

- **Synthetic patients only**, never real patient data.
- **CaseFlow is a temporary store.** The HIS remains the patient record.
- **Only unsent drafts are stored on the phone.** Sent cases are loaded from the server and never kept on the device.
- **A real deployment would run on-premise** in the hospital, so patient data never leaves its network.

Legal basis, hosting options and technical requirements for production: [Production in a hospital](docs/production.md).

---

## Getting started

The backend serves both the API and the web app, so starting it runs the whole stack. With Docker (details in the [backend README](apps/backend/README.md#run)):

```bash
cd apps/backend
cp .env.example .env              # set CASEFLOW_USER and CASEFLOW_PASSWORD_HASH (required)
python3 -m app.passwords          # asks for the password, prints the CASEFLOW_PASSWORD_HASH=... line for .env
docker compose up -d --build
```

Or without Docker, with [uv](https://docs.astral.sh/uv/). The login is off by default; see [Without Docker](apps/backend/README.md#without-docker) for that and for running next to the Docker container:

```bash
cd apps/backend
uv run uvicorn app.main:app --port 8014
```

Then open <http://localhost:8014/> (web app) and <http://localhost:8014/api/docs> (API).

## Disclaimer

**CaseFlow is not a medical device and not intended for clinical use.** It is a prototype from a course project. It has not been certified or approved as a medical device (e.g. under the EU MDR) and has not been clinically validated. Do not use it to document, diagnose or treat real patients. It is used with synthetic patients only (see [Hosting](#hosting)).

## License

_To be decided._
