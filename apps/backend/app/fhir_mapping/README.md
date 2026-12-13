# app/fhir_mapping

Extraction: turns a case's `QuestionnaireResponse` into FHIR R4 resources (`Patient`, `Encounter`, `Observation`, `Condition`, …) in a transaction Bundle. The rules come from the SDC extraction templates in the `Questionnaire`. The decision behind this is [ADR 0002](../../../../docs/decisions/0002-template-based-extraction.md) (ADR = architecture decision record, see `docs/decisions/`).

The extractor produces what the templates describe and nothing more. It does not make resources IPS-conformant. Whether a resource conforms to an IPS profile depends on its template. Some templates declare an IPS profile in `meta.profile` (e.g. `Patient-uv-ips`, `Condition-uv-ips`). Others declare base FHIR profiles (vital signs) or none (`Encounter`, `Location`, most findings). A declared profile is a claim, not a guarantee, so the extracted resources still have to be validated against it. The IPS document will be built from the extracted resources in a separate step (not implemented yet).

Part of the backend (`apps/backend`), used by the API. Formerly planned as `packages/fhir-mapping`.

**Owner:** Area 2 (Backend & FHIR / IPS modelling)

**Status:** implemented, used by [`GET /api/cases/{id}/export`](../../README.md#get-apicasesidexport). Background and open questions: [PLAN.md](PLAN.md).

## Modules

| File | Content |
| --- | --- |
| [`extract.py`](extract.py) | Step 1, `extract_resources()`: the resources of a case. Step 2, `build_bundle()`: the transaction Bundle. Also `has_templates()` and `check_templates()` for a form |
| [`fhirpath.py`](fhirpath.py) | Evaluates the FHIRPath expressions with fhirpathpy |

The code is **independent of any form**: it contains no linkIds, form names or template names. To make a form exportable, add templates to its Questionnaire. No Python change is needed.

---

## Background: SDC

FHIR itself only defines the form resources: `Questionnaire` (the empty form) and `QuestionnaireResponse` (the answers). It does not say how answers become clinical resources such as an `Observation`.

**SDC (Structured Data Capture)** is an official FHIR implementation guide from HL7 ([hl7.org/fhir/uv/sdc](https://hl7.org/fhir/uv/sdc/)). It adds features to forms as **extensions**, identified by their URL. Examples are sliders, calculated fields and **extraction**: turning a `QuestionnaireResponse` into resources. We pin **SDC 4.0.0** (for FHIR R4). SDC only defines what the extensions mean. Running them is the job of this module.

## The problem

A stored answer looks like this:

```json
{ "linkId": "heart-rate", "answer": [{ "valueInteger": 92 }] }
```

The backend has to turn it into:

```json
{
  "resourceType": "Observation",
  "code": { "coding": [{ "system": "http://loinc.org", "code": "8867-4" }] },
  "valueQuantity": { "value": 92, "unit": "/min", "system": "http://unitsofmeasure.org", "code": "/min" },
  "subject": { "reference": "urn:uuid:…" },
  "effectiveDateTime": "2026-11-23T14:30:00Z"
}
```

The rules for this live **in the Questionnaire as data**, not in Python. A new form then needs no new backend code. The extractor is generic.

## How template-based extraction works

1. **Templates.** The Questionnaire's `contained` list holds one template per kind of resource (`tpl-heart-rate`, `tpl-no-known-allergy`, …, about 60 in `ed-surgery`). A template is a nearly complete resource. The fixed parts (LOINC code, unit, category, profile) are already filled in. Where something from the answers belongs, there is a **placeholder**: an extension holding a FHIRPath expression.
2. **The pointer.** A form item names its template with the `templateExtract` extension, e.g. on the item `heart-rate`: `template = #tpl-heart-rate`, `fullUrl = …`. Meaning: "from this item's answers, build resources using that template". `templateExtract` on the Questionnaire root works the same way, with the whole response as the item (the `Encounter` is extracted like this, always exactly once).
3. **Shared ids.** All resources of a case must point to the same `Patient` and `Encounter`. The root extension `extractAllocateId` names variables (`PatientId`, `EncounterId`, `ChiefComplaintId`, `LocationId`). Before extraction the extractor creates one fresh id per name (e.g. `urn:uuid:…`). Templates use them as `%PatientId`, and the `fullUrl` of `templateExtract` gives the resource that id.
4. **The extractor** walks the response. For every answered item whose Questionnaire item has `templateExtract`, it copies the template, evaluates the placeholders against that response item, removes all SDC extensions, and adds the result to a **transaction Bundle**.

## The two placeholder types

Both placeholders are extensions holding a FHIRPath expression. Every expression is evaluated with a **current focus**. At the start, the focus is the `QuestionnaireResponse.item` that the template belongs to. Variables available everywhere: `%resource` (the whole `QuestionnaireResponse`) and the allocated ids (`%PatientId`, …).

### `templateExtractValue`: "put the result here"

The element with this extension is **replaced by the result** of the expression. If the result is empty, the element is **removed**.

On a complex element, the extension sits inside the element. The whole element is replaced. From `tpl-pain-location-coded`:

```json
"bodySite": { "coding": [ { "extension": [{ "url": "…templateExtractValue", "valueString": "first()" }] } ] }
```

The `Coding` placeholder is replaced by the Coding that `first()` returns.

On a primitive (string, date, number), JSON cannot hold an extension inside the value. FHIR JSON therefore puts it in a sibling key with a leading underscore (`_effectiveDateTime` belongs to `effectiveDateTime`). From `tpl-heart-rate`:

```json
"_effectiveDateTime": { "extension": [{ "url": "…templateExtractValue", "valueString": "%resource.authored" }] }
```

Result: `"effectiveDateTime": "2026-11-23T14:30:00Z"`, and `_effectiveDateTime` is removed.

### `templateExtractContext`: "only if, and how often"

The element with this extension is kept **only if** the expression returns something. It is **repeated once per result**. Inside the element, each result becomes the **new focus**, so the expressions inside refer to it and not to the item.

| Result of the context expression | What happens to the element |
| --- | --- |
| empty | element is removed |
| one result | element is kept once; inner expressions see that result |
| several results | one copy per result |

From `tpl-heart-rate`:

```json
"valueQuantity": {
  "extension": [{ "url": "…templateExtractContext", "valueString": "answer.value" }],
  "_value": { "extension": [{ "url": "…templateExtractValue", "valueString": "first()" }] },
  "unit": "/min", "system": "http://unitsofmeasure.org", "code": "/min"
}
```

`answer.value` returns `92`, so `valueQuantity` is kept, and inside it `first()` (on the focus `92`) fills `value`. Without an answer, `valueQuantity` disappears.

**Our extension of SDC (ADR 0002, decision 3):** a `templateExtractContext` on the **root of a template** decides whether the **whole resource** is created, and how many. SDC does not define this, so other SDC tools ignore it.

- `tpl-no-known-allergy`, context `where(answer.value.code = 'N')`. If the question "allergies known?" was answered "No" (`N`), one `AllergyIntolerance` "No known allergy" is created. Otherwise none.
- `tpl-pain-location-coded`, context `answer.value.ofType(Coding)`. The item `pain-location` allows several answers. With three ticked locations, three `Observation`s are created. Each sees its own Coding as focus, so `first()` in `bodySite` gives that location.

Rule of thumb: **context = whether and how often; value = what goes in.**

## fhirpathpy

The placeholders are written in **FHIRPath**, the query language of FHIR. Something must evaluate them. [`fhirpathpy`](https://pypi.org/project/fhirpathpy/) is a FHIRPath engine for Python that works on plain dicts:

```python
from fhirpathpy import evaluate
from fhirpathpy.models import models

evaluate(item, {"base": "QuestionnaireResponse.item", "expression": "answer.value"},
         {"resource": response, "PatientId": patient_id}, models["r4"])   # -> [92]
```

`fhir.resources` cannot do this. It only checks the structure of a resource. The two are used side by side.

Three things to know, all handled in `fhirpath.py`:

1. **Pass the type of the focus.** In JSON the answer is stored as `valueInteger`, `valueCoding`, … FHIRPath calls all of them `value`. fhirpathpy only knows this mapping if it knows that the data is a `QuestionnaireResponse.item`, so the expression is passed as `{"base": "QuestionnaireResponse.item", "expression": …}` together with the R4 model. Without it, `answer.value` returns `[]`. There is no error, so every value would silently be missing.
2. **`$this` at the start of an expression.** `$this` ("the current value") raises a `KeyError` in fhirpathpy when it stands at the top level. `fhirpath.py` therefore evaluates every expression inside `select(…)`, which defines it. The templates of `ed-surgery` use `first()` instead, which gives the same result for a single value. Both work.
3. **Syntax errors are ignored.** fhirpathpy evaluates `1 2` to `1` and drops everything after a surplus bracket. `fhirpath.py` checks the syntax first and raises an error.

## FHIR version: R4 vs. R4B

Decided in [ADR 0003](../../../../docs/decisions/0003-fhir-r4b-structural-validation.md).

The project targets **FHIR R4** (4.0.1), which is also the version SDC 4.0.0 and IPS are built on. `fhir.resources`, which the backend uses for structural validation, has offered **no R4 module since version 7.0**, only R4B (4.3.0), R5 and STU3. The backend therefore validates with `fhir.resources.R4B`. Downgrading to `fhir.resources` 6.x would bring back R4, but on the old Pydantic 1, which current FastAPI does not use.

R4B is a small update of R4. Most changes are in resources we do not use (medicinal product definitions, evidence, subscriptions). The resources and data types CaseFlow uses are, as far as we know, essentially the same. Using R4B for the structural check is therefore fine. It is not a proof of R4 or IPS conformance. For that, the extracted resources and the IPS document should be checked with the official HL7 FHIR validator against R4 and the IPS profiles. Track any R4/R4B difference we run into here.

## What the extractor supports

- `extractAllocateId` on the form and on items. On an item, each entry gets its own id, visible in that item and below it.
- `templateExtract` on the form and on items, with `template` and `fullUrl`
- `templateExtractValue` and `templateExtractContext` on elements, list items and `_primitive` siblings, for every resource type
- `templateExtractContext` on a template's root (our own rule, see above)
- output: a transaction Bundle; all SDC extensions removed, empty elements left out

**Not supported:** other parts of `templateExtract` (`resourceId`, `ifNoneExist`, …), `templateExtractBundle`, and the other SDC methods (`observationExtract`, `definitionExtract`, StructureMap). A form with templates that also uses one of these gets an error, not a partial export.

**Nothing is skipped silently.** An `ExtractionError` names the question and the template if:

- the form uses something unsupported, refers to a missing template, or has an expression with a syntax error (`check_templates()`, checked for the whole form, whatever the case answers)
- an expression fails, e.g. because of an unknown variable
- an element that can hold one value would get several, or a simple value where an object belongs (or the other way round)
- two resources would get the same `fullUrl`

What cannot be detected is an expression that is valid but finds nothing, such as a mistyped linkId: an empty result is normal for unanswered questions.

## Tests

[`tests/test_extract.py`](../../tests/test_extract.py) has three parts:

- the rules above, on a small made-up form
- the templates of **every form** in `packages/form-definitions/questionnaires`; new forms are included automatically
- the complete export of the sample case, compared with [`ed-surgery-sample.bundle.json`](../../tests/fixtures/ed-surgery-sample.bundle.json). After an intended change of the form, the sample or the extractor, rewrite that file and review the diff:

  ```bash
  UPDATE_GOLDEN=1 uv run pytest tests/test_extract.py
  ```

**linkIds are part of the contract.** Templates are attached to items, and some expressions look up other answers by linkId, e.g. `%resource.repeat(item).where(linkId = 'case-id').answer.value`. Renaming or moving an item silently changes the result. Golden-file tests (fixed `QuestionnaireResponse` → expected Bundle) catch this.
