# packages/terminology

ValueSets, ConceptMaps and code bindings: SNOMED CT, LOINC, UCUM, ICD-10-GM, ATC, plus the IPS "absent/unknown" codes.

**Owner:** Area 3 (Terminologies)

## ValueSets

Every answer list of a form is a ValueSet in [`valuesets/`](valuesets), one file per ValueSet:

- **File name = `id`**, canonical URL `https://caseflow.example/ValueSet/<id>`, with a `version`.
- **`display`** holds the official term of the code system; the German label shown in the form is a `designation` with `language: de`.
- **Subsets of IPS or German ValueSets** say so in `description` (e.g. *all codes are in problems-uv-ips*). The codes were checked on tx.fhir.org and tx.fhir.de.

A Questionnaire uses a ValueSet with `answerValueSet: "#<id>"` and carries an identical copy of it in `contained`. The form preview and the backend can only read contained ValueSets; there is no terminology server. The files here are the source; never edit the copies in the Questionnaire by hand:

```bash
python3 packages/terminology/sync_valuesets.py          # write the copies into the Questionnaires
python3 packages/terminology/sync_valuesets.py --check  # exit 1 if a copy is missing or differs
```

Archived Questionnaire versions (folders named `archive`) are never touched.

**Exception:** a list stays inline as `answerOption` if it needs an exclusive option (`questionnaire-optionExclusive`, e.g. „Unauffällig“) or text options. A ValueSet can carry neither. In ed-surgery these are Stuhlgang, Miktion, Herz- und Lungenauskultation, DRU-Befund and Laborbefunde.

## ConceptMaps

[`conceptmaps/`](conceptmaps) maps the codes of one ValueSet (`sourceCanonical`) to another code system, with an `equivalence` per pair (`narrower` and `inexact` need a `comment`):

- **`working-diagnosis-snomed-to-icd10gm`**: the working diagnoses (SNOMED CT, `working-diagnosis-surgery`) to ICD-10-GM 2026. The pairs were chosen by the project and all codes checked on tx.fhir.de; they are not taken from an official map.

Extraction templates cannot look codes up in a ConceptMap, so the template keeps the target codes as fixed codings (`tpl-working-diagnosis`: one coding per diagnosis, selected with `templateExtractContext` `answer.value.ofType(Coding).where(code = '<SNOMED CT code>')`). `sync_valuesets.py --check` fails if those codings differ from the ConceptMap, or if the ConceptMap does not cover exactly the codes of its ValueSet. It does not rewrite templates: change the ConceptMap and the template together.

## IPS Structures

Reference files from the IPS 2.0.1 implementation guide (Composition profile, a Bundle example).
