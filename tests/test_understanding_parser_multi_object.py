"""P1.5 Fix-5: the parser's contract for multi-object model answers.

A real Unity HMI acceptance (D:\\mon\\DFHMI03) had the model answer with
two top-level JSON objects: the overview (mistakenly written as an evidence
item) first, the seven list sections second. The old parser kept only the
first object and reported a missing section. These tests pin the new
contract — bounded, complementary-only merging — and the original behaviour
that must not regress.

Every test is offline: it calls :func:`parse_understanding` directly or
drives the service with the mock provider. No network, no real model.
The locked regression input is ``tests/fixtures/unity_split_answer.json``,
a byte-identical copy of that real answer (SHA1
``7ce48e01a73c7f4593106fbfebcac99bd6e170f7``).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from app.projects.understanding import prompts as understanding_prompts
from app.projects.understanding.exceptions import UnderstandingFormatError
from app.projects.understanding.parser import (
    MAX_TOP_LEVEL_OBJECTS,
    parse_understanding,
)
from app.projects.understanding.prompts import REQUIRED_SECTIONS

FIXTURE = Path(__file__).parent / "fixtures" / "unity_split_answer.json"
FIXTURE_SHA1 = "7ce48e01a73c7f4593106fbfebcac99bd6e170f7"

LIST_SECTIONS = ("technical_stack_analysis", "architecture", "dependencies",
                 "project_status", "risks", "recommendations")


# ----------------------------------------------------------------------
# Builders
# ----------------------------------------------------------------------
def _item(text, evidence="inferred", basis=None):
    return {"text": text, "evidence": evidence, "basis": basis or []}


def _module(name, evidence="inferred"):
    return {"name": name, "roles": [f"{name} role"], "evidence": evidence,
            "basis": []}


def _full_answer():
    return {
        "overview": "A small Python service that exposes a FastAPI app.",
        "technical_stack_analysis": [_item(
            "Written in Python 3.12 with FastAPI.", "detected",
            ["pyproject.toml"])],
        "architecture": [_item("Entry point is app/main.py.", "detected",
                               ["main.py"])],
        "core_modules": [_module("app")],
        "dependencies": [_item("FastAPI is the web framework.", "detected",
                               ["pyproject.toml"])],
        "project_status": [_item("Branch main, working tree clean.",
                                 "detected", ["git"])],
        "risks": [_item("Thin structure coverage.")],
        "recommendations": [_item("Record architecture notes.")],
    }


def _dump(*objects):
    return "\n".join(json.dumps(obj, ensure_ascii=False) for obj in objects)


def _concat(*objects):
    """Objects written back to back, no separator: whoever serialised them
    chose the spacing, so a value that repeats stays byte-identical."""
    return "".join(json.dumps(obj, ensure_ascii=False) for obj in objects)


def _without(*names):
    answer = _full_answer()
    for name in names:
        answer.pop(name)
    return answer


# ======================================================================
# 1-3. Single-object answers keep working exactly as before
# ======================================================================
def test_single_complete_object_parses():
    parsed = parse_understanding(_dump(_full_answer()))

    assert parsed.overview == _full_answer()["overview"]
    assert parsed.object_count == 1
    assert parsed.merge_notes == []
    assert parsed.dropped == []
    assert [item["text"] for item in parsed.sections["architecture"]] == [
        "Entry point is app/main.py."]
    assert parsed.sections["core_modules"][0]["name"] == "app"


def test_markdown_fence_with_one_object_parses():
    text = f"```json\n{_dump(_full_answer())}\n```"

    parsed = parse_understanding(text)

    assert parsed.object_count == 1
    assert parsed.overview


def test_preamble_and_postamble_prose_are_tolerated():
    text = f"Here is the analysis:\n{_dump(_full_answer())}\nHope this helps."

    parsed = parse_understanding(text)

    assert parsed.object_count == 1
    assert parsed.merge_notes[0].startswith("skipped text at char 0")


# ======================================================================
# 4. Two complementary objects (the real failure shape)
# ======================================================================
def test_complementary_objects_merge():
    first = {"overview": "Overview from the first object."}
    second = _without("overview")

    parsed = parse_understanding(_dump(first, second))

    assert parsed.overview == "Overview from the first object."
    assert parsed.object_count == 2
    assert not parsed.dropped
    for name in LIST_SECTIONS:
        assert [item["text"] for item in parsed.sections[name]] == [
            item["text"] for item in second[name]]
    assert parsed.sections["core_modules"][0]["name"] == "app"
    assert any("merged 2 top-level JSON objects" in note
               for note in parsed.merge_notes)


def test_objects_separated_by_prose_are_not_silently_dropped():
    text = (f"{json.dumps({'overview': 'First.'})}\n"
            f"以下是其余部分：\n"
            f"{json.dumps(_without('overview'), ensure_ascii=False)}")

    parsed = parse_understanding(text)

    assert parsed.object_count == 2
    assert any("skipped text" in note for note in parsed.merge_notes)


# ======================================================================
# 5-6. Repeated keys: equal accepted, conflicting rejected
# ======================================================================
def test_repeated_key_with_equal_value_is_accepted():
    answer = _full_answer()
    first = {"overview": answer.pop("overview"),
             "architecture": answer["architecture"]}
    second = answer          # still carries the same "architecture" value

    parsed = parse_understanding(_concat(first, second))

    assert parsed.object_count == 2
    assert [item["text"] for item in parsed.sections["architecture"]] == [
        "Entry point is app/main.py."]
    assert any("'architecture' repeated with equal value" in note
               for note in parsed.merge_notes)


def test_conflicting_key_is_rejected_not_resolved():
    first = {"overview": "First overview.",
             "risks": [_item("First risk.")]}
    second = _without("overview")
    second["risks"] = [_item("A different risk set.")]

    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding(_concat(first, second))

    message = str(caught.value)
    assert "conflicting values" in message
    assert "risks" in message
    assert "1" in message and "2" in message


def test_conflicting_overview_is_rejected():
    first = {"overview": "First overview."}
    second = _full_answer()

    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding(_dump(first, second))

    assert "overview" in str(caught.value)
    assert "conflicting" in str(caught.value)


# ======================================================================
# 7-8. Required sections after merging
# ======================================================================
def test_first_object_missing_required_section_is_completed_by_second():
    answer = _full_answer()
    first = {"overview": answer.pop("overview"),
             "architecture": answer.pop("architecture")}
    # The second object completes every required section the first lacks.
    second = {"technical_stack_analysis": answer.pop(
        "technical_stack_analysis"),
        "project_status": answer.pop("project_status")}

    parsed = parse_understanding(_concat(first, second))

    assert parsed.overview
    assert parsed.sections["technical_stack_analysis"][0]["text"].startswith(
        "Written in Python")
    assert parsed.sections["architecture"][0]["text"] == \
        "Entry point is app/main.py."


def test_merged_objects_still_missing_required_section_raise():
    text = _dump({"overview": "Only an overview."},
                 {"architecture": [_item("Some architecture.")]})

    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding(text)

    assert "technical_stack_analysis" in str(caught.value)


def test_required_section_still_must_be_a_list():
    text = _dump({"overview": "Overview."},
                 {"technical_stack_analysis": "not a list"})

    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding(text)

    assert "technical_stack_analysis" in str(caught.value)
    assert "list" in str(caught.value)


# ======================================================================
# 9-11. Bounds and content that cannot be explained
# ======================================================================
def test_more_objects_than_the_cap_are_rejected():
    text = _dump(
        {"overview": "Overview."},
        {"architecture": [_item("Architecture.")]},
        {"project_status": [_item("Status.")]})

    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding(text)

    message = str(caught.value)
    assert f"more than {MAX_TOP_LEVEL_OBJECTS}" in message
    assert MAX_TOP_LEVEL_OBJECTS == 2


@pytest.mark.parametrize("second", [
    '{"overview": ',
    '{"risks": [}}',
    '{"risks": [1, 2',
])
def test_invalid_second_object_fails_the_whole_answer(second):
    text = f"{json.dumps(_full_answer())}\n{second}"

    with pytest.raises(UnderstandingFormatError):
        parse_understanding(text)


def test_unexplained_json_fragment_after_the_object_is_reported():
    # Complete answer, then text that starts like another object but ends
    # before its closing brace. It must be reported, never dropped silently.
    text = f'{json.dumps(_full_answer())}\n{{"overview": "broken'

    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding(text)

    message = str(caught.value)
    assert "after char" in message
    assert "not closed" in message
    assert caught.value.excerpt.startswith('{"overview": "broken')


def test_json_array_after_the_object_is_reported():
    text = f'{json.dumps(_full_answer())}\n[1, 2, 3]'

    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding(text)

    assert "unexplained JSON content" in str(caught.value)
    assert caught.value.excerpt.startswith("[1, 2, 3]")


def test_quoted_fragment_after_the_object_is_reported():
    text = f'{json.dumps(_full_answer())}\n"a trailing string"'

    with pytest.raises(UnderstandingFormatError):
        parse_understanding(text)


def test_unclosed_single_object_is_rejected():
    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding('{"overview": "x", "architecture": [')

    assert "not closed" in str(caught.value)


# ======================================================================
# 12-13. Strings, escapes and nested objects are not mistaken for objects
# ======================================================================
def test_braces_and_escapes_inside_strings_do_not_split_objects():
    tricky = _full_answer()
    tricky["overview"] = 'It uses {"like": "json"} and a \\ backslash.'
    tricky["architecture"] = [_item('Class name "Foo{Bar}" is literal.')]

    parsed = parse_understanding(_dump(tricky))

    assert parsed.object_count == 1
    assert parsed.overview == tricky["overview"]
    assert parsed.sections["architecture"][0]["text"] == \
        'Class name "Foo{Bar}" is literal.'


def test_nested_objects_are_not_top_level_objects():
    answer = _full_answer()
    answer["core_modules"] = [{"name": "app", "roles": ["entry"],
                               "evidence": "inferred",
                               "basis": [],
                               "links": {"depends_on": {"ui": True}}}]

    parsed = parse_understanding(json.dumps(answer))

    assert parsed.object_count == 1
    assert parsed.sections["core_modules"][0]["name"] == "app"


# ======================================================================
# 14. Empty and non-string input
# ======================================================================
@pytest.mark.parametrize("text", ["", "   \n\t", None, {}, ["overview"]])
def test_empty_or_non_string_input_raises(text):
    with pytest.raises(UnderstandingFormatError):
        parse_understanding(text)


def test_text_without_any_object_raises():
    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding("I cannot answer that.")

    assert "no JSON object" in str(caught.value)


# ======================================================================
# 15. Semantics the merge must not bend
# ======================================================================
def test_object_shaped_overview_contributes_nothing():
    answer = _full_answer()
    answer["overview"] = {"overview": "Text hidden in an object",
                          "evidence": "inferred"}

    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding(json.dumps(answer))

    assert "no usable overview" in str(caught.value)


def test_first_object_values_are_never_overwritten():
    first = {"overview": "First overview.",
             "risks": [_item("First risk.")]}
    second = _without("overview", "risks")
    second["risks"] = [_item("A different risk.")]

    with pytest.raises(UnderstandingFormatError):
        parse_understanding(_dump(first, second))

    # With equal values the first object's value is the one kept.
    second["risks"] = list(first["risks"])
    parsed = parse_understanding(_dump(first, second))
    assert [item["text"] for item in parsed.sections["risks"]] == [
        "First risk."]


def test_unknown_keys_from_all_objects_are_dropped_with_dedupe():
    first = {"overview": "Overview.", "notes": "a"}
    second = _without("overview")
    second["notes"] = "a"
    second["schema"] = "other"

    parsed = parse_understanding(_concat(first, second))

    assert parsed.dropped == ["notes", "schema"]


@pytest.mark.parametrize("section", LIST_SECTIONS + ("core_modules",))
def test_merged_items_still_pass_item_validation(section):
    bad = _without("overview")
    bad[section] = ["not an object"]

    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding(_dump({"overview": "Overview."}, bad))

    assert section in str(caught.value)


# ======================================================================
# 16. Real failure replay: the exact answer that used to fail
# ======================================================================
def test_real_unity_split_answer_is_now_parsed():
    data = FIXTURE.read_bytes()
    assert hashlib.sha1(data).hexdigest() == FIXTURE_SHA1
    raw = data.decode("utf-8")
    assert raw.count("\n") + 1 == 2

    parsed = parse_understanding(raw)

    assert parsed.object_count == 2
    assert len(parsed.overview) == 807
    assert parsed.overview.startswith("DFHMI03 is a Unity 2022.3.55f1c1")
    assert parsed.dropped == ["basis", "evidence"]
    counts = {name: len(parsed.sections[name])
              for name in LIST_SECTIONS + ("core_modules",)}
    assert counts == {
        "technical_stack_analysis": 7, "architecture": 7, "core_modules": 7,
        "dependencies": 5, "project_status": 6, "risks": 6,
        "recommendations": 6}
    assert sum(counts.values()) == 44
    for name in REQUIRED_SECTIONS:
        if name == "overview":
            assert parsed.overview.strip()
        else:
            assert isinstance(parsed.sections[name], list)
            assert parsed.sections[name]


def test_excerpt_stays_bounded_and_never_leaks_the_whole_answer():
    with pytest.raises(UnderstandingFormatError) as caught:
        parse_understanding(_dump({"overview": "x"}, {"risks": []},
                                  {"dependencies": []}))

    assert len(caught.value.excerpt) <= 200


# ======================================================================
# 17. Prompt contract
# ======================================================================
def test_prompt_requires_exactly_one_object():
    prompt = understanding_prompts._INSTRUCTIONS

    assert "EXACTLY ONE top-level JSON object" in prompt
    assert "Do not output a second JSON object" in prompt
    assert "ONE plain string" in prompt
    assert "never write it as an object" in prompt
    assert "Every key in the shape above must be present" in prompt
    assert understanding_prompts.PROMPT_VERSION == "1.2"


def test_prompt_keeps_evidence_rules_and_sections():
    prompt = understanding_prompts._INSTRUCTIONS

    for name in understanding_prompts.PROMPT_SECTIONS:
        assert name in prompt
    assert '"detected"' in prompt and '"inferred"' in prompt
    assert "never invent directories" in prompt
    assert "Never fabricate a module name" in prompt
