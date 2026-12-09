# 0003: Structural validation with R4B, conformance with the HL7 FHIR validator

**Status:** Decided (2026-12-09)
**Area:** 2 (Backend & FHIR / IPS modelling)

## Context

CaseFlow targets **FHIR R4** (4.0.1). SDC 4.0.0 ([0002](0002-template-based-extraction.md)) and IPS 2.0.1 ([0001](0001-ips-export.md)) are both built on R4.

The backend checks incoming `QuestionnaireResponse`s and loads the `Questionnaire`s with the Python library [`fhir.resources`](https://pypi.org/project/fhir.resources/) (Pydantic models per resource; see [`app/validation.py`](../../apps/backend/app/validation.py) and [`app/questionnaires.py`](../../apps/backend/app/questionnaires.py)). Since version 7.0, `fhir.resources` has **no R4 module**. It ships R5 (default), **R4B** (4.3.0) and STU3. The maintainers state that R4B changes little over R4 and therefore dropped R4.

R4B is a small update of R4 that is mostly about resources CaseFlow does not use (medicinal product definitions, evidence, subscriptions). The resources and data types CaseFlow uses (`Questionnaire`, `QuestionnaireResponse`, `Patient`, `Encounter`, `Observation`, `Condition`, `AllergyIntolerance`, `MedicationStatement`, `Procedure`, `Flag`, `Bundle`, …) are essentially the same. See the official list of differences: [hl7.org/fhir/R4B/diff.html](https://hl7.org/fhir/R4B/diff.html).

`fhir.resources` checks **structure only**: known elements, data types, cardinalities. It does not check profiles (`meta.profile`, e.g. `Patient-uv-ips`), ValueSet bindings or invariants. So even an R4 module would not show whether the extracted resources and the IPS document conform to IPS.

## Options

1. **`fhir.resources` 8.x with the R4B module** (current state).
2. **Downgrade to `fhir.resources` 6.x**, the last version with an R4 module. It is built on Pydantic 1, which current FastAPI no longer uses, and receives no updates.
3. **Another Python library with R4 models** (e.g. `fhir.resources` forks, or our own models). This adds a dependency with smaller maintenance, or work we do not need.
4. **The official HL7 FHIR validator** for everything. It is a Java tool and too slow to run on every API request. It cannot replace the fast in-process check.

## Decision

1. **The backend keeps `fhir.resources` with `fhir.resources.R4B`** for the fast structural check of incoming data. This check is a plausibility check. It is not a claim of R4 conformance.
2. **Conformance to R4 and IPS is checked with the official HL7 FHIR validator**, against FHIR **4.0.1** and the IPS package **`hl7.fhir.uv.ips#2.0.1`**. It runs on the extraction output (the golden files of [0002](0002-template-based-extraction.md) and IPS documents), not on every request.

## The official HL7 FHIR validator

HL7 publishes the **FHIR Validator**, the engine that also checks the FHIR specification and its implementation guides. It checks structure, profiles (`meta.profile`), ValueSet bindings (with a terminology server) and invariants.

- Documentation: [confluence.hl7.org: Using the FHIR Validator](https://confluence.hl7.org/display/FHIR/Using+the+FHIR+Validator)
- Download: `validator_cli.jar` from the releases of [github.com/hapifhir/org.hl7.fhir.core](https://github.com/hapifhir/org.hl7.fhir.core/releases). Needs Java.
- Example:

  ```bash
  java -jar validator_cli.jar bundle.json -version 4.0.1 -ig hl7.fhir.uv.ips#2.0.1
  ```

  `-version 4.0.1` validates against R4 (not R4B). `-ig` loads the IPS profiles. The first run downloads the packages, so it needs internet.

Other ways to run the same engine:

- **[validator.fhir.org](https://validator.fhir.org)**: web interface. A public website, so **synthetic data only**.
- **[Matchbox](https://github.com/ahdis/matchbox)** (by ahdis): the validator as a server with a FHIR `$validate` endpoint, available as a Docker image. An option if the backend should validate exports over HTTP later.

## Consequences

- Passing the backend's check means "structurally plausible", not "valid R4" or "valid IPS". Only the HL7 validator answers that.
- The golden-file tests of the extraction get a second step: run the expected Bundles through the HL7 validator (locally or in CI). This needs Java there.
- If we hit a real R4/R4B difference in an element we use, the R4B model may accept something R4 rejects, or the other way round. Record such cases in [`apps/backend/app/fhir_mapping/README.md`](../../apps/backend/app/fhir_mapping/README.md). If they pile up, revisit this decision.
- No downgrade: the backend stays on current FastAPI and Pydantic 2.
