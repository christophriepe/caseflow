import json
import shutil

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.passwords import hash_password

ED_SURGERY = config.QUESTIONNAIRE_DIR / "ed-surgery.json"

TEST_USER = "tester"
TEST_PASSWORD = "s3cret:with-colon"
TEST_PASSWORD_HASH = hash_password(TEST_PASSWORD)

# Synthetic form covering features ed-surgery does not use (yet):
# required items, exclusive options, repeating groups, contained ValueSets.
TEST_FORM = {
    "resourceType": "Questionnaire",
    "id": "test-form",
    "url": "https://caseflow.example/Questionnaire/test-form",
    "version": "1.0",
    "status": "draft",
    "contained": [{
        "resourceType": "ValueSet",
        "id": "colors",
        "status": "draft",
        "compose": {"include": [{"system": "urn:test", "concept": [{"code": "red"}, {"code": "blue"}]}]},
    }],
    "item": [
        {"linkId": "name", "type": "string", "required": True, "maxLength": 10},
        {"linkId": "symptoms", "type": "choice", "repeats": True, "answerOption": [
            {"valueCoding": {"system": "urn:test", "code": "cough"}},
            {"valueCoding": {"system": "urn:test", "code": "fever"}},
            {"valueCoding": {"system": "urn:test", "code": "none"}, "extension": [{
                "url": "http://hl7.org/fhir/StructureDefinition/questionnaire-optionExclusive",
                "valueBoolean": True,
            }]},
        ]},
        {"linkId": "color", "type": "choice", "answerValueSet": "#colors"},
        {"linkId": "weight", "type": "quantity", "extension": [{
            "url": "http://hl7.org/fhir/StructureDefinition/questionnaire-unit",
            "valueCoding": {"system": "http://unitsofmeasure.org", "code": "kg"},
        }]},
        # conditions inside an entry refer to the same entry: "paused since" is required in a
        # paused entry only, the dose is asked in an entry that is not paused ("!=")
        {"linkId": "meds", "type": "group", "repeats": True, "item": [
            {"linkId": "med-name", "type": "string", "required": True},
            {"linkId": "med-paused", "type": "boolean"},
            {"linkId": "med-paused-since", "type": "date", "required": True,
             "enableWhen": [{"question": "med-paused", "operator": "=", "answerBoolean": True}]},
            {"linkId": "med-dose", "type": "string",
             "enableWhen": [{"question": "med-paused", "operator": "!=", "answerBoolean": True}]},
        ]},
        {"linkId": "smoker", "type": "boolean"},
        {"linkId": "pack-years", "type": "integer", "required": True,
         "enableWhen": [{"question": "smoker", "operator": "=", "answerBoolean": True}]},
    ],
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    forms = tmp_path / "questionnaires"
    forms.mkdir()
    shutil.copy(ED_SURGERY, forms / "ed-surgery.json")
    # Earlier versions, so cases filled in with them (e.g. tests/fixtures/ed-surgery-sample.json) still validate.
    shutil.copytree(ED_SURGERY.parent / "archive", forms / "archive")
    (forms / "test-form.json").write_text(json.dumps(TEST_FORM))
    monkeypatch.setattr(config, "QUESTIONNAIRE_DIR", forms)
    monkeypatch.setattr(config, "CASES_DIR", tmp_path / "data" / "cases")
    monkeypatch.setattr(config, "AUTH_USER", TEST_USER)
    monkeypatch.setattr(config, "AUTH_PASSWORD_HASH", TEST_PASSWORD_HASH)
    with TestClient(app) as c:
        c.auth = (TEST_USER, TEST_PASSWORD)
        yield c


@pytest.fixture
def ed_surgery():
    return json.loads(ED_SURGERY.read_text(encoding="utf-8"))
