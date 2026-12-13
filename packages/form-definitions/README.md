# packages/form-definitions

The shared form definitions: which fields each template (General, Surgery, Respiratory, …) has, their types, answer options and the code behind each answer option. They are stored as **FHIR `Questionnaire`** resources.

Used by the web app (rendering and validation) and by the backend (storage, extraction and export). This is the first contract the team agrees on.

**Owner:** Area 1 (clinical content). The codes are added together with area 3.

---

## Forms as data, not code

Each form is a FHIR `Questionnaire`, stored as a JSON file. The web app renders any `Questionnaire` generically. It does not contain a hard-coded React component per form.

A new form is therefore a new JSON file, not new code. That matters beyond the ED: the same approach works for a ward round, a GP practice or another specialty.

## Data flow

```
Questionnaire                 form definition, one per template (this package)
     │  filled in by the physician (apps/web)
     ▼
QuestionnaireResponse         raw answers of one case, including the form version
     │  extraction (FHIR SDC)
     ▼
Encounter · Patient · Observation · Condition ·
AllergyIntolerance · MedicationStatement · Procedure
     │  depending on the target
     ▼
IPS document · ISiK (HIS in German hospitals) · KBV profiles (practices) · free-text report
```

## Two layers

Both layers are needed. They answer different questions:

| Layer             | FHIR                                       | Answers                                                                 |
| ----------------- | ------------------------------------------ | ----------------------------------------------------------------------- |
| **Capture**       | `Questionnaire` / `QuestionnaireResponse`  | *How* is data collected? Which fields, in which order, under which conditions? |
| **Clinical data** | `Encounter`, `Observation`, `Condition`, … | *What* has been documented medically?                                   |

A `QuestionnaireResponse` on its own is hard to reuse. A question like "all patients with systolic BP above 180" would have to understand every form separately. Extraction turns the answers into standard resources that can be searched, exported and analyzed the same way regardless of which form produced them.

## What `Questionnaire` provides

FHIR R4 and the Structured Data Capture (SDC) implementation guide already cover most of what the forms need:

| Need                                         | FHIR / SDC feature                                                    |
| -------------------------------------------- | --------------------------------------------------------------------- |
| Answer options with codes                    | `answerOption` or `answerValueSet`, bound to ValueSets from `packages/terminology` |
| Show a question only if another is answered  | `enableWhen` (e.g. details only if "chest pain = yes")                |
| Required fields, repeating groups            | `required`, `repeats`, `group` items                                  |
| Calculated fields (e.g. BMI)                 | SDC `calculatedExpression`                                            |
| Link an item to a clinical code              | `item.code` (SNOMED CT, LOINC)                                        |
| Turn answers into resources                  | SDC template-based extraction: contained resource templates, `templateExtract` on the items |

## Extraction: from answers to resources

Which answer becomes which FHIR resource, with which code, is defined **in the Questionnaire itself**, with SDC template-based extraction ([decision 0002](../../docs/decisions/0002-template-based-extraction.md)). The backend extracts every form with the same generic code.

- Every resource a case can become has a **template** in `Questionnaire.contained`: a FHIR resource with its fixed content (profile, codes, status), plus FHIRPath expressions where the answers go (`templateExtractValue`).
- The item the resource comes from carries a **`templateExtract`** extension pointing to the template. On a repeating group, one resource is extracted per entry.
- A `templateExtractContext` on the template's root element makes the resource conditional. Examples:
  - `where(answer.value.code = 'N')` → "No known allergy" only for "No"
  - `answer.value` → one resource per selected answer
- `extractAllocateId` on the root gives Patient, Encounter and other referenced resources their `fullUrl`. The other templates refer to them as `%PatientId`, `%EncounterId`, ….
- Templates refer to items by **linkId**. Renaming a linkId changes the mapping.

The [mapping table](../../docs/fhir-ips-guide.md#7-the-mapping-table) documents every field, its template and its IPS section. In `ed-surgery` the templates are binding. `ward-round-visceral` and `thyroid-ultrasound` still use observation-based extraction.

Modelling negative findings cleanly is one of the most demanding parts of this project, and a good place to show terminology and modelling skills.

## The setting lives in the `Encounter`

Below the `Encounter`, vital signs, allergies and medication are modelled the same way in every setting. Only the `Encounter` and the `Questionnaire` change:

| Setting                  | `Encounter.class` | Example `Questionnaire`   |
| ------------------------ | ----------------- | ------------------------- |
| Emergency department     | `EMER`            | `ed-general`              |
| Ward round               | `IMP`             | `ward-round-visceral` _(example)_ |
| GP / specialist practice | `AMB`             | `practice-visit` _(outlook)_ |

## Output targets

### IPS (International Patient Summary)

An HL7 FHIR implementation guide (also ISO 27269) for a short, international summary of a person's key health data: problems, allergies and medication (required), plus results, procedures, vital signs and more. It is meant for further treatment, e.g. after transfer, at discharge or abroad.

The IPS is a *summary of the person*, not documentation of one visit, so ED-specific content such as the physical examination has no place in it. CaseFlow therefore:

- builds its extracted resources on the IPS profiles wherever they fit (`Condition`, `AllergyIntolerance`, `MedicationStatement`, …), so they are **IPS-aligned**
- can generate an IPS document from them for further treatment

### ISiK (Informationstechnische Systeme in Krankenhäusern)

German FHIR specifications published by gematik on a legal mandate (SGB V). They define the FHIR interfaces that hospital information systems in Germany must offer. Vendors have to get their ISiK conformance confirmed.

- **IPS** is a *document* for further treatment, international.
- **ISiK** is an *interface* inside a German hospital, through which other systems can read data from the HIS and, depending on the module, write to it.

ISiK is split into modules, e.g. Basis (patient, encounter, diagnoses, procedures, coverage), vital signs and body measurements, medication, document exchange and scheduling. Work on a forms module based on `Questionnaire` may also be under way; check the current status.

A real path *into* a German hospital's HIS would most likely go through ISiK, not the IPS.

### KBV profiles (practices)

ISiK does not apply to doctors' practices. There, the FHIR profiles of the KBV, such as the Medical Information Objects (MIO), are the relevant specifications. This is an outlook for a later practice version.

### Free-text report

Generated from the extracted data for copy-and-paste into the HIS. Structure and wording are owned by area 1.

## Versioning

Definitions are **versioned** (`Questionnaire.version`). Each `QuestionnaireResponse` refers to the exact version it was filled in with (`questionnaire = <url>|<version>`). Drafts written offline may be sent after an app update, so the backend accepts older versions.

Versions follow SemVer (`artifact-versionAlgorithm`). Since the extraction templates live in the `Questionnaire` ([decision 0002](../../docs/decisions/0002-template-based-extraction.md)), every change to the fields, answer codes or templates of a released version needs a new version:

- The previous version is kept unchanged as `questionnaires/archive/<id>-<version>.json`, so cases filled in with it are still validated and extracted as they were meant.
- The backend loads every file below `questionnaires/`, the archive included, indexed by `url|version`. A new case gets the newest version.
- `packages/terminology/sync_valuesets.py` skips the archive: archived files keep their ValueSet copies as they were.

| Form | Current | Archived |
|---|---|---|
| `ed-surgery` | 1.0.0 | 0.4.0 |

## Tools worth evaluating

- [Smart Forms](https://github.com/aehrc/smart-forms) (CSIRO): a `Questionnaire` renderer built in React, with SDC support. It is useful at least as a reference for what our own renderer needs to handle.
- LHC-Forms (U.S. National Library of Medicine): another widely used `Questionnaire` renderer.

## Scope for the course project

- **Build:** one `Questionnaire` (`ed-general`) end to end: rendering, `QuestionnaireResponse`, extraction, IPS-aligned resources, free-text report.
- **Outlook only:** further ED templates, the ward round and practice settings, ISiK and KBV. These belong in the presentation as "the same principle works for …", not in the prototype.

## Suggested layout

```
packages/form-definitions/
├── questionnaires/          one Questionnaire per template
│   ├── ed-general.json
│   ├── ed-surgery.json
│   ├── ed-respiratory.json
│   ├── ward-round-visceral.json   example beyond the ED: postoperative ward round
│   ├── thyroid-ultrasound.json    draft: thyroid ultrasound report (repeating nodule and lymph node groups, TI-RADS)
│   └── archive/                   earlier versions, unchanged (e.g. ed-surgery-0.4.0.json)
├── examples/                filled-in QuestionnaireResponses for the synthetic test patients
├── preview.html             preview for any Questionnaire file
└── README.md
```

Answer lists that are shared across forms (ValueSets, CodeSystems) live in `packages/terminology`, and the extraction logic lives in the backend (`apps/backend/app/fhir_mapping`).

## Preview

[`preview.html`](preview.html) renders any `Questionnaire` the way the case form will: open it in a browser, then pick or drag in a JSON file such as `questionnaires/ed-surgery.json`. It shows the generated `QuestionnaireResponse` live and can show the linkIds and codes of every question. The file is read in the browser only, nothing is uploaded. After changing a JSON file, load it again.
