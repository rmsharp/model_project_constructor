"""A lone surrogate in a text field of a reply ends a data-agent builder as ``LLMParseError``.

``BACKLOG.md`` (the Larkspur item, point (vii), found by Session 321's review; and point 2 of
"Three more channels can still write a file that will not reload", found by Session 267 and
measured through the pipeline by Session 280) filed it: a JSON escape for half an emoji
(``"\\ud800"``) in a text field of a reply is accepted by every builder, because ``str()`` keeps it.
``DataAgent.run`` then returns ``COMPLETE`` and no writer takes the report: pydantic's JSON dump
(so ``CheckpointStore.save``) and LangGraph's msgpack serializer refuse it (an older ``ormsgpack``
drops the character without a word), and the CLI writes a file that will not reload.
``run_pipeline`` raised ``PydanticSerializationError`` out of itself after the whole data stage
was paid for, and the data report was on no disk.

**The treatment is applied by analogy, not ruled for this channel.** The operator's rulings on the
sibling channels were "rejected, never clamped" (Session 264, a ranking reply) and "reject, never
scrub" (Session 267, ``--request-context``); the intake graph's equivalent was refused the same way
(Session 318). A text the builder copies into its result and no writer can write is refused, by
name and position and never by value; nothing is scrubbed. Overturning it means changing
``_require_writable`` and flipping the refusals held here to acceptances.

**What these tests hold, and what they leave alone on purpose.**

* The refusal is *per copied text*: the output of each ``str`` and ``_texts`` coercion, not the
  reply. A lone surrogate in a key of the reply's own objects, in an extra key, or in prose around
  a fence reaches no writer and is still accepted, as is one inside a nested list or object
  (``str()`` of a container prints it as an escape). The keys of an object given where a list
  belongs ARE copied (``_texts`` makes them its entries) and are checked. Refusing what no writer
  sees is the over-refusal Sessions 318 and 321 measured.
* **The refusal is per reply and comes first.** A first reply with invalid SQL AND such a text
  fails the run after one prompt, where the SQL check alone would have discarded it and asked
  again; a wrong shape in the same reply always did the same (pinned below, both).
* ``rank_candidate_tables`` is left alone. Its sink checks for itself (``discovery._ranked``,
  Session 264) and keeps ignoring a row naming no entry, so a refusal in the builder would turn a
  pinned note and the replies it ignores into refusals (``test_discovery.py`` holds the consumer;
  two ignored shapes are pinned there).
* A *custom* ``LLMClient`` bypasses the builders and is out of reach of this change: still open in
  ``BACKLOG.md``, with a measured one-line remedy that is the operator's call.

**The reply is built from the JSON text, never from a Python string.** Two surrogate characters in
a Python string that sit side by side as a high and then a low one are written by ``json.dumps`` as
the escape of one astral character, and ``json.loads`` reads that back as one valid character: a
test that built "an adjacent pair" from a string would hold an accepted text and expect a refusal.
Each text here is the *content of a JSON string literal*, parsed by ``json.loads`` for the oracle.

**Every end-to-end test has a control that reaches ``COMPLETE`` through the stages it expects**, and
replies are routed by the stage the prompt names, not by call order: a reply in the wrong slot ends
as ``graph crashed: LLMParseError`` too (learning #449; this file's author made the mistake twice
before writing it). The older tests' faked SDK does not encode the request; the real one does, and
that is how three of the 22 fields were found to die one prompt later as a bare
``UnicodeEncodeError``.

Layers: the premise (the old builders accept), the grid (every text field x every text), the
message and the chain, list entries, precedence, the places nothing copies, hostile ``str``
subclasses, the pattern against ``str.encode`` and the two installed writers, a seeded differential
against the old builders, long texts, ``DataAgent.run`` and ``run_pipeline`` through the real SDK
over a mock transport, and the ranking builder left as it was.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import random
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anthropic
import httpx
import pytest
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from model_project_constructor_data_agent import anthropic_client as da_client
from model_project_constructor_data_agent.agent import DataAgent
from model_project_constructor_data_agent.anthropic_client import AnthropicLLMClient, LLMParseError
from pydantic import BaseModel

from model_project_constructor.agents.website.agent import WebsiteAgent
from model_project_constructor.agents.website.fake_client import FakeRepoClient
from model_project_constructor.orchestrator import CheckpointStore, run_pipeline
from tests.data_agent_package.test_wrong_shape_replies import (
    BASELINE,
    BUILDERS,
    PRIMARY,
    QC,
    REQ,
    SECRET,
    SHAPES,
    SHEET,
    SUMMARY,
    Builder,
    _everything_reachable,
    _new_outcome,
    _old_outcome,
    _stub_parse,
)
from tests.orchestrator.test_pipeline import _load_intake, _make_config
from tests.test_code_fence_is_linear import _deadline

BY_NAME = {b.name: b for b in BUILDERS}

#: The five builders whose texts go into a report. ``rank_candidate_tables`` is the sixth and is not
#: checked: see the module docstring.
CHECKED = (
    "generate_primary_queries",
    "generate_quality_checks",
    "summarize",
    "generate_datasheet",
    "generate_baseline_query",
)

#: Every text field of those five, written out by hand: a field a builder gains must be added here
#: (and so given a test) before the self-check below lets the suite pass.
DECLARED: list[tuple[str, str]] = [
    ("generate_primary_queries", "name"),
    ("generate_primary_queries", "sql"),
    ("generate_primary_queries", "purpose"),
    ("generate_primary_queries", "expected_row_count_order"),
    ("generate_primary_queries", "inventory_entries_used"),
    ("generate_quality_checks", "check_name"),
    ("generate_quality_checks", "check_sql"),
    ("generate_quality_checks", "expectation"),
    ("summarize", "summary"),
    ("summarize", "confirmed_expectations"),
    ("summarize", "unconfirmed_expectations"),
    ("summarize", "data_quality_concerns"),
    ("generate_datasheet", "motivation"),
    ("generate_datasheet", "composition"),
    ("generate_datasheet", "collection_process"),
    ("generate_datasheet", "preprocessing"),
    ("generate_datasheet", "uses"),
    ("generate_datasheet", "known_biases"),
    ("generate_datasheet", "maintenance"),
    ("generate_baseline_query", "metric_name"),
    ("generate_baseline_query", "sql"),
    ("generate_baseline_query", "measurement_unit"),
]
CELLS: list[tuple[Builder, str, str]] = [
    (BY_NAME[name], field, BY_NAME[name].kinds[field]) for name, field in DECLARED
]


def _cell_id(cell: tuple[Builder, str, str]) -> str:
    return f"{cell[0].name}.{cell[1]}"


BACKSLASH = chr(92)


def _u(*codes: str) -> str:
    """JSON escapes (a backslash, ``u`` and four hex digits) for each group of digits given, built
    by concatenation: a tool that rewrites a well-formed escape in source text into its character
    would turn a literal here into the wrong test (learning #397; it did, once, to this table)."""
    return "".join(BACKSLASH + "u" + code for code in codes)


#: The content of a JSON string literal, and whether a builder must refuse the text it reads as.
#: Hand-declared; ``test_the_table_says_what_the_parser_reads`` holds each flag against
#: ``json.loads`` and ``str.encode``. Several are traps for a wrong implementation: an escaped
#: backslash then ``ud800`` is the six ASCII characters and no surrogate at all; an escaped pair is
#: one valid astral character; a low surrogate before a high one is two lone ones.
ESCAPED: list[tuple[str, str, bool]] = [
    ("clean", "plain text", False),
    ("empty", "", False),
    ("lone-high", _u("d800"), True),
    ("lone-high-max", _u("dbff"), True),
    ("lone-low", _u("dc00"), True),
    ("lone-low-max", _u("dfff"), True),
    ("uppercase-hex", _u("D800"), True),
    ("high-then-text", _u("d83d") + "x", True),
    ("text-then-low", "x" + _u("de00"), True),
    ("inside-text", "ab" + _u("d800") + "cd", True),
    ("reversed-pair", _u("de00", "d83d"), True),
    ("two-highs", _u("d83d", "d83d"), True),
    ("pair-then-lone", _u("d83d", "de00", "d800"), True),
    ("backslash-then-lone", BACKSLASH * 2 + _u("d800"), True),
    ("valid-pair", _u("d83d", "de00"), False),
    ("valid-pair-in-text", "a" + _u("d83d", "de00") + "b", False),
    ("escaped-backslash-then-text", BACKSLASH * 2 + "ud800", False),
    ("just-below-the-block", _u("d7ff"), False),
    ("just-above-the-block", _u("e000"), False),
    ("replacement-character", _u("fffd"), False),
    ("noncharacter", _u("fffe"), False),
    ("nul", _u("0000"), False),
    ("raw-astral", chr(0x1F600), False),
    ("raw-highest", chr(0x10FFFF), False),
]
ESCAPED_IDS = [t[0] for t in ESCAPED]

#: The same, as the reply holds them when the characters themselves (not an escape) are in it.
#: ``json.loads`` does not join two raw surrogate characters into one, so an adjacent raw pair is
#: two lone ones where its escaped twin is one valid character.
RAW: list[tuple[str, str, bool]] = [
    ("clean", "plain text", False),
    ("lone-high", "x" + chr(0xD800) + "y", True),
    ("lone-low", "x" + chr(0xDC00) + "y", True),
    ("raw-pair-is-two-lone-ones", chr(0xD83D) + chr(0xDE00), True),
    ("valid-astral", chr(0x1F600), False),
    ("replacement-character", chr(0xFFFD), False),
]
RAW_IDS = [t[0] for t in RAW]

_TOKEN = "@@TEXT@@"


def _slot(kind: str) -> Any:
    return [_TOKEN] if kind == "texts" else _TOKEN


def _reply(b: Builder, field: str, kind: str, content: str, *, raw: bool = False) -> str:
    """The reply with ``content`` as the value of ``field`` (as the one entry of a list field).

    ``content`` is the *content of a JSON string literal* unless ``raw``, when it is the text
    itself and the reply holds its characters. Substituting into the dumped JSON, not building a
    Python string, is what keeps an escaped pair a pair (see the module docstring).
    """
    structure = b.wrap({**b.base, field: _slot(kind)})
    dumped = json.dumps(structure, ensure_ascii=not raw)
    assert dumped.count(f'"{_TOKEN}"') == 1
    return dumped.replace(f'"{_TOKEN}"', f'"{content}"')


def _text_of(content: str) -> str:
    return json.loads(f'"{content}"')


def _first_lone(text: str) -> tuple[int, int]:
    """Where the first lone surrogate of ``text`` is and which it is, by a loop and not the
    pattern under test."""
    for i, c in enumerate(text):
        if 0xD800 <= ord(c) <= 0xDFFF:
            return i, ord(c)
    raise AssertionError("the text holds no surrogate")


def _message(b: Builder, field: str, kind: str, text: str, *, entry: int = 0) -> str:
    i, cp = _first_lone(text)
    which = f" entry {entry}" if kind == "texts" else ""
    return (
        f"{b.prefix}: {field!r}{which} cannot be written as UTF-8: "
        f"the character at index {i} (U+{cp:04X}) is a lone surrogate"
    )


def _unwritable(text: str) -> bool:
    return any(0xD800 <= ord(c) <= 0xDFFF for c in text)


# --- the self-checks ----------------------------------------------------------------------------


def test_every_text_field_of_the_five_builders_is_in_the_grid() -> None:
    """A builder that gains a text field is not covered until it is written into ``DECLARED``."""
    found = {
        (b.name, field)
        for b in BUILDERS
        if b.name in CHECKED
        for field, kind in b.kinds.items()
        if kind in ("str", "texts")
    }
    assert found == set(DECLARED)
    assert len(DECLARED) == 22
    assert set(CHECKED) | {"rank_candidate_tables"} == {b.name for b in BUILDERS}


def test_the_table_says_what_the_parser_reads() -> None:
    """Each hand-declared flag agrees with ``json.loads`` and ``str.encode``, so a typo in the table
    cannot make a test expect the wrong thing. Includes the traps the table's comment names."""
    for tid, content, refused in ESCAPED:
        text = _text_of(content)
        try:
            text.encode("utf-8")
            writable = True
        except UnicodeEncodeError:
            writable = False
        assert (not writable) == refused, tid
        assert _unwritable(text) == refused, tid
    assert _text_of(_u("d83d", "de00")) == chr(0x1F600)  # an escaped pair is ONE character
    assert _text_of(r"\\ud800") == "\\ud800"  # six ASCII characters
    assert len(_text_of(_u("de00", "d83d"))) == 2  # a low one then a high one stay two
    for tid, text, refused in RAW:
        assert _unwritable(json.loads(json.dumps(text, ensure_ascii=False))) == refused, tid
    assert len(json.loads('"' + chr(0xD83D) + chr(0xDE00) + '"')) == 2  # raw: no joining


@pytest.mark.parametrize("cell", CELLS, ids=_cell_id)
def test_the_premise_the_old_builders_accept_every_text_in_every_field(
    cell: tuple[Builder, str, str],
) -> None:
    """The defect, per field: the builders as they stood build from a lone surrogate. (If they
    refused, nothing below would be exercising a change.)"""
    b, field, kind = cell
    for tid, content, _refused in ESCAPED:
        assert _old_outcome(b, _reply(b, field, kind, content))[0] == "built", (field, tid)
    assert _old_outcome(b, _reply(b, field, kind, "x\ud800y", raw=True))[0] == "built"


# --- the grid -----------------------------------------------------------------------------------


@pytest.mark.parametrize("cell", CELLS, ids=_cell_id)
def test_a_text_that_cannot_be_written_is_refused_by_name_and_position_and_the_rest_is_as_it_was(
    cell: tuple[Builder, str, str],
) -> None:
    """Every field x every text. A refusal is exactly ``LLMParseError`` with the message below; an
    accepted text builds exactly what the old builder built (the result, not just its type)."""
    b, field, kind = cell
    for tid, content, refused in ESCAPED:
        reply = _reply(b, field, kind, content)
        old, new = _old_outcome(b, reply), _new_outcome(b, reply)
        if refused:
            assert new[0] == "refused", (tid, new)
            assert type(new[1]) is LLMParseError, (tid, new)
            assert str(new[1]) == _message(b, field, kind, _text_of(content)), tid
        else:
            assert new == old, tid
    for tid, text, refused in RAW:
        reply = _reply(b, field, kind, text, raw=True)
        old, new = _old_outcome(b, reply), _new_outcome(b, reply)
        if refused:
            assert new[0] == "refused" and type(new[1]) is LLMParseError, (tid, new)
            assert str(new[1]) == _message(b, field, kind, text), tid
        else:
            assert new == old, tid


@pytest.mark.parametrize("cell", CELLS, ids=_cell_id)
def test_the_refusal_never_carries_the_text_or_a_chain_that_does(
    cell: tuple[Builder, str, str],
) -> None:
    """The text round the surrogate is a token a gateway echoed: no six-character piece of it is in
    the message, the printed traceback or what ``__cause__``, ``__context__`` and the arguments
    reach, and there is no ``__cause__`` or ``__context__`` to reach it by. (An
    ``UnicodeEncodeError`` caught and chained would keep the whole text of the field as its
    ``object``; the message is raised outside the ``except``.)"""
    b, field, kind = cell
    content = SECRET + r"\ud800" + SECRET
    outcome = _new_outcome(b, _reply(b, field, kind, content))
    assert outcome[0] == "refused"
    exc: BaseException = outcome[1]
    assert exc.__cause__ is None and exc.__context__ is None
    # Nothing else of the exception holds the text either: not its arguments (only the message), not
    # an attribute (a ``.text`` or ``.object``), not a note.
    assert exc.args == (str(exc),) and not vars(exc) and not getattr(exc, "__notes__", None)
    shown = "".join(traceback.format_exception(exc)) + _everything_reachable(exc)
    leaked = [SECRET[i : i + 6] for i in range(len(SECRET) - 5) if SECRET[i : i + 6] in shown]
    assert not leaked
    assert str(exc).isascii()


@pytest.mark.parametrize("cell", [c for c in CELLS if c[2] == "texts"], ids=_cell_id)
def test_a_list_field_names_the_entry_and_a_text_where_a_list_belongs_names_the_letter(
    cell: tuple[Builder, str, str],
) -> None:
    b, field, _kind = cell
    reply = json.dumps(b.wrap({**b.base, field: ["a", "b\ud800", "c"]}))
    outcome = _new_outcome(b, reply)
    assert outcome[0] == "refused"
    assert str(outcome[1]) == _message(b, field, "texts", "b\ud800", entry=1)
    # ``_texts`` iterates a text into its letters, as it always did: the third letter is the one.
    reply = json.dumps(b.wrap({**b.base, field: "ab\ud800"}))
    assert _old_outcome(b, reply)[0] == "built"
    outcome = _new_outcome(b, reply)
    assert outcome[0] == "refused"
    assert str(outcome[1]) == _message(b, field, "texts", "\ud800", entry=2)


@pytest.mark.parametrize("cell", [c for c in CELLS if c[2] == "texts"], ids=_cell_id)
def test_the_keys_of_an_object_given_where_a_list_belongs_are_copied_and_so_checked(
    cell: tuple[Builder, str, str],
) -> None:
    """``_texts`` iterates an object into its keys, which become the list's entries: unlike a key of
    the reply's own objects, those reach the result. (A review found the docstrings saying a key is
    never copied; for this shape it is.)"""
    b, field, _kind = cell
    key = "k" + chr(0xD800) + "y"
    reply = json.dumps(b.wrap({**b.base, field: {key: 1}}))
    assert _old_outcome(b, reply)[0] == "built"
    outcome = _new_outcome(b, reply)
    assert outcome[0] == "refused"
    assert str(outcome[1]) == _message(b, field, "texts", key, entry=0)
    clean = json.dumps(b.wrap({**b.base, field: {"k": 1}}))
    assert _new_outcome(b, clean) == _old_outcome(b, clean)


@pytest.mark.parametrize("cell", [c for c in CELLS if c[2] == "texts"], ids=_cell_id)
def test_the_first_bad_entry_is_named_and_one_deep_in_a_long_list_or_entry_is_found(
    cell: tuple[Builder, str, str],
) -> None:
    b, field, _kind = cell
    lone = chr(0xD800)

    def refused_message(entries: list[str]) -> str:
        outcome = _new_outcome(b, json.dumps(b.wrap({**b.base, field: entries})))
        assert outcome[0] == "refused" and type(outcome[1]) is LLMParseError
        return str(outcome[1])

    two = ["ok", "a" + lone, "b" + chr(0xDC00)]
    assert refused_message(two) == _message(b, field, "texts", "a" + lone, entry=1)
    long_list = ["entry"] * 100
    long_list[73] = "x" + lone
    assert refused_message(long_list) == _message(b, field, "texts", "x" + lone, entry=73)
    long_entry = "y" * 19_999 + lone
    assert refused_message([long_entry]) == _message(b, field, "texts", long_entry, entry=0)


def test_an_element_other_than_the_first_is_named_by_its_position() -> None:
    """The ``where`` is the element's (and a check's is its group's and its own), and nothing built
    before the refusal is returned."""
    primary = BY_NAME["generate_primary_queries"]
    outcome = _new_outcome(primary, json.dumps([PRIMARY, {**PRIMARY, "purpose": "p\ud800"}]))
    assert outcome[0] == "refused"
    assert str(outcome[1]) == (
        "generate_primary_queries[1]: 'purpose' cannot be written as UTF-8: "
        "the character at index 1 (U+D800) is a lone surrogate"
    )
    checks = BY_NAME["generate_quality_checks"]
    reply = json.dumps([[QC], [QC, {**QC, "expectation": "\udc00"}]])
    outcome = _new_outcome(checks, reply)
    assert outcome[0] == "refused"
    assert str(outcome[1]) == (
        "generate_quality_checks[1][1]: 'expectation' cannot be written as UTF-8: "
        "the character at index 0 (U+DC00) is a lone surrogate"
    )


def test_when_two_fields_are_at_fault_the_first_in_the_constructors_order_is_named() -> None:
    """The fields are coerced in a fixed order, so which fault is named is a fact worth holding:
    a surrogate in an early field beats one in a later field and beats a wrong shape after it,
    and a wrong shape before it beats the surrogate."""
    sheet = BY_NAME["generate_datasheet"]
    both = {**SHEET, "motivation": "m\ud800", "maintenance": "x\udc00"}
    outcome = _new_outcome(sheet, json.dumps(both))
    assert str(outcome[1]) == _message(sheet, "motivation", "str", "m\ud800")
    early_then_wrong_shape = {**SHEET, "motivation": "m\ud800", "known_biases": None}
    outcome = _new_outcome(sheet, json.dumps(early_then_wrong_shape))
    assert str(outcome[1]) == _message(sheet, "motivation", "str", "m\ud800")
    wrong_shape_then_late = {**SHEET, "known_biases": None, "maintenance": "x\udc00"}
    outcome = _new_outcome(sheet, json.dumps(wrong_shape_then_late))
    assert str(outcome[1]) == (
        "generate_datasheet: 'known_biases' has the wrong shape: got NoneType (TypeError)"
    )


# --- what nothing copies is not refused ---------------------------------------------------------


def _ignored_replies(b: Builder, field: str, kind: str) -> list[tuple[str, str, str]]:
    """``(what, the reply, the JSON the old builder reads from it)`` with a lone surrogate somewhere
    no builder copies into its result. The old oracle reads JSON only, so for a reply wrapped in
    prose it is given the JSON inside the fence."""
    lone = "x" + chr(0xD800) + "y"
    nested: Any = [["a" + lone]] if kind == "texts" else ["a" + lone]
    keyed: Any = [{"k" + lone: 1}] if kind == "texts" else {"k" + lone: 1}
    plain = json.dumps(b.wrap(dict(b.base)))
    out: list[tuple[str, str, str]] = []
    for what, structure in [
        ("extra key", {**b.base, "notes": lone}),
        ("key name", {**b.base, "k" + lone: 1}),
        ("nested list in the field", {**b.base, field: nested}),
        ("nested object key in the field", {**b.base, field: keyed}),
    ]:
        reply = json.dumps(b.wrap(structure))
        out.append((what, reply, reply))
    out.append(("prose round a fence", f"Sure {lone}:\n```json\n{plain}\n```\nbye {lone}", plain))
    return out


@pytest.mark.parametrize("cell", CELLS, ids=_cell_id)
def test_a_surrogate_nothing_copies_into_the_result_is_not_refused(
    cell: tuple[Builder, str, str],
) -> None:
    """The refusal is of what reaches a writer. ``str()`` of a list or an object prints a
    surrogate as an escape, a key of the reply's own objects is never copied, and prose round a
    fence is dropped; the old builders built from all of these, and so must these."""
    b, field, kind = cell
    for what, reply, old_reply in _ignored_replies(b, field, kind):
        old, new = _old_outcome(b, old_reply), _new_outcome(b, reply)
        assert old[0] == "built", what
        assert new == old, what


def test_a_text_where_an_object_belongs_is_refused_for_its_shape_as_before() -> None:
    """A group of checks holding texts (a model that wrote the strings and not the objects) ends as
    the shape error it always did. The group is not a text field, so its entries are not searched
    for a surrogate: a refusal for one would name a text nothing was going to copy."""
    checks = BY_NAME["generate_quality_checks"]
    reply = json.dumps([["a" + chr(0xD800)]])
    old, new = _old_outcome(checks, reply), _new_outcome(checks, reply)
    assert old[0] == "refused" and new[0] == "refused"
    assert type(new[1]) is LLMParseError
    assert str(new[1]) == "generate_quality_checks[0][0]: expected JSON object, got str"


class _EncodeLies(str):
    def encode(self, *args: Any, **kwargs: Any) -> bytes:
        return b""


class _EncodeRaises(str):
    def encode(self, *args: Any, **kwargs: Any) -> bytes:
        raise UnicodeEncodeError("utf-8", "", 0, 1, "boom")


class _Says:
    """A value whose ``str()`` is the text given: ``str(_Says(t))`` returns ``t`` itself, subclass
    and all, which is how a hostile text can reach a result."""

    def __init__(self, text: str) -> None:
        self._text = text

    def __str__(self) -> str:
        return self._text


HOSTILE: list[tuple[str, Callable[[], str], bool]] = [
    ("encode-lies-about-a-surrogate", lambda: _EncodeLies("a\ud800"), True),
    ("encode-raises-on-clean-text", lambda: _EncodeRaises("clean"), False),
    ("encode-raises-on-a-surrogate", lambda: _EncodeRaises("a\ud800"), True),
]


@pytest.mark.parametrize("cell", CELLS, ids=_cell_id)
def test_a_str_subclass_cannot_change_the_verdict_on_what_is_copied(
    monkeypatch: pytest.MonkeyPatch, cell: tuple[Builder, str, str]
) -> None:
    """The verdict is on the characters, not on what a subclass says about itself: ``encode`` that
    lies or raises changes nothing (the same hardening ``validate_request_context`` has)."""
    b, field, kind = cell
    for tid, make, refused in HOSTILE:
        value: Any = [_Says(make())] if kind == "texts" else _Says(make())
        parsed = b.wrap({**b.base, field: value})
        client = _stub_parse(monkeypatch, parsed)
        if refused:
            with pytest.raises(LLMParseError) as refusal:
                b.call(client)
            assert "cannot be written as UTF-8" in str(refusal.value), tid
        else:
            b.call(client)


# --- the pattern, the writers ------------------------------------------------------------------


def test_the_pattern_is_exactly_the_code_points_utf8_cannot_encode() -> None:
    """Every code point of Unicode, once, against ``str.encode``: the pattern the builders scan
    with is not an approximation of what a writer refuses."""
    pattern = da_client._LONE_SURROGATE
    for cp in range(0x110000):
        c = chr(cp)
        try:
            c.encode("utf-8")
            writable = True
        except UnicodeEncodeError:
            writable = False
        assert (pattern.search(c) is None) == writable, hex(cp)


def test_the_helper_leaves_what_is_not_text_alone_and_names_a_text_among_what_is_not() -> None:
    """``_require_writable`` is given whatever a coercion returned: a score, ``None``, a list of
    objects (a group of checks). None of that is text, so none of it is searched; a list that mixes
    the two is searched for its texts, and the one it finds is named by its own position in the
    list (not its position among the texts)."""
    check = da_client._require_writable
    for value in (0.5, 7, None, [], [1, None, {"a": 1}]):
        assert check("w", "f", value) is None, value
    with pytest.raises(LLMParseError) as refusal:
        check("w", "f", [1, None, "a" + chr(0xD800)])
    assert str(refusal.value) == (
        "w: 'f' entry 2 cannot be written as UTF-8: "
        "the character at index 1 (U+D800) is a lone surrogate"
    )


class _Holder(BaseModel):
    t: str


def _pydantic_refuses(text: str) -> bool:
    try:
        _Holder(t=text).model_dump_json()
    except Exception:  # noqa: BLE001 - the class is whatever the writer raises
        return True
    return False


def _msgpack_refuses(text: str) -> bool:
    try:
        JsonPlusSerializer().dumps_typed({"t": text})
    except Exception:  # noqa: BLE001
        return True
    return False


#: The surrogate block with a margin either side, and controls on each side of it.
WRITER_CODE_POINTS = [
    *range(0xD7F0, 0xE010),
    0x0,
    0x41,
    0xFFFD,
    0xFFFE,
    0xFFFF,
    0x10000,
    0x1F600,
    0x10FFFF,
]


@pytest.mark.parametrize(
    "writer", [_pydantic_refuses, _msgpack_refuses], ids=["pydantic", "msgpack"]
)
def test_the_builder_refuses_exactly_what_the_installed_writer_refuses(
    monkeypatch: pytest.MonkeyPatch, writer: Callable[[str], bool]
) -> None:
    """The check is faithful to the writers it protects, measured on the installed ones and not
    written down. A writer that does not refuse a lone surrogate here (an older ``ormsgpack``
    drops it) has nothing to be faithful to, and its test is skipped on that premise, as
    Session 318's were; pydantic's must refuse."""
    if not writer("a\ud800b"):
        assert writer is not _pydantic_refuses, "pydantic stopped refusing a lone surrogate"
        pytest.skip("the installed serializer does not refuse a lone surrogate")
    b = BY_NAME["generate_datasheet"]
    for cp in WRITER_CODE_POINTS:
        for form in ("{c}", "a{c}b"):
            text = form.format(c=chr(cp))
            client = _stub_parse(monkeypatch, b.wrap({**b.base, "uses": text}))
            try:
                b.call(client)
                builder_refuses = False
            except LLMParseError:
                builder_refuses = True
            assert builder_refuses == writer(text), (hex(cp), form)


# --- a seeded differential against the old builders ---------------------------------------------

_WRAPPERS: list[Callable[[str], Any]] = [
    lambda t: t,
    lambda t: [t],
    lambda t: [t, "z"],
    lambda t: ["a", t],
    lambda t: {t: 1},
    lambda t: [[t]],
]


def _structure(b: Builder, rng: random.Random) -> tuple[Any, dict[str, str]]:
    """A reply structure for ``b`` with, in each field, a good value, a shape from ``SHAPES`` or a
    token to be replaced by a table text, and the token's replacement."""
    element: dict[str, Any] = dict(b.base)
    swaps: dict[str, str] = {}
    for field in b.base:
        pick = rng.random()
        if pick < 0.3:
            token = f"@@{field}@@"
            swaps[token] = rng.choice(ESCAPED)[1]
            element[field] = rng.choice(_WRAPPERS)(token)
        elif pick < 0.45:
            element[field] = copy.deepcopy(rng.choice(SHAPES)[1])
    return b.wrap(element), swaps


def _texts_in(value: Any) -> list[str]:
    """Every text of an old builder's result, by walking it."""
    if isinstance(value, str):
        return [value]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return [t for f in dataclasses.fields(value) for t in _texts_in(getattr(value, f.name))]
    if isinstance(value, BaseModel):  # the datasheet is a pydantic model, not a dataclass
        return _texts_in(value.model_dump())
    if isinstance(value, dict):
        return [t for v in value.values() for t in _texts_in(v)]
    if isinstance(value, list | tuple):
        return [t for v in value for t in _texts_in(v)]
    return []


@pytest.mark.parametrize("seed", [3251, 3252])
def test_the_new_builders_agree_with_the_old_ones_except_for_text_utf8_cannot_write(
    seed: int,
) -> None:
    """Generated replies, each judged against the old builder and an oracle that walks what the old
    builder built: a reply the old builder built refuses iff a text it copied is unwritable and
    otherwise builds the same; a reply it refused is refused. The expectation never comes from the
    generator (an adjacent pair would then be expected to refuse)."""
    rng = random.Random(seed)
    refused_for_text = built_same = old_refused = 0
    for b in (BY_NAME[n] for n in CHECKED):
        for _ in range(300):
            structure, swaps = _structure(b, rng)
            dumped = json.dumps(structure)
            for token, content in swaps.items():
                dumped = dumped.replace(token, content)
            parsed = json.loads(dumped)
            try:
                built = b.old(parsed)
            except Exception:  # noqa: BLE001 - any class: the old builders' refusals
                built = None
            new = _new_outcome(b, dumped)
            if built is None:
                assert new[0] == "refused", (b.name, dumped)
                old_refused += 1
            elif any(_unwritable(t) for t in _texts_in(built)):
                assert new[0] == "refused" and type(new[1]) is LLMParseError, (b.name, dumped)
                assert "cannot be written as UTF-8" in str(new[1])
                refused_for_text += 1
            else:
                assert new == ("built", repr(built)), (b.name, dumped)
                built_same += 1
    # Floors: a generator that stopped producing one of the three kinds exercises nothing.
    # Measured at Session 325 for these two seeds: (253, 1160, 87) and (279, 1135, 86).
    assert refused_for_text >= 200 and built_same >= 1000 and old_refused >= 60, (
        refused_for_text,
        built_same,
        old_refused,
    )


# --- long texts ---------------------------------------------------------------------------------


@pytest.mark.parametrize("where", ["start", "middle", "end"])
def test_a_surrogate_anywhere_in_a_million_characters_is_found_in_linear_time(
    monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    """The whole text is judged: no prefix, no length cap, no fast path, and a scan that is not
    quadratic. The deadline turns one that is into a red test here and not a hung run."""
    n = 1_000_000
    at = {"start": 0, "middle": n // 2, "end": n - 1}[where]
    text = "x" * at + "\ud800" + "x" * (n - at - 1)
    b = BY_NAME["generate_datasheet"]
    client = _stub_parse(monkeypatch, b.wrap({**b.base, "uses": text}))
    with _deadline(20), pytest.raises(LLMParseError) as refusal:
        b.call(client)
    assert str(refusal.value) == _message(b, "uses", "str", text)
    assert f"index {at} " in str(refusal.value)


# --- DataAgent.run and run_pipeline, through the real SDK over a mock transport -----------------

STAGE_ORDER = ["primary", "qc", "baseline", "summary", "sheet"]
STAGE_OF = {
    "generate_primary_queries": "primary",
    "generate_quality_checks": "qc",
    "generate_baseline_query": "baseline",
    "summarize": "summary",
    "generate_datasheet": "sheet",
}
#: What each builder's system prompt says that no other's does.
STAGE_KEYS = {
    "primary": "return one or more primary SQL queries",
    "qc": "write quality-check SQL",
    "baseline": "Given a baseline",
    "summary": "writing a concise summary",
    "sheet": "Datasheets for Datasets",
}
E2E_REQUEST = REQ.model_copy(
    update={
        "baseline_metric_name": "m",
        "baseline_metric_definition": "d",
        "baseline_measurement_window": "w",
    }
)


def _good_replies() -> dict[str, str]:
    return {
        "primary": json.dumps([PRIMARY]),
        "qc": json.dumps([[QC]]),
        "baseline": json.dumps(BASELINE),
        "summary": json.dumps(SUMMARY),
        "sheet": json.dumps(SHEET),
    }


class _Wire:
    """The real ``anthropic`` SDK over an ``httpx`` mock transport. A reply is chosen by the stage
    the request's system prompt names, so a reply is never answered to the wrong builder, and the
    SDK really encodes the request: a lone surrogate in a prompt is an error it raises."""

    def __init__(self, replies: dict[str, Any]) -> None:
        self.replies = replies  # a stage's reply, or a list of them: one per call
        self.stages: list[str] = []
        self.errors: list[str] = []

    def _handle(self, request: httpx.Request) -> httpx.Response:
        system = json.loads(request.content).get("system", "")
        hits = [s for s, key in STAGE_KEYS.items() if key in system]
        if len(hits) != 1:
            self.errors.append(f"system prompt matched {hits}: {system[:60]!r}")
            return httpx.Response(500, json={"error": "unrouted"})
        self.stages.append(hits[0])
        message = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "m",
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
            "content": [{"type": "text", "text": self._next(hits[0])}],
        }
        return httpx.Response(200, json=message)

    def _next(self, stage: str) -> str:
        reply = self.replies[stage]
        return reply.pop(0) if isinstance(reply, list) else reply

    def client(self) -> AnthropicLLMClient:
        sdk = anthropic.Anthropic(
            api_key="k",
            http_client=httpx.Client(transport=httpx.MockTransport(self._handle)),
            max_retries=0,
        )
        return AnthropicLLMClient(client=sdk)


def _run(replies: dict[str, Any]) -> tuple[Any, _Wire]:
    wire = _Wire(replies)
    return DataAgent(wire.client(), db=None).run(E2E_REQUEST), wire


def test_the_control_reaches_complete_through_every_stage_and_every_writer_takes_it() -> None:
    report, wire = _run(_good_replies())
    assert report.status == "COMPLETE"
    assert wire.stages == STAGE_ORDER and wire.errors == []
    assert report.baseline_snapshot is not None
    assert report.baseline_snapshot.query_execution_status != "FAILED"
    report.model_dump_json()


@pytest.mark.parametrize("cell", CELLS, ids=_cell_id)
def test_a_surrogate_in_a_reply_ends_the_run_or_the_baseline_and_never_reaches_a_writer(
    cell: tuple[Builder, str, str],
) -> None:
    """Every field, through the real SDK. The refusing builder stops the run before the next prompt
    is built (without it the surrogate reached the next stage's prompt, where the SDK refused it
    as a bare ``UnicodeEncodeError`` for some fields and said nothing for the rest), and the report
    is one every writer takes. The baseline is the exception by design (Session 88): its failure
    is a snapshot's, and the run goes on."""
    b, field, kind = cell
    stage = STAGE_OF[b.name]
    replies = _good_replies()
    replies[stage] = _reply(b, field, kind, r"x\ud800y")
    report, wire = _run(replies)
    assert wire.errors == []
    report.model_dump_json()  # a writer takes it, whatever the status
    if stage == "baseline":
        assert report.status == "COMPLETE"
        assert wire.stages == STAGE_ORDER
        snapshot = report.baseline_snapshot
        assert snapshot is not None and snapshot.query_execution_status == "FAILED"
        assert snapshot.caveats == ["LLM baseline-query generation failed: LLMParseError"]
    else:
        assert report.status == "EXECUTION_FAILED"
        assert report.summary == "Data Agent run failed: graph crashed: LLMParseError"
        assert wire.stages == STAGE_ORDER[: STAGE_ORDER.index(stage) + 1]


def test_a_valid_statement_with_the_surrogate_in_a_string_literal_is_refused_too() -> None:
    """The SQL check does not catch it: this statement parses, so the run used to go on."""
    primary = BY_NAME["generate_primary_queries"]
    replies = _good_replies()
    replies["primary"] = _reply(primary, "sql", "str", "SELECT 'x\\ud800y' AS a")
    report, wire = _run(replies)
    assert report.status == "EXECUTION_FAILED"
    assert report.summary == "Data Agent run failed: graph crashed: LLMParseError"
    assert wire.stages == ["primary"]


def test_a_surrogate_in_a_reply_the_sql_check_would_discard_still_refuses_the_run() -> None:
    """The refusal is per reply and comes before the SQL check. A first reply with invalid SQL is
    discarded and asked for again (the control); the same reply with a lone surrogate in another
    text fails the run after one prompt, as the same reply with a wrong shape in that text did
    before this change. The refused text would not have reached a writer: this is the price of
    refusing at the builder (a review measured it; ``BACKLOG.md`` records it)."""
    bad_sql = {**PRIMARY, "sql": "not sql at all"}
    retry = ["primary", "primary", "qc", "baseline", "summary", "sheet"]
    replies = _good_replies()
    replies["primary"] = [json.dumps([bad_sql]), json.dumps([PRIMARY])]
    report, wire = _run(replies)
    assert report.status == "COMPLETE" and wire.stages == retry and wire.errors == []
    failed = "Data Agent run failed: graph crashed: LLMParseError"
    for what, extra in [
        ("lone surrogate", {"purpose": "p" + chr(0xD800)}),
        ("wrong shape", {"inventory_entries_used": None}),
    ]:
        replies["primary"] = [json.dumps([{**bad_sql, **extra}]), json.dumps([PRIMARY])]
        report, wire = _run(replies)
        assert report.status == "EXECUTION_FAILED", what
        assert report.summary == failed, what
        assert wire.stages == ["primary"], what


def _pipeline(tmp_path: Path, replies: dict[str, Any], run_id: str) -> tuple[Any, CheckpointStore]:
    wire = _Wire(replies)
    config = _make_config(tmp_path, run_id=run_id)
    site = WebsiteAgent(FakeRepoClient(), ci_platform="github")
    result = run_pipeline(
        config,
        intake_runner=_load_intake,
        data_runner=DataAgent(wire.client(), db=None).run,
        website_runner=site.run,
    )
    assert wire.errors == []
    return result, CheckpointStore(config.checkpoint_dir)


def test_the_pipeline_control_completes(tmp_path: Path) -> None:
    result, store = _pipeline(tmp_path, _good_replies(), "run_control")
    assert result.status == "COMPLETE"
    assert store.has("run_control", "DataReport")


def test_the_pipeline_halts_at_the_data_stage_with_the_failed_report_on_disk(
    tmp_path: Path,
) -> None:
    """Before: ``run_pipeline`` raised ``PydanticSerializationError`` out of itself after the data
    stage, and the data report was on no disk. Now the stage fails like any bad reply: the
    pipeline halts ``FAILED_AT_DATA`` with the failed report saved and loadable."""
    summary = BY_NAME["summarize"]
    replies = _good_replies()
    replies["summary"] = _reply(summary, "summary", "str", r"tail \ud800")
    result, store = _pipeline(tmp_path, replies, "run_surrogate")
    assert result.status == "FAILED_AT_DATA"
    assert result.failure_reason == "data_status=EXECUTION_FAILED"
    assert store.has("run_surrogate", "DataReport")
    saved: Any = store.load_payload("run_surrogate", "DataReport")
    assert saved.status == "EXECUTION_FAILED"
    assert not store.has("run_surrogate", "RepoTarget")
    assert not store.has_result("run_surrogate", "RepoProjectResult")


def test_a_surrogate_in_the_baseline_reply_costs_the_snapshot_and_not_the_run(
    tmp_path: Path,
) -> None:
    baseline = BY_NAME["generate_baseline_query"]
    replies = _good_replies()
    replies["baseline"] = _reply(baseline, "metric_name", "str", r"m \ud800")
    result, store = _pipeline(tmp_path, replies, "run_baseline")
    assert result.status == "COMPLETE"
    report: Any = store.load_payload("run_baseline", "DataReport")
    assert report.baseline_snapshot.query_execution_status == "FAILED"


# --- the ranking builder is left as it was ------------------------------------------------------


@pytest.mark.parametrize("field", ["fully_qualified_name", "relevance_reason"])
def test_the_ranking_builder_still_accepts_a_surrogate_as_it_did(field: str) -> None:
    """Its consumer decides (``discovery._ranked``): a surrogate in the reason of a row that names
    an entry fails the ranking there, and a row that names none is ignored (Session 264). A
    refusal here would also make the second of those a failure, so it stays accepted."""
    rank = BY_NAME["rank_candidate_tables"]
    for tid, content, _refused in ESCAPED:
        reply = _reply(rank, field, "str", content)
        old, new = _old_outcome(rank, reply), _new_outcome(rank, reply)
        assert old[0] == "built", tid
        assert new == old, tid
