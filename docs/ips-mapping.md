# Form content in the IPS

Which content of the CaseFlow forms belongs to which section of an International Patient Summary (IPS) document, and what is not part of it. This is the overview; the [mapping table](mapping/ed-surgery.csv) has the detail for each question of `ed-surgery`.

**Status:** the resources are extracted for `ed-surgery`. The IPS document itself is not implemented yet. For the basics, see the [FHIR & IPS guide](fhir-ips-guide.md#6-fhir-documents-and-the-ips-document).

## Form content → IPS sections

| Form content                                              | IPS section (LOINC)                      | Resource / profile                                  | Terminology                               |
| --------------------------------------------------------- | ---------------------------------------- | --------------------------------------------------- | ----------------------------------------- |
| Patient demographics                                      | – (`Composition.subject`)             | `Patient` (IPS)                                   | –                                        |
| Chief complaint, current symptoms                         | Problems (`11450-4`), if modelled as `Condition` | `Condition` (IPS) or `Observation` _(open)_ | SNOMED CT                       |
| Allergies                                                 | Allergies and intolerances (`48765-2`) | `AllergyIntolerance` (IPS)                        | SNOMED CT                                 |
| Long-term medication                                      | Medication summary (`10160-0`)         | `MedicationStatement` (IPS), `Medication` (IPS) | SNOMED CT, ATC                            |
| Past medical history                                      | History of past illness (`11348-0`)    | `Condition` (IPS)                                 | SNOMED CT, ICD-10-GM as additional coding |
| Past surgeries                                            | History of procedures (`47519-4`)      | `Procedure` (IPS)                                 | SNOMED CT                                 |
| Vital signs, height, weight                               | Vital signs (`8716-3`)                 | `Observation` (FHIR vital signs profiles)         | LOINC, UCUM                               |
| Lab findings                                              | Results (`30954-2`)                    | `Observation` (IPS results profiles)              | LOINC, SNOMED CT                          |
| Social history (care level, nursing home)                 | Social history (`29762-2`)             | `Observation`                                     | SNOMED CT / LOINC _(to be modelled)_    |

**Required sections:** The IPS requires *Problems*, *Allergies and intolerances* and *Medication summary*. They must be present even when the form has no entries. For that case the IPS defines explicit codes such as "no known allergies" or "no information about medications". In IPS 2.0.1 these are SNOMED CT codes. Which "No" answers get such a code, and what happens to unanswered questions, is described in [decision 0001](decisions/0001-ips-export.md#absent-and-unknown-data-area-3).

## Outside the IPS scope

The IPS summarizes a *person*; it does not document a single visit. These form fields are therefore not part of the IPS document:

- Physical examination findings (heart, lungs, abdomen, extremities, general condition)
- ED context: room, stretcher number, last meal, GP, referring physician, legal guardian, insurance

They are not lost: they live in other extracted resources (`Encounter`, `Observation`, `Patient.generalPractitioner`, `Patient.contact`, `Coverage`) and in the free-text report. The [mapping table](fhir-ips-guide.md#7-the-mapping-table) gives the exact element for each field.
