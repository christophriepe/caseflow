import copy
import json
from pathlib import Path

import pytest

from app import config
from app.questionnaires import Questionnaire

CASE_ID = "3f2a9c1e-0b7d-4e1a-9a52-6c1d2e8f4b10"
TEST_FORM = "https://caseflow.example/Questionnaire/test-form|1.0"


def option(form, link_id, code):
    """The answer coding with this code, taken from the Questionnaire itself: from answerOption or
    from the contained ValueSet of answerValueSet, as the backend reads them."""
    q = Questionnaire(form, Path("form.json"))
    options = q.answer_options(q.items[link_id])
    return next(o["valueCoding"] for o in options if o.get("valueCoding", {}).get("code") == code)


@pytest.fixture
def surgery_case(ed_surgery):
    """Shaped like the QuestionnaireResponse that preview.html builds (no id)."""
    return {
        "resourceType": "QuestionnaireResponse",
        "questionnaire": f"{ed_surgery['url']}|{ed_surgery['version']}",
        "status": "in-progress",
        "authored": "2026-11-23T14:30:00Z",
        "item": [
            {"linkId": "patient", "text": "Patient:in", "item": [
                {"linkId": "case-id", "answer": [{"valueString": "2026-104711"}]},
                {"linkId": "patient-sex", "answer": [{"valueCoding": option(ed_surgery, "patient-sex", "female")}]},
                {"linkId": "patient-family-name", "answer": [{"valueString": "Muster"}]},
                {"linkId": "patient-birth-date", "answer": [{"valueDate": "1950-04-01"}]},
            ]},
            {"linkId": "history", "item": [
                {"linkId": "chief-complaint-group", "item": [
                    {"linkId": "chief-complaint", "answer": [
                        {"valueCoding": option(ed_surgery, "chief-complaint", "21522001")},
                    ]},
                    {"linkId": "pain", "answer": [{"valueBoolean": True}]},
                    {"linkId": "pain-nrs", "answer": [{"valueInteger": 7}]},
                ]},
                {"linkId": "vegetative-history", "item": [
                    {"linkId": "bowel-movement", "answer": [
                        {"valueCoding": option(ed_surgery, "bowel-movement", "62315008")},
                        {"valueCoding": option(ed_surgery, "bowel-movement", "14760008")},
                    ]},
                ]},
            ]},
            {"linkId": "examination", "item": [
                {"linkId": "clinical-data", "item": [
                    {"linkId": "body-height", "answer": [{"valueDecimal": 168.5}]},
                ]},
                {"linkId": "lab", "item": [
                    {"linkId": "lab-performed", "answer": [{"valueBoolean": True}]},
                    {"linkId": "lab-findings", "answer": [
                        {"valueCoding": option(ed_surgery, "lab-findings", "441957004")},
                        {"valueString": "CRP 12 mg/l"},
                    ]},
                ]},
            ]},
        ],
    }


def diagnostics(response):
    assert response.json()["resourceType"] == "OperationOutcome"
    return " | ".join(i["diagnostics"] for i in response.json()["issue"])


def test_web_app_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert '<script type="module" src="src/main.js">' in r.text
    assert client.get("/src/main.js").status_code == 200
    assert client.get("/styles/app.css").status_code == 200
    assert client.get("/README.md").status_code == 404
    # Forms come from /api/questionnaires only; the files are not served directly.
    assert client.get("/packages/form-definitions/questionnaires/ed-surgery.json").status_code == 404


def test_removed_pages_not_served(client):
    assert client.get("/preview").status_code == 404              # was the form preview
    assert client.get("/docs/oauth2-redirect").status_code == 404  # Swagger UI OAuth2 helper, unused


def test_questionnaires(client):
    r = client.get("/api/questionnaires")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/fhir+json")
    assert {e["resource"]["id"] for e in r.json()["entry"]} == {"ed-surgery", "test-form"}
    assert client.get("/api/questionnaires/ed-surgery").json()["id"] == "ed-surgery"
    assert client.get("/api/questionnaires/ed-surgery?version=9.9").status_code == 404


def test_case_lifecycle(client, surgery_case):
    r = client.put(f"/api/cases/{CASE_ID}", json=surgery_case)
    assert r.status_code == 201, r.text
    assert r.json()["id"] == CASE_ID
    assert r.json()["meta"]["versionId"] == "1"
    assert r.headers["location"].endswith(f"/api/cases/{CASE_ID}")

    # resending (e.g. after a dropped connection) updates instead of duplicating
    r = client.put(f"/api/cases/{CASE_ID}", json={**surgery_case, "id": CASE_ID, "status": "completed"})
    assert r.status_code == 200, r.text
    assert r.json()["meta"]["versionId"] == "2"
    assert r.headers["etag"] == 'W/"2"'

    r = client.get(f"/api/cases/{CASE_ID}")
    assert r.json()["status"] == "completed"
    assert r.json()["item"] == surgery_case["item"]

    bundle = client.get("/api/cases").json()
    assert bundle["type"] == "searchset" and bundle["total"] == 1
    assert bundle["entry"][0]["fullUrl"].endswith(f"/api/cases/{CASE_ID}")
    assert client.get("/api/cases?status=in-progress").json()["total"] == 0
    assert client.get("/api/cases", params={"questionnaire": surgery_case["questionnaire"].split("|")[0]}).json()["total"] == 1

    assert client.get(f"/api/cases/{CASE_ID}/text").status_code == 501

    assert client.delete(f"/api/cases/{CASE_ID}").status_code == 204
    r = client.get(f"/api/cases/{CASE_ID}")
    assert r.status_code == 404
    assert "not found" in diagnostics(r)
    assert client.delete(f"/api/cases/{CASE_ID}").status_code == 404
    assert client.get(f"/api/cases/{CASE_ID}/text").status_code == 404


def test_fhir_content_type_accepted(client, surgery_case):
    import json
    r = client.put(f"/api/cases/{CASE_ID}", content=json.dumps(surgery_case),
                   headers={"Content-Type": "application/fhir+json"})
    assert r.status_code == 201, r.text


@pytest.mark.parametrize("case_id", ["../etc", "a" * 65, "with space"])
def test_invalid_case_id(client, surgery_case, case_id):
    assert client.put(f"/api/cases/{case_id}", json=surgery_case).status_code in (404, 422)


def test_id_mismatch(client, surgery_case):
    r = client.put(f"/api/cases/{CASE_ID}", json={**surgery_case, "id": "other"})
    assert r.status_code == 400


def mutate(case, fn):
    case = copy.deepcopy(case)
    fn(case)
    return case


def set_answer(path, answer):
    """Replace the answer of the item at a list of indexes into nested item lists."""
    def fn(case):
        node = case
        for i in path:
            node = node["item"][i]
        node["answer"] = answer
    return fn


@pytest.mark.parametrize("change, expected", [
    (lambda c: c.update(status="bogus"), "status must be one of"),
    (lambda c: c.update(questionnaire=c["questionnaire"].split("|")[0]), "url|version"),
    (lambda c: c.update(questionnaire="https://x.example/Questionnaire/nope|1"), "Unknown Questionnaire"),
    (lambda c: c.update(authored="yesterday"), "DateTime"),
    (lambda c: c.pop("authored"), "authored is required"),
    (lambda c: c.update(foo=1), "Extra inputs"),
    (set_answer([0, 3], [{"valueDate": "1950-13-45"}]), "Date"),
    (set_answer([0, 2], [{"valueInteger": 5}]), "expects valueString"),
    (set_answer([0, 2], [{"valueString": "a", "valueInteger": 5}]), "got multiple"),
    (set_answer([0, 2], [{"valueString": "a"}, {"valueString": "b"}]), "does not repeat"),
    (set_answer([0, 1], [{"valueCoding": {"system": "http://hl7.org/fhir/administrative-gender", "code": "bogus"}}]), "not one of the answer options"),
    (set_answer([2, 0, 0], [{"valueDecimal": 400}]), "greater than the maximum"),
    (set_answer([1, 0, 1], [{"valueBoolean": False}]), "disabled by enableWhen"),
    (lambda c: c["item"][0]["item"].append({"linkId": "bogus", "answer": [{"valueString": "x"}]}), "does not exist in this Questionnaire"),
    (lambda c: c["item"][0]["item"].append({"linkId": "pain", "answer": [{"valueBoolean": True}]}), "at this position"),
    (lambda c: c["item"].reverse(), "out of order"),
    (lambda c: c["item"][0].update(answer=[{"valueString": "x"}]), "cannot have answers"),
])
def test_invalid_surgery_case(client, surgery_case, change, expected):
    r = client.put(f"/api/cases/{CASE_ID}", json=mutate(surgery_case, change))
    assert r.status_code == 422, r.text
    assert expected in diagnostics(r)
    assert client.get(f"/api/cases/{CASE_ID}").status_code == 404


def test_form_case(**items):
    return {
        "resourceType": "QuestionnaireResponse",
        "questionnaire": TEST_FORM,
        "status": "in-progress",
        "authored": "2026-11-23T14:30:00Z",
        "item": [{"linkId": k, **v} for k, v in items.items()],
    }


test_form_case.__test__ = False  # helper, not a test

NAME = {"answer": [{"valueString": "Anna"}]}
CODE = lambda c: {"valueCoding": {"system": "urn:test", "code": c}}  # noqa: E731


@pytest.mark.parametrize("items, expected", [
    ({"name": NAME}, None),
    ({}, "Required item 'name'"),
    ({"name": {"answer": [{"valueString": "far too long name"}]}}, "longer than 10"),
    ({"name": NAME, "symptoms": {"answer": [CODE("cough"), CODE("fever")]}}, None),
    ({"name": NAME, "symptoms": {"answer": [CODE("cough"), CODE("none")]}}, "exclusive"),
    ({"name": NAME, "color": {"answer": [CODE("blue")]}}, None),
    ({"name": NAME, "color": {"answer": [CODE("green")]}}, "not one of the answer options"),
    ({"name": NAME, "weight": {"answer": [{"valueQuantity": {"value": 70, "system": "http://unitsofmeasure.org", "code": "kg"}}]}}, None),
    ({"name": NAME, "weight": {"answer": [{"valueQuantity": {"value": 70, "system": "http://unitsofmeasure.org", "code": "[lb_av]"}}]}}, "Unit of 'weight'"),
    ({"name": NAME, "smoker": {"answer": [{"valueBoolean": False}]}}, None),
    ({"name": NAME, "smoker": {"answer": [{"valueBoolean": True}]}}, "Required item 'pack-years'"),
])
def test_test_form(client, items, expected):
    r = client.put(f"/api/cases/{CASE_ID}", json=test_form_case(**items))
    if expected is None:
        assert r.status_code in (200, 201), r.text
    else:
        assert r.status_code == 422, r.text
        assert expected in diagnostics(r)


def test_repeating_group(client):
    case = test_form_case(name=NAME)
    med = lambda n: {"linkId": "meds", "item": [{"linkId": "med-name", "answer": [{"valueString": n}]}]}  # noqa: E731
    case["item"] += [med("ASS"), med("Ramipril")]
    assert client.put(f"/api/cases/{CASE_ID}", json=case).status_code == 201

    case["item"].append({"linkId": "meds", "item": [{"linkId": "med-name"}]})
    r = client.put(f"/api/cases/{CASE_ID}", json=case)
    assert r.status_code == 422
    assert "Required item 'med-name'" in diagnostics(r)


def test_enable_when_per_entry(client):
    """enableWhen inside a repeating group refers to the question in the same entry."""
    def med(name, **answers):
        items = [{"linkId": "med-name", "answer": [{"valueString": name}]}]
        items += [{"linkId": k, "answer": [v]} for k, v in answers.items()]
        return {"linkId": "meds", "item": items}
    paused = {"valueBoolean": True}
    since = {"valueDate": "2026-12-01"}
    dose = {"valueString": "1-0-1"}

    def put(*meds):
        case = test_form_case(name=NAME)
        case["item"] += list(meds)
        return client.put(f"/api/cases/{CASE_ID}", json=case)

    # paused entry with its date, an active entry with its dose: valid, though the other entry's
    # answer would disable or require them if the whole response counted
    r = put(med("ASS", **{"med-paused": paused, "med-paused-since": since}),
            med("Ramipril", **{"med-paused": {"valueBoolean": False}, "med-dose": dose}),
            med("Metformin", **{"med-dose": dose}))
    assert r.status_code == 201, diagnostics(r)
    # the date is required in the paused entry only
    r = put(med("ASS", **{"med-paused": paused, "med-paused-since": since}), med("Ramipril", **{"med-paused": paused}))
    assert r.status_code == 422 and "Required item 'med-paused-since'" in diagnostics(r)
    # a dose in a paused entry is disabled there, whatever the other entries say
    r = put(med("ASS", **{"med-paused": paused, "med-paused-since": since, "med-dose": dose}), med("Ramipril", **{"med-dose": dose}))
    assert r.status_code == 422 and "'med-dose' is answered but disabled" in diagnostics(r)


def test_exclusive_option_in_real_form(client, surgery_case, ed_surgery):
    def fn(case):
        case["item"][1]["item"][1]["item"][0]["answer"].append(
            {"valueCoding": option(ed_surgery, "bowel-movement", "55019002")})
    r = client.put(f"/api/cases/{CASE_ID}", json=mutate(surgery_case, fn))
    assert r.status_code == 422
    assert "exclusive" in diagnostics(r)


SAMPLE = Path(__file__).parent / "fixtures" / "ed-surgery-sample.json"


def test_ed_surgery_sample_is_valid(client):
    """The sample case for the extractor (tests/fixtures, written by the stack tests) stays valid
    for the current form. If this fails after a form change, run the stack tests: uv run pytest -m stack"""
    qr = json.loads(SAMPLE.read_text(encoding="utf-8"))
    r = client.put(f"/api/cases/{qr['id']}", json=qr)
    assert r.status_code == 201, diagnostics(r)


def exported(client, resource_type):
    r = client.get(f"/api/cases/{CASE_ID}/export")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/fhir+json")
    assert (r.json()["resourceType"], r.json()["type"]) == ("Bundle", "transaction")
    return [e["resource"] for e in r.json()["entry"] if e["resource"]["resourceType"] == resource_type]


def test_export(client, surgery_case):
    assert client.get(f"/api/cases/{CASE_ID}/export").status_code == 404
    client.put(f"/api/cases/{CASE_ID}", json=surgery_case)
    assert exported(client, "Patient")[0]["name"] == [{"family": "Muster"}]
    assert exported(client, "Encounter")[0]["period"] == {"start": surgery_case["authored"]}

    # created on request: the export always has the current answers, and nothing is stored
    client.put(f"/api/cases/{CASE_ID}", json=mutate(surgery_case, set_answer([0, 2], [{"valueString": "Neu"}])))
    assert exported(client, "Patient")[0]["name"] == [{"family": "Neu"}]
    assert [p.name for p in config.CASES_DIR.rglob("*")] == [f"{CASE_ID}.json"]


def test_export_form_without_templates(client):
    client.put(f"/api/cases/{CASE_ID}", json=test_form_case(name=NAME))
    r = client.get(f"/api/cases/{CASE_ID}/export")
    assert r.status_code == 422
    assert f"The form {TEST_FORM} does not support the FHIR export" in diagnostics(r)


def test_export_form_version_not_loaded(client, surgery_case):
    """A case saved with a form version that was removed from the server since."""
    client.put(f"/api/cases/{CASE_ID}", json=surgery_case)
    client.app.state.questionnaires.by_canonical.pop(surgery_case["questionnaire"])
    r = client.get(f"/api/cases/{CASE_ID}/export")
    assert r.status_code == 422
    assert f"The form {surgery_case['questionnaire']} of this case is not available" in diagnostics(r)


def test_export_fails(client, surgery_case):
    """A mistake in a template gives a clear error; saving the case is not affected."""
    form = client.app.state.questionnaires.resolve(surgery_case["questionnaire"])
    form.resource["contained"] = [c for c in form.resource["contained"] if c["id"] != "tpl-body-height"]
    assert client.put(f"/api/cases/{CASE_ID}", json=surgery_case).status_code == 201
    r = client.get(f"/api/cases/{CASE_ID}/export")
    assert r.status_code == 500
    assert "item 'body-height', template '#tpl-body-height'" in diagnostics(r)
