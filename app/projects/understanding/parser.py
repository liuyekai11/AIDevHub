"""Parsing and validation of the model's structured understanding (P1.5-A).

The model is asked for exactly one JSON object. Real models occasionally
wrap it in a markdown fence, add a sentence before it, or (as a real Unity
project acceptance showed) split the answer over **two** top-level objects:
the overview in the first, the list sections in the second. The parser is
therefore tolerant about the *envelope* and strict about the *content*:

* the envelope accepts 1 to :data:`MAX_TOP_LEVEL_OBJECTS` complete top-level
  objects, separated only by whitespace, fences or prose, and merges them;
* the merge is complementary-only: a section may come from one object only,
  or from several objects with exactly equal values. A conflicting value,
  an unparsable object or an unexplained fragment ending in ``{`` fails the
  whole answer — the parser never picks "the first" or "the last" object;
* anything left over after the last object is tolerated only when it reads
  as prose or a closing fence; a fragment that opens like JSON — ``{`` is
  consumed by the object scan itself, ``[`` or ``"`` in the tail is checked
  after it — is reported, never silently dropped;
* the merged object then goes through the original strict validation
  unchanged (required sections, list shapes, per-item rules, ``dropped``).

Anything that fails becomes an
:class:`~.exceptions.UnderstandingFormatError` with a bounded excerpt, so a
bad answer never half-populates a result.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List

from .exceptions import UnderstandingFormatError
from .models import EVIDENCE_INFERRED, EVIDENCE_LEVELS, EVIDENCE_UNKNOWN
from .prompts import REQUIRED_SECTIONS

#: Upper bound on the excerpt kept for diagnostics.
_EXCERPT = 200

#: Upper bound on the complete top-level JSON objects one answer may carry.
#: The real failure split the answer over two; a third object is a model
#: still breaking the contract, so it is reported instead of merged.
MAX_TOP_LEVEL_OBJECTS = 2


class ParsedUnderstanding:
    """The validated content of one model answer, before fact-checking.

    :attr:`sections` maps each prompt section to a list of plain dicts
    (``text`` / ``evidence`` / ``basis``, or ``name`` / ``roles`` / ... for
    modules). :attr:`overview` is the overview string. :attr:`dropped` names
    any extra top-level keys the model added (kept for diagnostics, never
    merged into the result). :attr:`object_count` and :attr:`merge_notes`
    record how many top-level objects the answer used and which keys were
    taken from a later object, for diagnostics only.
    """

    def __init__(self, *, overview: str,
                 sections: Dict[str, List[Dict[str, Any]]],
                 dropped: List[str], object_count: int = 1,
                 merge_notes: List[str] | None = None):
        self.overview = overview
        self.sections = sections
        self.dropped = dropped
        self.object_count = object_count
        self.merge_notes = list(merge_notes or [])


def parse_understanding(text: Any) -> ParsedUnderstanding:
    """Parse and validate the model's answer."""
    if not isinstance(text, str) or not text.strip():
        raise UnderstandingFormatError(
            "the model returned no content", excerpt=repr(text)[:_EXCERPT])
    objects, notes = _split_objects(text)
    data = _merge_objects(objects, notes)
    overview = data.get("overview")
    if not isinstance(overview, str) or not overview.strip():
        raise UnderstandingFormatError(
            "the model answer has no usable overview",
            excerpt=text[:_EXCERPT])
    for section in REQUIRED_SECTIONS:
        if section == "overview":
            continue
        value = data.get(section)
        if value is None:
            raise UnderstandingFormatError(
                f"the model answer is missing section {section!r}",
                excerpt=text[:_EXCERPT])
        if not isinstance(value, list):
            raise UnderstandingFormatError(
                f"section {section!r} must be a list, got "
                f"{type(value).__name__}", excerpt=text[:_EXCERPT])
    sections: Dict[str, List[Dict[str, Any]]] = {}
    for name in ("technical_stack_analysis", "architecture", "dependencies",
                 "project_status", "risks", "recommendations"):
        sections[name] = _items(name, data.get(name))
    sections["core_modules"] = _modules(data.get("core_modules"))
    dropped = sorted(key for key in data
                     if key not in _KNOWN_KEYS)
    return ParsedUnderstanding(overview=overview.strip(), sections=sections,
                               dropped=dropped, object_count=len(objects),
                               merge_notes=notes)


_KNOWN_KEYS = frozenset(
    ("overview", "technical_stack_analysis", "architecture", "core_modules",
     "dependencies", "project_status", "risks", "recommendations"))


def _split_objects(text: str) -> tuple[List[Dict[str, Any]], List[str]]:
    """Split ``text`` into its complete top-level JSON objects.

    Walks the text from the first ``{``. Between objects only prose, fences
    or whitespace may appear (the tolerated preamble/postamble); each object
    must itself be valid JSON and must be an object. An unterminated object,
    an invalid one, or more than :data:`MAX_TOP_LEVEL_OBJECTS` objects fails
    the whole answer — nothing is skipped, so a half-merged result is never
    built. Returns the objects and one note per non-empty prose gap.
    """
    objects: List[Dict[str, Any]] = []
    notes: List[str] = []
    position = 0
    while True:
        start = text.find("{", position)
        if start < 0:
            break
        gap = text[position:start].strip()
        if gap:
            notes.append(f"skipped text at char {position}")
        if len(objects) >= MAX_TOP_LEVEL_OBJECTS:
            raise UnderstandingFormatError(
                f"the model answer contains more than "
                f"{MAX_TOP_LEVEL_OBJECTS} top-level JSON objects (started "
                f"another one at char {start})", excerpt=text[:_EXCERPT])
        candidate = _balanced_object(text, start)
        if candidate is None:
            where = "its JSON object" if not objects else \
                f"the JSON value after char {position}"
            raise UnderstandingFormatError(
                f"the model answer's {where} is not closed",
                excerpt=text[start:start + _EXCERPT])
        try:
            data = json.loads(candidate)
        except ValueError as error:
            raise UnderstandingFormatError(
                f"the model answer's JSON object at char {start} is not "
                f"valid JSON: {error.__class__.__name__}",
                excerpt=text[:_EXCERPT]) from error
        if not isinstance(data, dict):
            raise UnderstandingFormatError(
                "the model answer is not a JSON object",
                excerpt=text[:_EXCERPT])
        objects.append(data)
        position = start + len(candidate)
    if not objects:
        raise UnderstandingFormatError(
            "the model answer contains no JSON object", excerpt=text[:_EXCERPT])
    tail = text[position:].strip()
    if tail and tail[0] in "[\"":
        # No ``{`` remains (the loop consumed them all), but the answer is
        # followed by something that opens like a JSON value. Prose and a
        # closing fence are tolerated; this is not prose, and dropping it
        # silently would hide content the model added after its object.
        raise UnderstandingFormatError(
            "the model answer has unexplained JSON content after its JSON "
            f"object (char {position})", excerpt=tail[:_EXCERPT])
    return objects, notes


def _merge_objects(objects: List[Dict[str, Any]],
                   notes: List[str]) -> Dict[str, Any]:
    """Merge the split objects under one complementary-only contract.

    ``overview`` takes the first non-empty string (an object-shaped
    ``overview`` contributes nothing; missing it is reported by the normal
    validation). Every other known key may come from a single object only,
    or from several objects with exactly equal values; equal repeats are
    noted, differing ones fail with the key and the object positions.
    The first object's values are never overwritten. Unknown top-level keys
    are carried through unchanged, as before, and end up in ``dropped``.
    """
    merged: Dict[str, Any] = {}
    origin: Dict[str, int] = {}
    repeat: Dict[str, int] = {}
    for index, data in enumerate(objects):
        for key, value in data.items():
            if key == "overview":
                if not (isinstance(value, str) and value.strip()):
                    continue
                if "overview" not in merged:
                    merged[key] = value
                    origin[key] = index
                elif value.strip() != merged[key].strip():
                    raise UnderstandingFormatError(
                        f"conflicting values for 'overview' in JSON objects "
                        f"{origin[key] + 1} and {index + 1}",
                        excerpt=value[:_EXCERPT])
                else:
                    repeat[key] = repeat.get(key, 0) + 1
                continue
            if key not in merged:
                merged[key] = value
                origin[key] = index
            elif value == merged[key]:
                repeat[key] = repeat.get(key, 0) + 1
            else:
                raise UnderstandingFormatError(
                    f"conflicting values for {key!r} in JSON objects "
                    f"{origin[key] + 1} and {index + 1}",
                    excerpt=repr(value)[:_EXCERPT])
    if len(objects) > 1:
        notes.append(
            f"merged {len(objects)} top-level JSON objects: "
            + ", ".join(f"{key} from object {origin[key] + 1}"
                        for key in origin))
        for key in repeat:
            notes.append(
                f"{key!r} repeated with equal value in "
                f"{repeat[key]} later object(s)")
    return merged


def _balanced_object(text: str, start: int) -> str | None:
    """Return the substring from ``start`` to its matching ``}``.

    Skips over string literals so braces inside strings do not count.
    """
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def _items(section: str, value: Any) -> List[Dict[str, Any]]:
    """Normalise an evidence list.

    Every entry must be an object with non-empty ``text``. ``evidence`` is
    clamped to the known levels (an unknown or missing value becomes
    ``"unknown"``: the model did not state a basis, so none is claimed) and
    ``basis`` is reduced to strings.
    """
    if value is None:
        return []
    if not isinstance(value, list):
        raise UnderstandingFormatError(
            f"section {section!r} must be a list")
    result: List[Dict[str, Any]] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise UnderstandingFormatError(
                f"{section}[{index}] must be an object")
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            raise UnderstandingFormatError(
                f"{section}[{index}] has no text")
        evidence = item.get("evidence")
        result.append({
            "text": text.strip(),
            "evidence": evidence if evidence in EVIDENCE_LEVELS
            else EVIDENCE_UNKNOWN,
            "basis": _strings(item.get("basis")),
        })
    return result


def _modules(value: Any) -> List[Dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise UnderstandingFormatError("section 'core_modules' must be a list")
    result: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise UnderstandingFormatError(
                f"core_modules[{index}] must be an object")
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise UnderstandingFormatError(
                f"core_modules[{index}] has no name")
        clean = name.strip()
        if clean in seen:
            continue
        seen.add(clean)
        evidence = item.get("evidence")
        result.append({
            "name": clean,
            "roles": _strings(item.get("roles")),
            "evidence": evidence if evidence in EVIDENCE_LEVELS
            else EVIDENCE_INFERRED,
            "basis": _strings(item.get("basis")),
        })
    return result


def _strings(value: Any) -> List[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item).strip() for item in value
            if isinstance(item, (str, int, float)) and str(item).strip()]


__all__ = ["MAX_TOP_LEVEL_OBJECTS", "ParsedUnderstanding",
           "parse_understanding"]
