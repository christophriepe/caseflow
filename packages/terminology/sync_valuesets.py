"""Keeps the ValueSets embedded in the Questionnaires in step with packages/terminology/valuesets.

Every file in valuesets/ is the source of one ValueSet. A Questionnaire item uses it with
``answerValueSet: "#<id>"`` and the Questionnaire carries a copy of it in ``contained``
(same id, url, version and content): the form preview and the backend can only read
ValueSets contained in the Questionnaire, there is no terminology server.

    python3 packages/terminology/sync_valuesets.py          # write the copies (and tidy the source files)
    python3 packages/terminology/sync_valuesets.py --check  # only report; exit 1 if a copy is missing or differs

Archived Questionnaire versions (any folder named "archive") are never touched.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VALUESETS = Path(__file__).resolve().parent / "valuesets"
QUESTIONNAIRES = ROOT / "packages" / "form-definitions" / "questionnaires"
CANONICAL_BASE = "https://caseflow.example/ValueSet/"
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


def load_sources() -> dict[str, dict]:
    sources = {}
    for path in sorted(VALUESETS.glob("*.json")):
        vs = json.loads(path.read_text(encoding="utf-8"))
        problems = []
        if vs.get("resourceType") != "ValueSet":
            problems.append("not a ValueSet")
        if vs.get("id") != path.stem:
            problems.append(f"id {vs.get('id')!r} differs from the file name")
        if vs.get("url") != CANONICAL_BASE + path.stem:
            problems.append(f"url should be {CANONICAL_BASE + path.stem}")
        if not vs.get("version"):
            problems.append("no version")
        if problems:
            sys.exit(f"{path.relative_to(ROOT)}: " + "; ".join(problems))
        sources[path.stem] = vs
    return sources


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
    failed = False
    if not check:
        for vs_id, vs in sources.items():
            (VALUESETS / f"{vs_id}.json").write_text(fmt(vs, 0) + "\n", encoding="utf-8")
    for path in sorted(QUESTIONNAIRES.rglob("*.json")):
        if "archive" in path.relative_to(QUESTIONNAIRES).parts:
            continue
        for problem in sync_questionnaire(path, sources, check):
            failed = True
            print(f"{path.relative_to(ROOT)}: {problem}" + ("" if check else " (updated)"))
    if check and failed:
        print("Run python3 packages/terminology/sync_valuesets.py to update the copies.")
        return 1
    if not failed:
        print(f"{len(sources)} ValueSets, all copies in step.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
