"""SDC template-based extraction: QuestionnaireResponse -> resources -> transaction Bundle.

https://hl7.org/fhir/uv/sdc/STU4/extraction.html#template-based-extraction, plus one rule of our
own (ADR 0002): a ``templateExtractContext`` on the root of a template decides whether, and how
often, the resource is created.

Nothing is skipped silently: what the extractor does not understand is an ExtractionError.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from ..fhir import now_instant
from ..questionnaires import Questionnaire
from . import fhirpath
from .fhirpath import FhirPathError

SDC = "http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-"
ALLOCATE_ID = SDC + "extractAllocateId"
TEMPLATE = SDC + "templateExtract"
CONTEXT = SDC + "templateExtractContext"
VALUE = SDC + "templateExtractValue"


class ExtractionError(Exception):
    """The form's templates cannot be applied. Names the question and the template if known."""

    def __init__(self, message: str, link_id: str | None = None, template: str | None = None):
        self.message = message
        self.link_id = link_id
        self.template = template
        where = ", ".join(
            f"{label} {name!r}" for label, name in (("item", link_id), ("template", template)) if name
        )
        super().__init__(f"{where}: {message}" if where else message)


@dataclass
class Extracted:
    """One extracted resource and the ``fullUrl`` other resources refer to it by."""

    full_url: str
    resource: dict[str, Any]


# ----- Reading the extensions -----


def _extensions(element: dict[str, Any], url: str) -> list[dict[str, Any]]:
    return [e for e in element.get("extension", []) if e.get("url") == url]


def _expression(element: dict[str, Any], url: str) -> str | None:
    """The FHIRPath expression of a placeholder on this element, None if it has none."""
    found = _extensions(element, url)
    if not found:
        return None
    name = url.removeprefix(SDC)
    if len(found) > 1:
        raise ExtractionError(f"{name} is given more than once on one element")
    if not isinstance(found[0].get("valueString"), str):
        raise ExtractionError(f"{name} has no valueString")
    return found[0]["valueString"]


def _without_placeholders(element: dict[str, Any]) -> dict[str, Any]:
    rest = {k: v for k, v in element.items() if k != "extension"}
    if kept := [e for e in element.get("extension", []) if e.get("url") not in (CONTEXT, VALUE)]:
        rest["extension"] = kept
    return rest


def _template_links(element: dict[str, Any]) -> Iterator[tuple[str, str | None]]:
    """(template reference, fullUrl expression) of each ``templateExtract`` on a form element."""
    for link in _extensions(element, TEMPLATE):
        parts = {p.get("url"): p for p in link.get("extension", [])}
        if unknown := set(parts) - {"template", "fullUrl"}:
            raise ExtractionError(f"templateExtract.{min(map(str, unknown))} is not supported")
        reference = parts.get("template", {}).get("valueReference", {}).get("reference")
        if not reference:
            raise ExtractionError("templateExtract has no template")
        yield reference, parts.get("fullUrl", {}).get("valueString")


def _templates(questionnaire: Questionnaire) -> dict[str, dict[str, Any]]:
    return {f"#{r['id']}": r for r in questionnaire.resource.get("contained", []) if r.get("id")}


def _form_elements(questionnaire: Questionnaire) -> Iterator[tuple[str | None, dict[str, Any]]]:
    """The Questionnaire itself (linkId None) and all its items."""
    yield None, questionnaire.resource
    yield from questionnaire.items.items()


# ----- Checking a form -----


def has_templates(questionnaire: Questionnaire) -> bool:
    """Whether the form can be extracted at all."""
    return any(_extensions(element, TEMPLATE) for _, element in _form_elements(questionnaire))


def _is_extraction(url: str) -> bool:
    """Extensions of any SDC extraction method (observationExtract, targetStructureMap, …)."""
    name = url.removeprefix(SDC)
    return url.startswith(SDC) and ("extract" in name.lower() or name == "targetStructureMap")


def _check_extensions(element: dict[str, Any], supported: set[str]) -> None:
    for extension in element.get("extension", []):
        url = extension.get("url", "")
        if _is_extraction(url) and url not in supported:
            raise ExtractionError(f"{url.removeprefix(SDC)} is not supported here")


def _check_template(node: Any) -> None:
    if isinstance(node, list):
        for child in node:
            _check_template(child)
    elif isinstance(node, dict):
        _check_extensions(node, {CONTEXT, VALUE})
        for url in (CONTEXT, VALUE):
            if (expression := _expression(node, url)) is not None:
                fhirpath.check_syntax(expression)
        for child in node.values():
            _check_template(child)


def check_templates(questionnaire: Questionnaire) -> None:
    """Raise ExtractionError if the form uses something the extractor cannot do.

    Finds what does not depend on the answers: missing templates, unsupported extensions and
    expressions with syntax errors, also in parts a given case does not reach.
    """
    templates = _templates(questionnaire)
    for link_id, element in _form_elements(questionnaire):
        reference = None
        try:
            _check_extensions(element, {ALLOCATE_ID, TEMPLATE})
            for reference, full_url in _template_links(element):
                if reference not in templates:
                    raise ExtractionError("the form contains no such template")
                if full_url is not None:
                    fhirpath.check_syntax(full_url)
                _check_template(templates[reference])
        except (ExtractionError, FhirPathError) as exc:
            raise ExtractionError(str(exc), link_id, reference) from exc


# ----- Filling a template -----


def _expand(element: dict[str, Any], focus: Any, env: dict[str, Any]) -> Iterator[tuple[dict, Any, list | None]]:
    """Apply the placeholders on one element: (rest of the element, focus, values) per repetition.

    ``values`` is None if the element has no ``templateExtractValue``.
    """
    context, value = _expression(element, CONTEXT), _expression(element, VALUE)
    rest = _without_placeholders(element)
    for inner in [focus] if context is None else fhirpath.context(focus, context, env):
        yield rest, inner, None if value is None else fhirpath.value(inner, value, env)


def _complex(element: dict[str, Any], focus: Any, env: dict[str, Any]) -> list[dict[str, Any]]:
    """The 0..n elements a complex template element (Coding, Reference, …) becomes."""
    out = []
    for rest, inner, values in _expand(element, focus, env):
        if values is None:
            out.append(_object(rest, inner, env))
            continue
        if rest:
            raise ExtractionError(f"templateExtractValue replaces the element, but it also has {', '.join(rest)}")
        if not all(isinstance(v, dict) for v in values):
            raise ExtractionError(f"{_expression(element, VALUE)!r} gives a simple value where an object is expected")
        out += values
    return [e for e in out if e]


def _primitive(literal: Any, meta: dict[str, Any] | None, focus: Any, env: dict[str, Any]) -> list[tuple[Any, dict]]:
    """The 0..n (value, rest of its ``_`` sibling) a primitive template element becomes."""
    out = []
    for rest, inner, values in _expand(meta or {}, focus, env):
        rest = _object(rest, inner, env)
        if values is None:
            values = [literal]
        elif any(isinstance(v, dict | list) for v in values):
            raise ExtractionError(f"{_expression(meta, VALUE)!r} gives an object where a simple value is expected")
        out += [(v, rest) for v in values]
    return [(v, rest) for v, rest in out if v is not None or rest]


def _single(key: str, results: list[Any]) -> Any:
    if len(results) > 1:
        raise ExtractionError(f"{key} can only hold one value, but the expression gives {len(results)}")
    return results[0] if results else None


def _object(node: dict[str, Any], focus: Any, env: dict[str, Any]) -> dict[str, Any]:
    """Fill all properties of an object; properties without a result are left out."""
    out: dict[str, Any] = {}
    for key in dict.fromkeys(k.removeprefix("_") for k in node):
        template, meta = node.get(key), node.get(f"_{key}")
        if isinstance(template, dict):
            if filled := _single(key, _complex(template, focus, env)):
                out[key] = filled
        elif isinstance(template, list) and any(isinstance(e, dict) for e in template):
            if filled := [r for e in template for r in _complex(e, focus, env)]:
                out[key] = filled
        elif isinstance(template, list) or isinstance(meta, list):
            values, metas = template or [], meta or []
            pairs = [
                pair
                for i in range(max(len(values), len(metas)))
                for pair in _primitive(
                    values[i] if i < len(values) else None, metas[i] if i < len(metas) else None, focus, env
                )
            ]
            # "x" and "_x" stay aligned: null where one of them has nothing
            if any(v is not None for v, _ in pairs):
                out[key] = [v for v, _ in pairs]
            if any(rest for _, rest in pairs):
                out[f"_{key}"] = [rest or None for _, rest in pairs]
        elif (pair := _single(key, _primitive(template, meta, focus, env))) is not None:
            value, rest = pair
            if value is not None:
                out[key] = value
            if rest:
                out[f"_{key}"] = rest
    return out


# ----- Step 1: the resources -----


def _answered(item: dict[str, Any]) -> bool:
    return bool(item.get("answer")) or any(map(_answered, item.get("item", [])))


def extract_resources(
    response: dict[str, Any], questionnaire: Questionnaire, new_id: Callable[[], Any] = uuid4
) -> list[Extracted]:
    """The resources the form's templates describe, in form order (those of the root first).

    ``response`` must be valid for the questionnaire (``validate_response``).
    """
    check_templates(questionnaire)
    templates = _templates(questionnaire)
    extracted: list[Extracted] = []

    def allocate(element: dict[str, Any], env: dict[str, Any]) -> dict[str, Any]:
        names = [e.get("valueString") for e in _extensions(element, ALLOCATE_ID)]
        return {**env, **{name: f"urn:uuid:{new_id()}" for name in names}}

    def apply(element: dict[str, Any], link_id: str | None, focus: Any, env: dict[str, Any]) -> None:
        for reference, full_url in _template_links(element):
            try:
                template = {k: v for k, v in templates[reference].items() if k != "id"}
                for resource in _complex(template, focus, env):
                    url = f"urn:uuid:{new_id()}"
                    if full_url is not None:
                        url = _single("fullUrl", fhirpath.value(focus, full_url, env))
                        if not isinstance(url, str):
                            raise ExtractionError(f"fullUrl {full_url!r} gives no text")
                    if any(e.full_url == url for e in extracted):
                        raise ExtractionError("more than one resource would get the same fullUrl")
                    extracted.append(Extracted(url, resource))
            except (ExtractionError, FhirPathError) as exc:
                raise ExtractionError(str(exc), link_id, reference) from exc

    def walk(items: list[dict[str, Any]], env: dict[str, Any]) -> None:
        for item in filter(_answered, items):
            element = questionnaire.items[item["linkId"]]
            inner = allocate(element, env)
            apply(element, item["linkId"], fhirpath.item_focus(item), inner)
            walk(item.get("item", []), inner)
            for answer in item.get("answer", []):
                walk(answer.get("item", []), inner)

    env = allocate(questionnaire.resource, {"resource": response})
    apply(questionnaire.resource, None, response, env)
    walk(response.get("item", []), env)
    return extracted


# ----- Step 2: the Bundle -----


def build_bundle(extracted: list[Extracted]) -> dict[str, Any]:
    """A transaction Bundle that creates all extracted resources."""
    return {
        "resourceType": "Bundle",
        "type": "transaction",
        "timestamp": now_instant(),
        "entry": [
            {
                "fullUrl": e.full_url,
                "resource": e.resource,
                "request": {"method": "POST", "url": e.resource["resourceType"]},
            }
            for e in extracted
        ],
    }
