# 0002: Template-based extraction

**Status:** Decided (2026-12-09)
**Area:** 2 (Backend & FHIR / IPS modelling), with areas 1 and 3

## Context

A case is stored as a `QuestionnaireResponse`. The backend turns it into FHIR resources (`Patient`, `Encounter`, `Observation`, `Condition`, …) and from those into a collection Bundle and an IPS document. This should work generically: a new form must not need new backend code. So everything the extraction needs has to be stored in the `Questionnaire` itself.

Until now, the rules were in [`docs/mapping/ed-surgery.csv`](../mapping/ed-surgery.csv) and were meant to be coded by hand in the backend. The Questionnaire only carried SDC extensions for the simple cases (`observationExtract` for 18 items, `definitionExtract` for `Patient`).

## Options

SDC 4.0.0 (STU 4, FHIR R4) defines four extraction mechanisms:

- **Observation-based** (`observationExtract`): mature (FMM 4), but it only covers `Observation.value` from one answer. No `bodySite`, notes, conditional resources or other resource types.
- **Definition-based** (`definitionExtract`): draft (FMM 0). It needs the profiles' StructureDefinitions to resolve the element paths, and conditional resources and fixed values are awkward.
- **Template-based** (`templateExtract`): draft (FMM 0). Contained resource templates with FHIRPath expressions; covers every rule of the mapping table.
- **StructureMap-based**: the most powerful option, but it needs a FHIR Mapping Language engine (Java) and expertise that the team does not have.

## Decision

1. **Template-based extraction only.** `observationExtract`, `observation-extract-category` and `definitionExtract` are removed from `ed-surgery`. `item.definition` stays as metadata: the web app finds the identifying fields with it. It does not trigger any extraction.
2. **One template per resource**, contained in the Questionnaire and referenced by `templateExtract` on the item it is extracted from. The ~40 Observations each have their own template rather than a few generic ones: code, category, unit and special cases are visible in the template.
3. **Conditional resources:** a `templateExtractContext` on the **root element of a template** decides whether the resource is extracted. No result: no resource. Several results: one resource per result. SDC defines this only for elements and for `templateExtractBundle` entries. This is our own interpretation and our extractor must implement it. Examples:
   - `where(answer.value.code = 'N')`: "No known allergy"
   - `where(answer.value = true)`: colonoscopy
   - `answer.value`: one Observation per selected answer
4. **Patient and Encounter are extracted from the form.** `extractAllocateId` on the root allocates `PatientId`, `EncounterId`, `ChiefComplaintId` and `LocationId`. The templates reference these variables, so `QuestionnaireResponse.subject` and `.encounter` are not needed. The `Encounter` template is on the Questionnaire root (always extracted, class `EMER`).
5. **Anticoagulants:** a `Flag` (alert) plus an own `MedicationStatement` with `effectivePeriod.end` = last intake. It may duplicate an entry of the medication list.
6. The **Questionnaire is binding.** The mapping table documents the templates (column "Extraction rule" names them) and the IPS sections.

## Consequences

- **The backend needs a generic extractor** (`apps/backend/app/fhir_mapping`) for the subset used here:
  - `extractAllocateId`
  - `templateExtract` on the root and on items
  - `templateExtractContext` and `templateExtractValue` on elements, on `_primitive` siblings and, as described above, on a template's root
  - a transaction Bundle as output

  FHIRPath runs on `fhirpathpy`. Two points to watch:
  - Expressions on a `QuestionnaireResponse.item` need the type `QuestionnaireResponse.item` (otherwise `answer.value` is empty).
  - `$this` cannot be used at the top level; templates use `first()` instead.

  A test extractor along these lines produced valid R4 resources for three sample responses (52, 9 and 5 resources, all references resolved).
- **Maturity:** the template extensions are draft, FMM 0, and may change in a later SDC version. We pin SDC 4.0.0. The reference implementation `@aehrc/sdc-template-extract` (Smart Forms) currently has open bugs:
  - root templates are not extracted ([#2169](https://github.com/aehrc/smart-forms/issues/2169))
  - root contexts are not supported ([#2170](https://github.com/aehrc/smart-forms/issues/2170))

  It therefore cannot serve as a reference for `ed-surgery` yet.
- **linkIds are part of the contract:** templates refer to them in FHIRPath. Renaming a linkId silently breaks the mapping. Golden-file tests (QuestionnaireResponse → expected Bundle) catch this.
- **Repeating groups:** one resource per allergy, condition, surgery or medication needs one `QuestionnaireResponse.item` per entry. `preview.html` and the web app do this (one entry per box, "+ add"); the stack tests send every form with two entries per repeating group.
- **The Questionnaire grows** (about 3,100 lines instead of 1,700) and changes to the mapping are changes to the Questionnaire. They need a new `version`; old versions stay available so old cases are extracted as they were meant.
- **Not in the Questionnaire:** the IPS document (Composition, sections, `emptyReason`, narrative). It is built from the extracted resources by rules on resource type, profile, category and clinical status, and does not depend on the form.
