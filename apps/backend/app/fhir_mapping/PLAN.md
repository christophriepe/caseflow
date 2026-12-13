# Plan: add fhirpathpy, implement the template-based extractor, serve the bundle via /export

## Context

ADR 0002 moved all extraction rules into the `ed-surgery` Questionnaire (SDC template-based extraction). The backend needs a **generic extractor** in `apps/backend/app/fhir_mapping` (empty except for its README). It turns a `QuestionnaireResponse` into individual FHIR R4 resources and combines them into one **transaction Bundle**. FHIRPath expressions in the templates are evaluated with `fhirpathpy`.

Agreed with the user:
- **Two steps:** first extract the individual resources, then combine them into a Bundle (separate functions).
- **Extraction on save:** when a case is stored (`PUT /api/cases/{id}`), the backend generates the resources and the Bundle and stores the Bundle. `GET /api/cases/{id}/export` serves that stored Bundle. (The IPS document comes later on top of it.)
- **Failure doesn't block saving:** if extraction fails for a valid case, the case is still stored and the error is logged. `/export` then **tries to generate it again** (unless a generation is already in progress); if that fails too, it answers with an `OperationOutcome`. This also makes testing easy: call `/export` without re-sending a PUT.
- **`__init__.py` restored** in `app/` (empty, as before) and `app/fhir_mapping/` (public API).
- **Test data:** one fixed sample response until the frontend can generate samples.

## Facts from exploration (drive the design)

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
- `CaseStore` ([app/storage.py](../../app/storage.py)): one JSON file per case, `meta.versionId` +1 per save, atomic temp-file write, one global lock. Single uvicorn worker.

## Implementation

### 1. Dependency and packages
- `cd apps/backend && uv add fhirpathpy` (adds `fhirpathpy>=3.0.2` to `pyproject.toml` and updates `uv.lock`). The Dockerfile's `uv sync --frozen` picks it up.
- Restore an empty `app/__init__.py`. Add `app/fhir_mapping/__init__.py` with a docstring that re-exports `extract_resources`, `build_bundle` and `ExtractionError`.

### 2. `app/fhir_mapping/fhirpath.py`: thin wrapper around fhirpathpy
- `MODEL = models["r4"]`, SDC extension URL constants.
- `context(focus, expr, env) -> list` with `returnRawData=True` (keeps types for nested foci).
- `value(focus, expr, env) -> list` with plain results, converting `Decimal` to int (exponent ≥ 0) or float.
- Focus typing: a plain response item dict is wrapped as `ResourceNode.create_node(item, "QuestionnaireResponse.item")`; the root response is passed as is (it has `resourceType`). `ResourceNode`s from contexts are passed through unchanged.
- `env` = `{"resource": <the QuestionnaireResponse>, "PatientId": "urn:uuid:…", …}`.
- Compiled expressions cached (`functools.lru_cache` on the expression string).

### 3. `app/fhir_mapping/extract.py`: step 1, the individual resources
`extract_resources(response, questionnaire, new_id=uuid4) -> list[Extracted]`, where `Extracted` is a dataclass `(full_url, resource)`. Reuses `Questionnaire` from [app/questionnaires.py](../../app/questionnaires.py): `.resource` (`contained`, root extensions) and `.items` (linkId → Questionnaire item).

1. **Allocate ids:** for each root `extractAllocateId`, `env[name] = f"urn:uuid:{new_id()}"`.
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
   - Element (non-list key) with a context: removed if empty, filled once with the first result if not. If there are several results, log a warning.
   - Finally remove all SDC `templateExtract*` extensions and **prune** empty dicts and lists.
5. **Errors:** an unknown template reference or a FHIRPath error raises `ExtractionError(message, link_id, template)`.

`build_bundle(extracted) -> dict` is step 2:
`{"resourceType": "Bundle", "type": "transaction", "timestamp": now_instant(), "entry": [{"fullUrl", "resource", "request": {"method": "POST", "url": resourceType}}]}`, in Questionnaire order (root first). Reuses `now_instant` from [app/fhir.py](../../app/fhir.py).

A form without templates (e.g. `ward-round-visceral`) gives a Bundle with no entries.

### 4. Storing the Bundle: [app/storage.py](../../app/storage.py)
- Bundles are written to `<cases dir>/bundles/<case-id>.<versionId>.json`, with the same atomic write as cases. The case's `versionId` is in the file name, so a Bundle from an older version of the case is never served.
- New `CaseStore` methods:
  - `get_bundle(case_id, version_id) -> dict | None`;
  - `put_bundle(case_id, version_id, bundle)`, which also removes the case's older bundle files;
  - `delete()` also removes the case's bundle files.
- `list()` stays non-recursive, so `bundles/` doesn't show up as cases.

### 5. Generation and API: new `app/exports.py` plus [app/routes/cases.py](../../app/routes/cases.py)
- `ensure_bundle(app_state, case) -> dict` uses a **per-case lock** (a dict of `threading.Lock`, guarded by one lock):
  - Inside the lock, return the stored bundle for `case.meta.versionId` if it exists.
  - Otherwise resolve the Questionnaire, run `extract_resources` and `build_bundle`, store and return the result.
  - A second caller (PUT and `/export` at the same time) waits and then finds the stored bundle, so there is never a double generation.
- **`PUT /api/cases/{id}`:** after `cases.put(...)`, call `ensure_bundle`. On `ExtractionError` or any other exception, `log.exception(...)` and still return 200/201 with the stored case (the response is unchanged).
- **`GET /api/cases/{id}/export`:** 404 if there's no case; otherwise call `ensure_bundle`. On success it returns 200 with the Bundle (`application/fhir+json`). On failure it returns 500 with an `OperationOutcome` (code `exception`: "The FHIR bundle could not be generated: …", including the linkId and template from `ExtractionError`).

### 6. Tests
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
    - unknown template raises `ExtractionError`.
  - **Structural check:** each resource of the golden Bundle passes `fhir.resources.R4B` validation (ADR 0003).
- **`tests/test_api.py`, the API flow:**
  - PUT then `/export` gives 200 and a transaction Bundle, and a bundle file exists after the PUT.
  - A new PUT produces a new bundle for the new `versionId`, and the old file is gone.
  - Extractor patched to fail: PUT still 201, the case is stored, `/export` gives 500 with an `OperationOutcome`. Patch removed: `/export` gives 200 (regenerated on demand).
  - DELETE removes the bundle files.
  - `/export` for an unknown case gives 404.

### 7. Docs
- [app/fhir_mapping/README.md](../../app/fhir_mapping/README.md):
  - status: implemented, used on save and by `/export`;
  - module overview (`fhirpath.py`, `extract.py`, the two steps);
  - how to regenerate the golden file.
- [apps/backend/README.md](../../README.md):
  - `GET /api/cases/{id}/export` section: returns the extracted transaction Bundle for now (200, 404, 500 with `OperationOutcome`); the IPS document comes later;
  - storage section: `data/bundles/`;
  - file tree: `exports.py`, `fhir_mapping/`.
- Root [README.md](../../../../README.md) API table: drop "not implemented yet" for `/export` and note "extracted FHIR Bundle (IPS document later)".

## Critical files
- new:
  - `apps/backend/app/__init__.py`
  - `app/fhir_mapping/__init__.py`, `app/fhir_mapping/fhirpath.py`, `app/fhir_mapping/extract.py`
  - `app/exports.py`
  - `tests/test_extract.py`, `tests/fixtures/ed-surgery-sample.json`, `tests/fixtures/ed-surgery-sample.bundle.json`
- changed:
  - `pyproject.toml`, `uv.lock`
  - `app/storage.py`, `app/routes/cases.py`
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
3. Run the server once in a single sandboxed command: start it in the background, PUT the sample case, GET `/export`, check for 200 and a Bundle, and check that `data/bundles/<id>.<v>.json` exists.
4. Optional, if Java is available (it's not installed, so ask first): run the HL7 validator on the golden Bundle (`-version 4.0.1 -ig hl7.fhir.uv.ips#2.0.1`) per ADR 0003.
5. Commit only after the user asks.
