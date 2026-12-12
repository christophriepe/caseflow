# Plan: add fhirpathpy, implement the template-based extractor, serve the Bundle via /export

**Status:** implemented (12 Dec 2026), not yet checked with the HL7 validator (step 4 of "Verification"). How it works now is described in the [README](README.md); this file keeps the reasons and the open question.

## Context

ADR 0002 moved all extraction rules into the `ed-surgery` Questionnaire (SDC template-based extraction). The backend needs a **generic extractor** in `apps/backend/app/fhir_mapping` (empty except for its README). It turns a `QuestionnaireResponse` into individual FHIR R4 resources and combines them into one **transaction Bundle**. FHIRPath expressions in the templates are evaluated with `fhirpathpy`.

Agreed with the user:
- **Generic:** the extractor works for any form, including future ones. Everything specific to a form is in its Questionnaire. The Python code contains no linkIds, form names or template names.
- **Two steps:** first extract the individual resources, then combine them into a Bundle (separate functions).
- **On request only:** `GET /api/cases/{id}/export` extracts each time and returns the Bundle. Nothing is stored, and saving a case (`PUT`) does not extract. A fix in the extractor therefore applies to old cases at once. With a prototype, the sample case (54 resources) took about 0.2 s.
- **No IPS for now:** `/export` returns a Bundle with the extracted resources only. The IPS document comes later ([ADR 0001](../../../../docs/decisions/0001-ips-export.md)).
- **Clear errors** instead of an empty or partial Bundle: if the case's form version is not loaded, if the form has no templates, or if the extraction fails, `/export` answers with an `OperationOutcome`.
- **`__init__.py` restored** in `app/` (empty, as before) and `app/fhir_mapping/` (public API).

Open:
- **Same patient across exports:** the ids of the extracted resources are new on every export, so a receiving system cannot tell from them that two exports are about the same patient. Idea for later: fill in the form from the patient's existing IPS and carry over the patient's identifier. This would solve it for patients who have an IPS, not for the others. It does not block the extractor: ids are created in one place (`new_id`, section 3).

## Facts from exploration (drive the design)

`ed-surgery` is the only form with templates so far. It shows what is needed first, but is not the limit of what the extractor supports (see "Generic" in section 3).

- `ed-surgery` 0.4.0: 58 items carry `templateExtract` (4 of them twice: coded + text variant). The root has one (`#tpl-encounter`) plus 4 `extractAllocateId` (`PatientId`, `EncounterId`, `ChiefComplaintId`, `LocationId`). `fullUrl` is used only as `%XId`.
- Repeating groups (`allergy`, `past-condition`, `past-surgery`, `medication-entry`) appear as several response items with the same linkId. Each instance is extracted separately.
- Placeholder positions in the templates:
  - `templateExtractValue`: 232× on `_primitive` siblings, 50× on list items (e.g. `performer[0]`), 1× on an element, 1× on a `_given[0]` list.
  - `templateExtractContext`: 21× on a template root, 23× on elements, 16× on list items, including inside `extension` lists (`tpl-patient`: `_gender.extension[gender-amtlich-de]`).
- Expressions use `%resource`, `%PatientId`…, `item.where(linkId = …)`, `%resource.repeat(item)…`, `where(…)`, `iif`, `ofType`, `combine/join`, and `$this` only inside `where(…)` (allowed).
- fhirpathpy 3.0.2 (checked in source):
  - `evaluate(data, {"base": "QuestionnaireResponse.item", "expression": e}, vars, models["r4"])` types the focus. Without it, `answer.value` is empty.
  - `options={"returnRawData": True}` returns typed `ResourceNode`s. Needed when a context result (a response item) becomes the focus for inner `item.where(…)` expressions.
  - Default results turn floats into `Decimal` and dates into text. Decimals must be converted back for JSON.

## Implementation

### 1. Dependency and packages
- `cd apps/backend && uv add fhirpathpy` (adds `fhirpathpy>=3.0.2` to `pyproject.toml` and updates `uv.lock`). The Dockerfile's `uv sync --frozen` picks it up.
- Restore an empty `app/__init__.py`. Add `app/fhir_mapping/__init__.py` with a docstring that re-exports `extract_resources`, `build_bundle` and `ExtractionError`.

### 2. `app/fhir_mapping/fhirpath.py`: thin wrapper around fhirpathpy
- `MODEL = models["r4"]`, SDC extension URL constants.
- `context(focus, expr, env) -> list` with `returnRawData=True` (keeps types for nested foci).
- `value(focus, expr, env) -> list` with plain results, converting `Decimal` to int (exponent ≥ 0) or float.
- Focus typing: a plain response item dict is wrapped as `ResourceNode.create_node(item, "QuestionnaireResponse.item")`; the root response is passed as is (it has `resourceType`). `ResourceNode`s from contexts are passed through unchanged.
- Syntax is checked before evaluation, because fhirpathpy ignores syntax errors. Expressions run inside `select(…)`, which makes `$this` work at the top level.
- `env` = `{"resource": <the QuestionnaireResponse>, "PatientId": "urn:uuid:…", …}`.
- Compiled expressions cached (`functools.lru_cache` on the expression string).

### 3. `app/fhir_mapping/extract.py`: step 1, the individual resources
`extract_resources(response, questionnaire, new_id=uuid4) -> list[Extracted]`, where `Extracted` is a dataclass `(full_url, resource)`. Reuses `Questionnaire` from [app/questionnaires.py](../../app/questionnaires.py): `.resource` (`contained`, root extensions) and `.items` (linkId → Questionnaire item).

1. **Allocate ids:** for each `extractAllocateId` on the root, set `env[name] = f"urn:uuid:{new_id()}"`. On an item, the same happens once per response item, and the name is visible only for that item and the items below it. A repeating group can so link its own resources to each other.
2. **Find work:** the root (focus = response) plus a recursive walk of `response.item` (and `answer[].item`). For each response item, look up `questionnaire.items[linkId]` and take its `templateExtract` extensions in order.
3. **Instantiate one template** (`#id` → `contained`):
   - deep-copy it and drop `id`;
   - **root context:** if the template's own `extension` has a `templateExtractContext`, evaluate it; one resource per result (focus = that result), none if empty;
   - fill the copy with `_fill(node, focus, env)`;
   - `full_url`: evaluate the `fullUrl` sub-extension if present, else `urn:uuid:{new_id()}`.
4. **`_fill`**, recursive over dicts and lists:
   - Dict with a `templateExtractValue`: replaced by the result(s). Empty → removed.
   - Key `_x` whose extension holds a value placeholder: write the result to `x` (a list if `_x` was a list), remove the SDC extension, and drop `_x` if nothing else is left in it (keeps `gender-amtlich-de`).
   - List items: one with a context expands to 0..n copies, each filled with focus = result; one with a value expands to all results.
   - Element (non-list key) with a context: removed if empty, filled once with the first result if not. Several results are an `ExtractionError`, since all but one would be lost.
   - Finally remove all SDC `templateExtract*` extensions and **prune** empty dicts and lists.
5. **Errors:** `ExtractionError(message, link_id, template)` for an unknown template reference, a FHIRPath error, two resources with the same `fullUrl`, or an SDC extraction feature that is not supported.

**Generic:** nothing may be skipped silently, so that a new form either works or says what is missing.
- Supported: `extractAllocateId` and `templateExtract` on the root and on items, with `template` and `fullUrl`; `templateExtractValue` and `templateExtractContext` at every position in a template, for every resource type.
- Not supported, with an error that names the extension: other parts of `templateExtract` (e.g. `resourceId`, `ifNoneExist`), `templateExtractBundle`, and the other SDC methods (`observationExtract`, `definitionExtract`, StructureMap). Added when a form needs them.

`build_bundle(extracted) -> dict` is step 2:
`{"resourceType": "Bundle", "type": "transaction", "timestamp": now_instant(), "entry": [{"fullUrl", "resource", "request": {"method": "POST", "url": resourceType}}]}`, in Questionnaire order (root first). Reuses `now_instant` from [app/fhir.py](../../app/fhir.py).

### 4. API: [app/routes/cases.py](../../app/routes/cases.py)
`GET /api/cases/{id}/export` loads the case, looks up its form with `QuestionnaireRegistry.resolve`, then runs `extract_resources` and `build_bundle`. The storage stays as it is. `PUT` additionally requires `authored`, which the templates use as the time of the findings.

| Status | When |
| --- | --- |
| `200` | The Bundle (`application/fhir+json`) |
| `404` | No case with this id |
| `422` | The form version of the case is not loaded, e.g. "The form …/ed-surgery\|0.2.0 of this case is not available on the server" |
| `422` | The form has no templates, e.g. "The form …/ward-round-visceral\|0.1 does not support the FHIR export" |
| `500` | The extraction failed; the message names the linkId and the template. Also logged |

All errors are `OperationOutcome`s. The two `422` cases have the code `not-supported`, the `500` has `exception`.

### 5. Tests
- **`tests/test_extract.py`, the extractor alone:**
  - **Fixture** `tests/fixtures/ed-surgery-sample.json` (exists; written by the stack tests, `uv run pytest -m stack`, from a case filled in the real web app and stored by the backend, so it follows form changes; `test_ed_surgery_sample_is_valid` checks it against the current form): one complete synthetic case built from the appendicitis `SAMPLE` in [packages/form-definitions/preview.html](../../../../packages/form-definitions/preview.html) (~line 284), with two entries in each repeating group and a free-text "other" answer. Asserted to pass `validate_response` ([app/validation.py](../../app/validation.py)).
  - **Golden file** `tests/fixtures/ed-surgery-sample.bundle.json`: deterministic through a counter-based `new_id` and a fixed timestamp. Generated once, reviewed by hand, committed, and compared in full. `UPDATE_GOLDEN=1` rewrites it on purpose.
  - **Unit tests** on a small synthetic Questionnaire, one per rule:
    - value on a `_primitive`;
    - context with 0, 1 and n results;
    - root context (none / one / per-answer);
    - `%resource.repeat(item)` lookup;
    - repeating group gives one resource per instance;
    - `_gender` keeping a non-SDC extension;
    - no SDC extension left in the output;
    - all references resolve to a `fullUrl`;
    - `extractAllocateId` on an item of a repeating group: one id per entry;
    - unknown template, FHIRPath error, duplicate `fullUrl` and unsupported extension raise `ExtractionError`.
  - **Every form in `packages/form-definitions/questionnaires`**, found automatically, so new forms are covered: each `templateExtract` points to an existing template, only supported extensions are used, and all expressions can be parsed.
  - **Structural check:** each resource of the golden Bundle passes `fhir.resources.R4B` validation (ADR 0003).
- **`tests/test_api.py`, the API flow:**
  - PUT then `/export` gives 200 and a transaction Bundle; after another PUT it contains the new answers.
  - Form version no longer loaded: 422. Form without templates: 422.
  - Extractor patched to fail: `/export` gives 500 with an `OperationOutcome`; PUT is not affected.
  - `/export` for an unknown case gives 404.

### 6. Docs
- [app/fhir_mapping/README.md](../../app/fhir_mapping/README.md):
  - status: implemented, used by `/export`; what is supported and what is not;
  - module overview (`fhirpath.py`, `extract.py`, the two steps);
  - how to regenerate the golden file.
- [apps/backend/README.md](../../README.md):
  - `GET /api/cases/{id}/export` section: returns the extracted transaction Bundle for now (200, 404, 422, 500); the IPS document comes later;
  - file tree: `fhir_mapping/`.
- Root [README.md](../../../../README.md) API table: drop "not implemented yet" for `/export` and note "extracted FHIR Bundle (IPS document later)".

## Critical files
- new:
  - `apps/backend/app/__init__.py`
  - `app/fhir_mapping/__init__.py`, `app/fhir_mapping/fhirpath.py`, `app/fhir_mapping/extract.py`
  - `tests/test_extract.py`, `tests/fixtures/ed-surgery-sample.bundle.json`
- changed:
  - `pyproject.toml`, `uv.lock`
  - `app/routes/cases.py`
  - `tests/test_api.py`
  - the three READMEs
- reused:
  - `Questionnaire` / `QuestionnaireRegistry.resolve` (app/questionnaires.py)
  - `validate_response` (app/validation.py)
  - `FhirError`, `Issue`, `FhirResponse`, `now_instant` (app/fhir.py)
  - test fixtures in `tests/conftest.py`

## Verification
1. `cd apps/backend && UV_CACHE_DIR=$TMPDIR/uvcache uv run pytest -q`: all old tests plus the new ones pass.
2. Golden bundle checks:
   - resource count and types are plausible (Patient, Encounter, Location, ~30 Observations, Conditions, AllergyIntolerance, …);
   - every `subject`/`encounter`/`patient` reference equals a `fullUrl` in the Bundle;
   - no `sdc-questionnaire-templateExtract` is left.
3. Run the server once in a single sandboxed command: start it in the background, PUT the sample case, GET `/export`, and check for 200 and a Bundle.
4. Optional, if Java is available (it's not installed, so ask first): run the HL7 validator on the golden Bundle (`-version 4.0.1 -ig hl7.fhir.uv.ips#2.0.1`) per ADR 0003.
5. Commit only after the user asks.
