"""The extractor alone (app/fhir_mapping): its rules on a small made-up form, every real form's
templates, and the complete result for the ed-surgery sample case (golden file)."""

import copy
import itertools
import json
import os
from pathlib import Path

import pytest
from fhir.resources.R4B import get_fhir_model_class

from app import config
from app.fhir_mapping import (
    ExtractionError,
    build_bundle,
    check_templates,
    extract_resources,
    has_templates,
)
from app.questionnaires import Questionnaire, QuestionnaireRegistry

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = FIXTURES / "ed-surgery-sample.json"
GOLDEN = FIXTURES / "ed-surgery-sample.bundle.json"

SDC = "http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-"
OTHER = "https://example.org/other-extension"


def ext(name, expression):
    return {"url": SDC + name, "valueString": expression}


def value(expression):
    return {"extension": [ext("templateExtractValue", expression)]}


def context(expression):
    return {"extension": [ext("templateExtractContext", expression)]}


def link(template, full_url=None):
    parts = [{"url": "template", "valueReference": {"reference": template}}]
    if full_url:
        parts.append({"url": "fullUrl", "valueString": full_url})
    return {"url": SDC + "templateExtract", "extension": parts}


def form(template, *, on="q", root=(), item=()):
    """A form with a question ``q`` (any answers), a repeating group ``g`` with the question ``name``
    and one Basic template ``#t``, linked from the item ``on`` (None: from the form itself)."""
    links = {None: list(root), "q": [], "g": [], on: [*(root if on is None else item), link("#t")]}
    return Questionnaire({
        "resourceType": "Questionnaire",
        "url": "https://example.org/form",
        "contained": [{"resourceType": "Basic", "id": "t", **template}],
        "extension": links[None],
        "item": [
            {"linkId": "q", "type": "string", "repeats": True, "extension": links["q"]},
            {"linkId": "g", "type": "group", "repeats": True, "extension": links["g"],
             "item": [{"linkId": "name", "type": "string"}]},
        ],
    }, Path("form.json"))


def response(*answers, names=()):
    """Answers of ``q`` as (key, value), and one entry of ``g`` per name."""
    items = [{"linkId": "q", "answer": [{k: v} for k, v in answers]}] if answers else []
    items += [{"linkId": "g", "item": [{"linkId": "name", "answer": [{"valueString": n}]}]} for n in names]
    return {"resourceType": "QuestionnaireResponse", "authored": "2026-12-10T08:45:00+01:00", "item": items}


def counter():
    numbers = itertools.count(1)
    return lambda: f"00000000-0000-4000-8000-{next(numbers):012d}"


def extract(template, resp, **kwargs):
    """The extracted resources without their resourceType."""
    found = extract_resources(resp, form(template, **kwargs), counter())
    return [{k: v for k, v in e.resource.items() if k != "resourceType"} for e in found]


TEXT = ("valueString", "a")
CODING = {"system": "urn:test", "code": "x"}


# ----- templateExtractValue -----


@pytest.mark.parametrize("answer, expected", [
    (("valueString", "a"), "a"),
    (("valueInteger", 0), 0),
    (("valueBoolean", False), False),
    (("valueDecimal", 70.5), 70.5),
    (("valueDateTime", "2026-12-10T08:45:00+01:00"), "2026-12-10T08:45:00+01:00"),
])
def test_value_on_primitive(answer, expected):
    [resource] = extract({"_created": value("answer.value")}, response(answer))
    assert resource == {"created": expected}
    assert type(resource["created"]) is type(expected)


def test_value_on_element_and_list():
    template = {"one": value("answer.value.first()"), "many": [{"code": "fixed"}, value("answer.value")]}
    other = {"system": "urn:test", "code": "y"}
    [resource] = extract(template, response(("valueCoding", CODING), ("valueCoding", other)))
    assert resource == {"one": CODING, "many": [{"code": "fixed"}, CODING, other]}


def test_decimals_inside_an_object_are_json():
    quantity = {"value": 70.5, "unit": "kg"}
    [resource] = extract({"v": value("answer.value")}, response(("valueQuantity", quantity)))
    assert json.loads(json.dumps(resource)) == {"v": quantity}


def test_empty_value_removes_the_element():
    template = {"_gone": value("item.answer.value"), "alsoGone": {"_text": value("item.answer.value")},
                "list": [{"_text": value("item.answer.value")}], "kept": "x"}
    assert extract(template, response(TEXT)) == [{"kept": "x"}]


def test_primitive_list_and_other_extensions_stay_aligned():
    other = {"url": OTHER, "valueString": "note"}
    template = {
        "given": ["fixed"], "_given": [None, value("answer.value")],
        "_gender": {"extension": [ext("templateExtractValue", "answer.value.first()"), other]},
        "codes": ["a", "b"], "_codes": [None, {"extension": [other]}],
    }
    [resource] = extract(template, response(TEXT, ("valueString", "b")))
    assert resource == {
        "given": ["fixed", "a", "b"],
        "gender": "a", "_gender": {"extension": [other]},
        "codes": ["a", "b"], "_codes": [None, {"extension": [other]}],
    }


# ----- templateExtractContext -----


@pytest.mark.parametrize("answers", [[], ["a"], ["a", "b"]])
def test_context_repeats_a_list_element(answers):
    q_answers = "%resource.item.where(linkId = 'q').answer.value"
    template = {"kept": "x", "note": [{**context(q_answers), "fixed": 1, "_text": value("$this")}]}
    [resource] = extract(template, response(*(("valueString", a) for a in answers)), on=None)
    assert resource.get("note", []) == [{"fixed": 1, "text": a} for a in answers]


def test_context_on_a_single_element():
    template = {"quantity": {**context("answer.value"), "_value": value("first()"), "unit": "/min"},
                "absent": {**context("item.answer.value"), "unit": "/min"}}
    assert extract(template, response(("valueInteger", 92))) == [{"quantity": {"value": 92, "unit": "/min"}}]


def test_context_on_a_primitive_keeps_its_fixed_value():
    template = {"a": "fixed", "_a": context("answer.value"), "b": "fixed", "_b": context("item"), "c": "x"}
    assert extract(template, response(TEXT)) == [{"a": "fixed", "c": "x"}]


def test_context_inside_an_extension_list():
    template = {"_gender": {"extension": [
        ext("templateExtractValue", "answer.value"),
        {"url": OTHER, **context("answer.value.where($this = 'other')"), "valueString": "D"},
    ]}}
    assert extract(template, response(TEXT)) == [{"gender": "a"}]
    assert extract(template, response(("valueString", "other"))) == [
        {"gender": "other", "_gender": {"extension": [{"url": OTHER, "valueString": "D"}]}}]


def test_context_on_the_template_root():
    """Our addition to SDC (ADR 0002): whether, and how often, the resource is created."""
    template = {**context("answer.value.where($this != 'no')"), "_code": value("first()")}
    assert extract(template, response(("valueString", "no"))) == []
    assert extract(template, response(TEXT, ("valueString", "no"), ("valueString", "b"))) == [{"code": "a"}, {"code": "b"}]


def test_focus_from_a_context_can_be_searched_further():
    """A response item found by a context keeps its type, so ``answer.value`` still works in it."""
    template = {"entry": [{**context("%resource.item.where(linkId = 'g')"), "_name": value("item.answer.value")}]}
    assert extract(template, response(TEXT, names=["n1", "n2"])) == [{"entry": [{"name": "n1"}, {"name": "n2"}]}]


# ----- Items, ids, variables -----


def test_one_resource_per_entry_of_a_repeating_group():
    template = {"_name": value("item.where(linkId = 'name').answer.value"),
                "_first": value("%resource.repeat(item).where(linkId = 'q').answer.value")}
    assert extract(template, response(TEXT, names=["n1", "n2"]), on="g") == [
        {"name": "n1", "first": "a"}, {"name": "n2", "first": "a"}]


def test_unanswered_items_are_not_extracted():
    resp = response()
    resp["item"] = [{"linkId": "q"}, {"linkId": "g", "item": [{"linkId": "name"}]}]
    assert extract({"code": "x"}, resp) == []
    assert extract({"code": "x"}, resp, on="g") == []


def test_form_itself_is_extracted_once():
    assert extract({"_created": value("%resource.authored")}, response(TEXT, names=["n1", "n2"]), on=None) == [
        {"created": "2026-12-10T08:45:00+01:00"}]


def test_allocated_ids():
    """An id of the form is the same everywhere; one of a repeating group is new for each entry."""
    q = form({"_shared": value("%A"), "_own": value("%B")}, on="g",
             root=[ext("extractAllocateId", "A")], item=[ext("extractAllocateId", "B")])
    q.items["g"]["extension"][-1] = link("#t", "%B")
    one, two = extract_resources(response(names=["n1", "n2"]), q, counter())
    assert one.full_url == one.resource["own"] != two.full_url == two.resource["own"]
    assert one.resource["shared"] == two.resource["shared"] not in (one.full_url, two.full_url)


def test_input_is_not_changed():
    q, resp = form({"_code": value("answer.value")}), response(TEXT)
    before = copy.deepcopy((q.resource, resp))
    extract_resources(resp, q)
    assert (q.resource, resp) == before


# ----- Errors: nothing is skipped silently -----


@pytest.mark.parametrize("template, expected", [
    ({"_code": value("answer.value)")}, "syntax error"),
    ({"_code": value("%Unknown")}, "undefined environment variable"),
    ({"_code": value("nofunction()")}, "nofunction"),
    ({"_code": value("%resource.item.linkId | 'b'")}, "code can only hold one value"),
    ({"_code": value("%resource.item.first()")}, "gives an object where a simple value is expected"),
    ({"code": value("answer.value")}, "gives a simple value where an object is expected"),
    ({"code": {**value("%resource.item.first()"), "text": "lost"}}, "but it also has text"),
    ({"code": {"extension": [ext("templateExtractValue", "'a'")] * 2}}, "more than once"),
    ({"code": {"extension": [{"url": SDC + "templateExtractValue"}]}}, "no valueString"),
    ({"code": {"extension": [ext("definitionExtractValue", "'a'")]}}, "definitionExtractValue is not supported"),
])
def test_template_errors(template, expected):
    with pytest.raises(ExtractionError, match="item 'q', template '#t'") as error:
        extract(template, response(TEXT))
    assert expected in str(error.value)
    assert (error.value.link_id, error.value.template) == ("q", "#t")


def change_link(q, new):
    q.items["q"]["extension"] = [new]


@pytest.mark.parametrize("change, expected", [
    (lambda q: change_link(q, link("#nope")), "no such template"),
    (lambda q: change_link(q, link("#t", "'same'")), "same fullUrl"),
    (lambda q: change_link(q, link("#t", "answer.nothing")), "gives no text"),
    (lambda q: q.items["q"]["extension"][0]["extension"].append({"url": "resourceId", "valueString": "'1'"}),
     "templateExtract.resourceId is not supported"),
    # found although the question is not answered
    (lambda q: q.items["name"].update(extension=[{"url": SDC + "observationExtract", "valueBoolean": True}]),
     "observationExtract is not supported"),
])
def test_form_errors(change, expected):
    q = form(context("answer.value"))
    change(q)
    with pytest.raises(ExtractionError) as error:
        extract_resources(response(TEXT, ("valueString", "b")), q)
    assert expected in str(error.value)


# ----- The real forms -----


def real_forms():
    return QuestionnaireRegistry(config.QUESTIONNAIRE_DIR)


@pytest.mark.parametrize("questionnaire", real_forms().all(), ids=lambda q: q.canonical.rsplit("/", 1)[-1])
def test_every_form(questionnaire):
    """New forms are covered automatically. Forms without templates cannot be exported (yet)."""
    if not has_templates(questionnaire):
        pytest.skip("no extraction templates")
    check_templates(questionnaire)


def references(node):
    if isinstance(node, dict):
        if isinstance(node.get("reference"), str):
            yield node["reference"]
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            yield from references(child)


def test_ed_surgery_sample():
    """The complete result for the sample case. After an intended change of the form, the sample or
    the extractor: UPDATE_GOLDEN=1 uv run pytest tests/test_extract.py, then review the diff."""
    case = json.loads(SAMPLE.read_text(encoding="utf-8"))
    bundle = build_bundle(extract_resources(case, real_forms().resolve(case["questionnaire"]), counter()))
    bundle["timestamp"] = case["authored"]

    if os.environ.get("UPDATE_GOLDEN"):
        GOLDEN.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert bundle == json.loads(GOLDEN.read_text(encoding="utf-8"))

    get_fhir_model_class("Bundle").model_validate(bundle)
    for entry in bundle["entry"]:
        get_fhir_model_class(entry["resource"]["resourceType"]).model_validate(entry["resource"])
    assert "sdc-questionnaire" not in json.dumps(bundle)
    assert set(references(bundle)) <= {entry["fullUrl"] for entry in bundle["entry"]}
