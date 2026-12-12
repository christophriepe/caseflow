"""Keeps the ValueSets embedded in the Questionnaires in step with packages/terminology/valuesets.

Every file in valuesets/ is the source of one ValueSet. A Questionnaire item uses it with
``answerValueSet: "#<id>"`` and the Questionnaire carries a copy of it in ``contained``
(same id, url, version and content): the form preview and the backend can only read
ValueSets contained in the Questionnaire, there is no terminology server.

Every file in conceptmaps/ maps the codes of one ValueSet (``sourceCanonical``) to another
code system. Extraction templates cannot look codes up in a ConceptMap, so a template of an item
that uses that ValueSet adds the target codes as fixed codings, one per source code
(templateExtractContext ``...where(code = '<source code>')...``). The script checks that these
codings are exactly the ConceptMap's targets; it does not rewrite templates.

    python3 packages/terminology/sync_valuesets.py          # write the copies (and tidy the source files)
    python3 packages/terminology/sync_valuesets.py --check  # only report; exit 1 if a copy is missing or differs

Archived Questionnaire versions (any folder named "archive") are never touched.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VALUESETS = Path(__file__).resolve().parent / "valuesets"
QUESTIONNAIRES = ROOT / "packages" / "form-definitions" / "questionnaires"
CANONICAL_BASE = "https://caseflow.example/ValueSet/"
CONCEPTMAPS = Path(__file__).resolve().parent / "conceptmaps"
CONCEPTMAP_BASE = "https://caseflow.example/ConceptMap/"
SDC = "http://hl7.org/fhir/uv/sdc/StructureDefinition/"
WHERE_CODE = re.compile(r"where\(code = '([^']+)'\)")
UNMAPPED = {"unmatched", "disjoint"}
WIDTH = 180  # longest line the formatter keeps on one line


# ---------- formatting: one line where it fits, as in the Questionnaires ----------


def inline(v) -> str:
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{json.dumps(k)}: {inline(x)}" for k, x in v.items()) + " }" if v else "{}"
    if isinstance(v, list):
        return "[" + ", ".join(inline(x) for x in v) + "]"
    return json.dumps(v, ensure_ascii=False)


def fmt(v, indent: int, used: int = 0) -> str:
    """Formats v for a position `indent` spaces deep, `used` characters already taken on its line."""
    one = inline(v)
    if indent + used + len(one) <= WIDTH or not isinstance(v, (dict, list)) or not v:
        return one
    pad = " " * (indent + 2)
    if isinstance(v, dict):
        body = ",\n".join(f"{pad}{json.dumps(k)}: {fmt(x, indent + 2, len(json.dumps(k)) + 2)}" for k, x in v.items())
        return "{\n" + body + "\n" + " " * indent + "}"
    body = ",\n".join(pad + fmt(x, indent + 2) for x in v)
    return "[\n" + body + "\n" + " " * indent + "]"


# ---------- locating values in JSON text (to replace one value without touching the rest) ----------


class Node:
    def __init__(self, start: int):
        self.start, self.end = start, start
        self.members: dict[str, Node] = {}
        self.items: list[Node] = []


def parse_spans(text: str, i: int = 0) -> Node:
    """Returns the span tree of the JSON value at text[i:] (whitespace skipped)."""

    def ws(j: int) -> int:
        while text[j] in " \t\r\n":
            j += 1
        return j

    def string_end(j: int) -> int:  # j at the opening quote
        j += 1
        while text[j] != '"':
            j += 2 if text[j] == "\\" else 1
        return j + 1

    def value(j: int) -> Node:
        j = ws(j)
        node = Node(j)
        c = text[j]
        if c == "{":
            j = ws(j + 1)
            while text[j] != "}":
                k_end = string_end(j)
                key = json.loads(text[j:k_end])
                child = value(ws(k_end) + 1)  # skip the colon
                node.members[key] = child
                j = ws(child.end)
                if text[j] == ",":
                    j = ws(j + 1)
            node.end = j + 1
        elif c == "[":
            j = ws(j + 1)
            while text[j] != "]":
                child = value(j)
                node.items.append(child)
                j = ws(child.end)
                if text[j] == ",":
                    j = ws(j + 1)
            node.end = j + 1
        elif c == '"':
            node.end = string_end(j)
        else:
            while j < len(text) and text[j] not in ",]} \t\r\n":
                j += 1
            node.end = j
        return node

    return value(i)


# ---------- sync ----------


def load_resources(folder: Path, resource_type: str, base: str) -> dict[str, dict]:
    out = {}
    for path in sorted(folder.glob("*.json")):
        res = json.loads(path.read_text(encoding="utf-8"))
        problems = []
        if res.get("resourceType") != resource_type:
            problems.append(f"not a {resource_type}")
        if res.get("id") != path.stem:
            problems.append(f"id {res.get('id')!r} differs from the file name")
        if res.get("url") != base + path.stem:
            problems.append(f"url should be {base + path.stem}")
        if not res.get("version"):
            problems.append("no version")
        if problems:
            sys.exit(f"{path.relative_to(ROOT)}: " + "; ".join(problems))
        out[path.stem] = res
    return out


def load_sources() -> dict[str, dict]:
    return load_resources(VALUESETS, "ValueSet", CANONICAL_BASE)


def check_conceptmap(cm: dict, sources: dict[str, dict]) -> list[str]:
    """The ConceptMap maps exactly the codes of its source ValueSet, with that ValueSet's displays."""
    vs = next((v for v in sources.values() if v["url"] == cm.get("sourceCanonical")), None)
    if vs is None:
        return [f"sourceCanonical {cm.get('sourceCanonical')} is not a ValueSet in valuesets/"]
    problems = []
    for group in cm.get("group", []):
        concepts = {c["code"]: c.get("display") for inc in vs["compose"]["include"] if inc["system"] == group["source"] for c in inc.get("concept", [])}
        elements = {e["code"]: e.get("display") for e in group.get("element", [])}
        for code in concepts.keys() - elements.keys():
            problems.append(f"{group['source']} {code} of {vs['id']} has no element")
        for code in elements.keys() - concepts.keys():
            problems.append(f"element {code} is not in {vs['id']}")
        for code in concepts.keys() & elements.keys():
            if concepts[code] != elements[code]:
                problems.append(f"element {code}: display {elements[code]!r} differs from {vs['id']} ({concepts[code]!r})")
        for e in group.get("element", []):
            for t in e.get("target", []):
                if t.get("equivalence") in ("narrower", "inexact") and not t.get("comment"):
                    problems.append(f"element {e['code']}: {t['equivalence']} needs a comment (cmd-1)")
    return problems


def fixed_codings(resource, system: str):
    """(source code, coding) for each coding of `system` whose templateExtractContext selects one answer code."""
    if isinstance(resource, list):
        for x in resource:
            yield from fixed_codings(x, system)
    elif isinstance(resource, dict):
        if resource.get("system") == system:
            for e in resource.get("extension", []):
                m = e.get("url") == SDC + "sdc-questionnaire-templateExtractContext" and WHERE_CODE.search(e.get("valueString", ""))
                if m:
                    yield m.group(1), resource
        for k, v in resource.items():
            if k != "extension":
                yield from fixed_codings(v, system)


def check_templates(q: dict, conceptmaps: dict[str, dict]) -> list[str]:
    """Fixed target codings in the templates of items that use a mapped ValueSet = the ConceptMap's targets."""
    contained = {r.get("id"): r for r in q.get("contained", [])}
    items = []

    def walk(lst):
        for it in lst or []:
            items.append(it)
            walk(it.get("item"))

    walk(q.get("item"))
    problems = []
    for cm in conceptmaps.values():
        vs_ids = {r["id"] for r in contained.values() if r.get("resourceType") == "ValueSet" and r.get("url") == cm.get("sourceCanonical")}
        templates = []
        for it in items:
            if it.get("answerValueSet", "")[1:] not in vs_ids:
                continue
            for e in it.get("extension", []):
                if e.get("url") == SDC + "sdc-questionnaire-templateExtract":
                    ref = next((x["valueReference"]["reference"] for x in e.get("extension", []) if x.get("url") == "template"), "")
                    if ref.startswith("#") and ref[1:] in contained:
                        templates.append(contained[ref[1:]])
        for tpl in templates:
            for group in cm.get("group", []):
                found = {}
                for src, coding in fixed_codings(tpl, group["target"]):
                    found[src] = (coding.get("code"), coding.get("display"), coding.get("version"))
                if not found:
                    continue
                expected = {e["code"]: (t["code"], t.get("display"), group.get("targetVersion"))
                            for e in group.get("element", []) for t in e.get("target", []) if t.get("equivalence") not in UNMAPPED}
                for src in sorted(expected.keys() - found.keys()):
                    problems.append(f"{tpl['id']}: no {group['target']} coding for {src} (ConceptMap {cm['id']}: {expected[src][0]})")
                for src in sorted(found.keys() - expected.keys()):
                    problems.append(f"{tpl['id']}: coding {found[src][0]} for {src} is not in ConceptMap {cm['id']}")
                for src in sorted(found.keys() & expected.keys()):
                    if found[src] != expected[src]:
                        problems.append(f"{tpl['id']}: {src} → {found[src]} differs from ConceptMap {cm['id']} {expected[src]}")
    return problems


def referenced_ids(items: list[dict]) -> list[str]:
    out = []
    for it in items or []:
        ref = it.get("answerValueSet", "")
        if ref.startswith("#") and ref[1:] not in out:
            out.append(ref[1:])
        out += [r for r in referenced_ids(it.get("item")) if r not in out]
    return out


def sync_questionnaire(path: Path, sources: dict[str, dict], check: bool) -> list[str]:
    text = path.read_text(encoding="utf-8")
    q = json.loads(text)
    root = parse_spans(text)
    contained = q.get("contained", [])
    contained_node = root.members.get("contained")
    problems, edits = [], []  # edits: (start, end, new_text)
    for vs_id in referenced_ids(q.get("item")):
        source = sources.get(vs_id)
        index = next((n for n, r in enumerate(contained) if r.get("resourceType") == "ValueSet" and r.get("id") == vs_id), None)
        if source is None:
            if index is None or str(contained[index].get("url", "")).startswith(CANONICAL_BASE):
                problems.append(f"#{vs_id}: no source file valuesets/{vs_id}.json")
            continue  # a contained ValueSet without a source file stays as it is
        if index is not None and contained[index] == source:
            continue
        problems.append(f"#{vs_id}: {'copy differs from' if index is not None else 'no copy of'} valuesets/{vs_id}.json")
        if index is not None:
            node = contained_node.items[index]
            edits.append((node.start, node.end, fmt(source, 4)))
        else:  # new copy after the last contained ValueSet, or first in contained
            last_vs = max((n for n, r in enumerate(contained) if r.get("resourceType") == "ValueSet"), default=None)
            if contained_node is None:
                sys.exit(f"{path.relative_to(ROOT)}: no contained array")
            if last_vs is not None:
                at = contained_node.items[last_vs].end
                edits.append((at, at, ",\n    " + fmt(source, 4)))
            elif contained_node.items:
                at = contained_node.items[0].start
                edits.append((at, at, fmt(source, 4) + ",\n    "))
            else:
                edits.append((contained_node.start, contained_node.end, "[\n    " + fmt(source, 4) + "\n  ]"))
    if not check and edits:
        for start, end, new in sorted(edits, reverse=True):
            text = text[:start] + new + text[end:]
        json.loads(text)  # never write broken JSON
        path.write_text(text, encoding="utf-8")
    return problems


def main() -> int:
    check = "--check" in sys.argv[1:]
    sources = load_sources()
    conceptmaps = load_resources(CONCEPTMAPS, "ConceptMap", CONCEPTMAP_BASE) if CONCEPTMAPS.is_dir() else {}
    failed, mapping_failed = False, False
    if not check:
        for vs_id, vs in sources.items():
            (VALUESETS / f"{vs_id}.json").write_text(fmt(vs, 0) + "\n", encoding="utf-8")
        for cm_id, cm in conceptmaps.items():
            (CONCEPTMAPS / f"{cm_id}.json").write_text(fmt(cm, 0) + "\n", encoding="utf-8")
    for cm_id, cm in conceptmaps.items():
        for problem in check_conceptmap(cm, sources):
            mapping_failed = True
            print(f"packages/terminology/conceptmaps/{cm_id}.json: {problem}")
    for path in sorted(QUESTIONNAIRES.rglob("*.json")):
        if "archive" in path.relative_to(QUESTIONNAIRES).parts:
            continue
        for problem in sync_questionnaire(path, sources, check):
            failed = True
            print(f"{path.relative_to(ROOT)}: {problem}" + ("" if check else " (updated)"))
        for problem in check_templates(json.loads(path.read_text(encoding="utf-8")), conceptmaps):
            mapping_failed = True
            print(f"{path.relative_to(ROOT)}: {problem} (edit the template or the ConceptMap)")
    if check and failed:
        print("Run python3 packages/terminology/sync_valuesets.py to update the copies.")
    if (check and failed) or mapping_failed:
        return 1
    if not failed:
        print(f"{len(sources)} ValueSets, all copies in step; {len(conceptmaps)} ConceptMap(s), templates in step.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
