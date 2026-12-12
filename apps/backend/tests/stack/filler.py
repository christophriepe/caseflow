"""Fills a rendered Questionnaire in the web app like a user would, for any form.

Works from the Questionnaire definition, not from fixed linkIds, so changed or new forms need no
change here. Every visible question gets an answer that fits its type and limits: yes for
booleans (so dependent questions appear and are filled too), the first option that is not
exclusive (not "none" or "normal") for choices, plus a free-text "other" for repeating open-choice
items, the middle of the allowed range for numbers. A few patient fields get realistic values,
found via item.definition. Every repeating group gets a second entry, filled the same way (text
answers carry the entry number). See README.md.

Fields are told apart by their answer key (`data-key`): the linkId, or "linkId~i" in entry i of a
repeating group.
"""

import json

from playwright.sync_api import Locator, Page

EXT_MIN = "http://hl7.org/fhir/StructureDefinition/minValue"
EXT_MAX = "http://hl7.org/fhir/StructureDefinition/maxValue"
EXT_EXCLUSIVE = "http://hl7.org/fhir/StructureDefinition/questionnaire-optionExclusive"

# By the FHIR element an item maps to (item.definition), so it works for every form.
BY_DEFINITION = {
    "Patient.name.family": "Musterfrau",
    "Patient.name.given": "Erika",
    "Patient.birthDate": "1994-03-12",
    "Patient.gender": "female",
}
DATE = "2026-12-10"
DATE_TIME = "2026-12-10T08:30"
TIME = "08:30"
OTHER = "Freitext"


def items_by_link_id(questionnaire: dict) -> dict[str, dict]:
    out = {}

    def walk(items):
        for it in items or []:
            out[it["linkId"]] = it
            walk(it.get("item"))
    walk(questionnaire["item"])
    return out


def _ext(item: dict, url: str):
    for e in item.get("extension", []):
        if e["url"] == url:
            return next(v for k, v in e.items() if k.startswith("value"))
    return None


def _demo(item: dict, overrides: dict | None = None):
    d = item.get("definition", "")
    values = {**BY_DEFINITION, **(overrides or {})}
    return next((v for k, v in values.items() if d.endswith("#" + k)), None)


def _number(item: dict) -> float:
    lo, hi = _ext(item, EXT_MIN), _ext(item, EXT_MAX)
    if item["type"] == "integer":
        if isinstance(lo, str) or isinstance(hi, str):  # date limits do not apply to numbers
            lo = hi = None
        if lo is not None and hi is not None:
            return (lo + hi) // 2
        return lo + 1 if lo is not None else (hi - 1 if hi is not None else 3)
    if lo is not None and hi is not None:
        return round((lo + hi) / 2, 1)
    return round(lo + 1.5, 1) if lo is not None else 2.5


def entry_number(key: str) -> int | None:
    """1-based number of the entry a field is in ("allergy-substance~1" -> 2), None outside entries."""
    parts = key.split("~")
    return int(parts[-1]) + 1 if len(parts) > 1 else None


def _text(field: Locator, item: dict, overrides: dict | None) -> str:
    demo = _demo(item, overrides)
    if demo:
        return demo
    label = field.locator(":scope > .field-label").inner_text().replace("*", "").strip()
    n = entry_number(field.get_attribute("data-key") or "")
    value = f"Beispiel {label}" + (f" {n}" if n else "")
    return value[: item["maxLength"]] if item.get("maxLength") else value


def _set_range(rng: Locator, value) -> None:
    rng.evaluate("(el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); }", str(value))


def fill_field(field: Locator, item: dict, overrides: dict | None = None) -> None:
    t = item["type"]
    if t == "boolean":
        field.locator(":scope > .seg button[data-v=true]").click()
    elif t in ("choice", "open-choice"):
        select = field.locator(":scope > select")
        ordinal = field.locator(":scope > .slider input[type=range]")
        if select.count():
            select.select_option(index=1)
        elif ordinal.count():
            _set_range(ordinal, 0)
        else:
            chips = field.locator(":scope > .chips > .chip")
            demo = _demo(item, overrides)
            options = item.get("answerOption", [])
            codes = [o.get("valueCoding", {}).get("code") for o in options]
            if demo in codes:
                pick = codes.index(demo)
            else:  # the first option that is not exclusive ("none", "normal"), so more gets filled
                pick = next((i for i, o in enumerate(options) if not _ext(o, EXT_EXCLUSIVE)), 0)
            chips.nth(pick).click()
            if t == "open-choice" and item.get("repeats"):
                field.locator(":scope > .chips > .chip-other").fill(OTHER)
    elif t in ("integer", "decimal"):
        slider = field.locator(":scope > .slider input[type=range]")
        if slider.count():
            lo, hi = _ext(item, EXT_MIN) or 0, _ext(item, EXT_MAX) or 10
            _set_range(slider, (lo + hi) // 2)
        else:
            field.locator(":scope > div > .num > input").fill(str(_number(item)))
    elif t == "date":
        field.locator(":scope > input").fill(_demo(item, overrides) or DATE)
    elif t == "dateTime":
        field.locator(":scope > input").fill(DATE_TIME)
    elif t == "time":
        field.locator(":scope > input").fill(TIME)
    elif t == "text":
        field.locator(":scope > textarea").fill(_text(field, item, overrides))
    else:  # string and anything the renderer shows as a text box
        field.locator(":scope > input").fill(_text(field, item, overrides))


def add_entries(page: Page, scope: str, entries: int) -> bool:
    """Clicks "+ add" in every visible repeating group under `scope` that has fewer than `entries`
    entries. True if it added one."""
    added = False
    for group in page.locator(f"{scope} .group.repeating").all():
        if group.is_visible() and group.locator(":scope > .entries > .entry").count() < entries:
            group.locator(":scope > .entry-add").click()
            added = True
    return added


def fill_visible(page: Page, scope: str, items: dict[str, dict], filled: set[str], overrides: dict | None = None,
                 entries: int = 2) -> None:
    """Answers every visible, not yet answered question under `scope`, until no new ones appear
    (answers can enable further questions). Then gives each visible repeating group `entries`
    entries and answers those too. `filled` holds answer keys."""
    while True:
        new = False
        for field in page.locator(f"{scope} .field[data-key]").all():
            key, link_id = field.get_attribute("data-key"), field.get_attribute("data-link-id")
            if key in filled or not field.is_visible():
                continue
            try:
                fill_field(field, items[link_id], overrides)
            except Exception as e:
                item = items[link_id]
                raise AssertionError(f"Could not answer {key!r} ({item['type']}): {e}\n"
                                     f"HTML: {field.inner_html()[:600]}") from None
            filled.add(key)
            new = True
        if not new and not add_entries(page, scope, entries):
            return


def enabled_answered(page: Page, scope: str, filled: set[str]) -> set[str]:
    """The linkIds of the filled questions that are still enabled (not hidden by enableWhen), on
    any step. Answers to disabled questions are not sent."""
    enabled = page.locator(f"{scope} .field[data-key]").evaluate_all(
        "els => els.filter((el) => !el.closest('.conditional[hidden]')).map((el) => [el.dataset.key, el.dataset.linkId])")
    return {link_id for key, link_id in enabled if key in filled}


def group_counts(qr: dict) -> dict[str, int]:
    """How often each group appears in a QuestionnaireResponse (a repeating group once per entry)."""
    out: dict[str, int] = {}

    def walk(items):
        for it in items or []:
            if "item" in it:
                out[it["linkId"]] = out.get(it["linkId"], 0) + 1
            walk(it.get("item"))
            for a in it.get("answer", []):
                walk(a.get("item"))
    walk(qr.get("item"))
    return out


def answers_of(qr: dict, link_id: str) -> list:
    """The values of every answer to `link_id`, in order (one per entry of a repeating group)."""
    out = []

    def walk(items):
        for it in items or []:
            if it["linkId"] == link_id:
                out.extend(next(v for k, v in a.items() if k.startswith("value")) for a in it.get("answer", []))
            walk(it.get("item"))
            for a in it.get("answer", []):
                walk(a.get("item"))
    walk(qr.get("item"))
    return out


def answered_link_ids(qr: dict) -> set[str]:
    out = set()

    def walk(items):
        for it in items or []:
            if it.get("answer"):
                out.add(it["linkId"])
            walk(it.get("item"))
            for a in it.get("answer", []):
                walk(a.get("item"))
    walk(qr.get("item"))
    return out


def dump(qr: dict) -> str:
    return json.dumps(qr, ensure_ascii=False, indent=2) + "\n"
