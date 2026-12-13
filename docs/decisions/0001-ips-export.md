# 0001: IPS export

**Status:** In progress. Only the IPS version is decided so far.
**Area:** 3 (Terminologies), with area 2 (Backend & FHIR / IPS modelling)

## Context

CaseFlow can export a case as an IPS document (`GET /api/cases/{id}/export`, see the [backend README](../../apps/backend/README.md#get-apicasesidexport)). Several things depend on which IPS version we target:

- the profiles the extracted resources declare in `meta.profile` and are validated against
- the ValueSets bound to `AllergyIntolerance.code`, `Condition.code`, `MedicationStatement.medication[x]` and `Procedure.code`
- how the required sections (Problems, Allergies and intolerances, Medication summary) are filled when the form has no entries ("absent/unknown" data)

## Decision 1: IPS version

CaseFlow targets **IPS v2.0.1 (STU 2), based on FHIR R4**.

### Consequences

- The HL7 FHIR validator is run with the package `hl7.fhir.uv.ips#2.0.1`.
- Links to the IPS guide in the [FHIR &amp; IPS guide](../fhir-ips-guide.md) and the READMEs should point to the STU 2 release, not only to the guide's current-version URL, which may change.
- Tutorials and examples written for STU 1 may differ from STU 2, especially in how absent/unknown data is coded. Check them against the STU 2 pages before use.

## Open decisions

To be added to this record as they are made:

- [ ] **Absent/unknown codes** for the required sections: which code system and codes for "no known …" and "no information about …"
- [ ] **Form answers → IPS:** what Yes / No / unanswered of `allergies-known`, `past-conditions-known`, `past-surgeries-known` and `long-term-medication` become (resource + code, or an empty section)
- [ ] **`Composition.section.emptyReason`:** when to use it instead of an entry with an absent/unknown code
- [ ] **Optional sections** (e.g. History of procedures): leave out when empty, or fill with a code?

## To do

Based on the Composition profile (`Composition-uv-ips` 2.0.1) and the artifact list of the IPS guide.

### Absent and unknown data (area 3)

- [X] **"No" answers → SNOMED CT "no known" codes.** In IPS 2.0.1 these are part of the normal ValueSets; there is no separate IPS absent/unknown code system any more. The SNOMED code goes into the entry (e.g. `AllergyIntolerance.code`), the LOINC code is the section heading (`Composition.section.code`). All verified:
  - [X] `allergies-known` = No → SNOMED `716186003` No known allergy
    - section: LOINC `48765-2` Allergies and adverse reactions Document
  - [X] `long-term-medication` = No → SNOMED `787481004` No known medications
    - section: LOINC `10160-0` History of Medication use Narrative
  - [X] `past-surgeries-known` = No → SNOMED `787480003` No known procedures
    - section: LOINC `47519-4` History of Procedures Document
  - [X] all three are extracted by a template that applies only to the answer No: `tpl-no-known-allergy`, `tpl-no-known-medications`, `tpl-no-known-procedures` in `ed-surgery`. `Procedure.performed[x]` is required in `Procedure-uv-ips`, so `tpl-no-known-procedures` sets `_performedDateTime` to data-absent-reason `not-applicable`, as `tpl-no-known-medications` does for `effective[x]`.
  - [ ] `past-conditions-known` = No → no resource for now. *Problems – IPS* has no fitting SNOMED CT concept for "no known past illness", and `160245001` would contradict the acute problem. The optional section History of past illness is left out.
  - [X] no current problems → SNOMED `160245001` No current problems or disability
    - section: LOINC `11450-4` Problem list - Reported
- [X] **Rule `ips-comp-1` checked** in `StructureDefinition-Composition-uv-ips.json`: "Either section.entry or emptyReason are present", severity `error`. It applies **only to the three required sections** (Problems, Allergies, Medication summary). Optional sections (vital signs, procedures, …) are left out of the document when there is no data.
- [X] **Unanswered → `Composition.section.emptyReason`:** checked against the guide's example "Bundle – No Information in Required Sections" (`Bundle-bundle-no-info-required-sections.json`). All three required sections have no `entry`, only:
  - `emptyReason` = `unavailable` (system `http://terminology.hl7.org/CodeSystem/list-empty-reason`), text "No information available"
- [ ] **Decide the `emptyReason` code** for an unanswered form question: `unavailable` (as in the IPS example; the form cannot tell "not asked" from "could not be obtained") or `notasked`. Recommendation: `unavailable`.
- [ ] **Compare with the remaining examples** "AllergyIntolerance – No Known Allergies" and "Procedure: Missing Data" (which fields they fill, e.g. `clinicalStatus`, `verificationStatus`).
- [ ] **Decide what fills the Problems section:** chief complaint and current symptoms as `Condition`s (the ValueSet *Problems – IPS* allows clinical findings), or `160245001` / `emptyReason`. The form has no "current problems?" question, so this needs area 1.

### Codes against the IPS ValueSets (area 3)

- [ ] Check every code the export uses against its binding:
  - allergies → *Allergies & Intolerances – IPS* (substances, products)
  - problems and past problems → *Problems – IPS* (clinical findings, situations, events)
  - procedures (past surgeries, colonoscopy, gastroscopy) → *Procedures – IPS*
  - medication → *Medications – IPS* or *WHO ATC – IPS*
- [ ] List the codes that fall outside these ValueSets, e.g. qualifier values such as `17621005 |Normal|`.
- [ ] Decide for allergies, past conditions, past surgeries and medication: coded pick list (open-choice), or free text in `code.text` only. Free text is valid IPS, but carries no codes.
- [ ] Split past conditions: ongoing chronic conditions go to Problems (`11450-4`), resolved ones to History of past illness (`11348-0`).

### Scope of the IPS document (areas 2 + 3)

- [ ] **Required sections** (always present): Problems, Allergies and intolerances, Medication summary.
- [ ] **Decide the optional sections:**
  - [ ] Vital signs (`8716-3`): FHIR core vital signs profiles; LOINC + UCUM already defined
  - [ ] History of procedures (`47519-4`)
  - [ ] History of past illness (`11348-0`)
  - [ ] Social history (`29762-2`): care level, nursing home, as plain `Observation`s
  - [ ] Results (`30954-2`): only with real LOINC lab values, not the current summary checkboxes
  - [ ] Alerts (`104605-1`): "CAVE Blutverdünner" (anticoagulants) as `Flag – Alert (IPS)`?
- [ ] **Record the excluded artifacts and why:** pregnancy, immunization, devices, radiology/imaging, specimen and pathology, tobacco/alcohol, EDQM, `$summary` operation and CapabilityStatement (CaseFlow is an IPS *Creator*, not an IPS Server).

### Composition header (area 2, with area 3)

- [ ] `status`, `type` (LOINC `60591-5`), `subject` (Patient IPS), `date`, `title` (the IPS example uses `final` and "International Patient Summary")
- [ ] `author` (1..*): no login yet, so decide on a fallback (`Device` "CaseFlow" or `Organization`). The IPS example uses an `Organization` as author, so the hospital / ED as `Organization` is an accepted option.
- [ ] `identifier`: new UUID per export
- [ ] `event:careProvisioningEvent` (`PCPR`) with the ED visit as `period`? (used the same way in the IPS example)
- [ ] **`section.text` is required in every section:** decide how the readable narrative is generated (reuse the free-text report?). The published IPS example JSON shows only `"status": "generated"` without a `div`; our output still needs the HTML `div`, which FHIR requires.
- [ ] `meta.profile` on every resource in the Bundle (e.g. `…/AllergyIntolerance-uv-ips`)

### Validation and documentation

- [ ] Hand-code one synthetic IPS Bundle (minimal: Patient + the three required sections) and validate it with `hl7.fhir.uv.ips#2.0.1`.
- [ ] Update the docs that still describe the STU 1 approach: [README](../../README.md) ("Required sections", "Terminologies" table) and the [FHIR &amp; IPS guide](../fhir-ips-guide.md) ("Where to look things up") name the *IPS Absent and Unknown Data* code system, which 2.0.1 no longer uses.
- [ ] Add the decided codes and sections to the [mapping table](../mapping/ed-surgery.csv) (columns "Code system + code" and "IPS section / profile").
- [ ] Turn the open decisions above into decisions in this record once they are made.

## Sources

- IPS implementation guide: [https://hl7.org/fhir/uv/ips/](https://hl7.org/fhir/uv/ips/)
- Published versions of the IPS guide: [https://hl7.org/fhir/uv/ips/history.html](https://hl7.org/fhir/uv/ips/history.html)
