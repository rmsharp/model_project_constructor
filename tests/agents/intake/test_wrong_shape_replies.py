"""A reply whose field has the wrong shape ends the run with the intake's own error.

``BACKLOG.md`` (the Larkspur item, "Found by Sessions 317 and 318, not ruled") filed it: a model's
reply of the wrong shape (``"model_solution": "text"``, ``null``, a number, a list of non-text)
used to leave ``_build_draft`` and ``_build_governance`` as a bare ``TypeError`` or ``ValueError``,
1,684 of the 1,690 crashes Session 318's differential left. Nothing in the intake graph catches
either, and an eval sweep, which retries and then scores or excludes an ``IntakeLLMError`` and lets
anything else abort the run, aborted a run that may be hours in. The same shape in a YAML fixture
ended the same way, from the fixture client's twin of the builders. **What changes is the class of
the error, and so what a consumer that tells the classes apart does with it** (the sweeps; the
pipeline script saves ``interview_aborted: IntakeLLMError`` where it saved ``ValueError``). What
does not change: the web UI still answers HTTP 500 and reads ``not_started``, and the CLI still
prints a traceback, for a failed node of any kind (``BACKLOG.md`` files both).

The rule is one, in two places (``anthropic_client`` for a live reply and ``fixture`` for a canned
one): **each coercion of one field of a reply goes through** ``protocol.coerce_field``, which turns
what the coercion raises (``TypeError``, ``ValueError``, and ``RecursionError``, which Python 3.14
raises for ``str()`` of a value nested past about 70,000 levels while its ``json.loads`` still reads
to about 116,000; both figures move by tens of levels with the depth of the stack they are asked
from) into ``IntakeLLMError`` naming the reply's part and the field.

**What these tests hold, and what they leave alone on purpose.** The fix must not change what is
accepted. Both builders coerce leniently (``dict([["a", "b"]])`` is ``{"a": "b"}``; ``list("ab")``
is two letters; ``bool("false")`` is true), and the eval sweeps' verdicts were measured through
that leniency; narrowing it would change the instrument, not fix a crash. So the differential here
is against the coercions as they stood, written out in ``OLD_LIVE`` and ``OLD_FIXTURE`` below: for
every field, every shape and every client, a shape the old coercion refused must now be an
``IntakeLLMError`` and a shape it accepted must build exactly what it built, and a key the reply
lacks is refused or defaulted as it was. The lenient acceptances are filed in ``BACKLOG.md``;
nothing here endorses them.

Layers: the premise (the old coercions do refuse, and exactly in the five fields the item names),
the grid (every field, shape and client; the result types' fields cannot outgrow it), the message
and the chain, the deep values, the real graph with the real live client over a faked SDK and with
a fixture, and two consumers of the error (the governance sweep and the pipeline script).
"""

from __future__ import annotations

import copy
import dataclasses
import json
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

from model_project_constructor.agents.intake import FixtureLLMClient
from model_project_constructor.agents.intake.anthropic_client import (
    AnthropicLLMClient,
    _build_draft,
    _build_governance,
)
from model_project_constructor.agents.intake.fixture import _build_draft as _fixture_draft
from model_project_constructor.agents.intake.fixture import _build_governance as _fixture_gov
from model_project_constructor.agents.intake.fixture import (
    load_fixture,
)
from model_project_constructor.agents.intake.protocol import (
    DraftReportResult,
    GovernanceClassification,
    IntakeLLMError,
    NextQuestionResult,
    coerce_field,
)
from tests.agents.intake.test_anthropic_client import _ctx, _draft_payload, _gov_payload
from tests.agents.intake.test_checkpoint_int import GOOD_DRAFT, QUESTION_REPLY, _live_agent

# --- the coercions as they stood, and the shapes -------------------------------------------


def _texts(v: Any) -> list[str]:
    return [str(x) for x in v or []]


def _list(v: Any) -> list[Any]:
    return list(v or [])


def _object(v: Any) -> dict[Any, Any]:
    return dict(v or {})


#: What the live builders did with each field before this change: the reference the differential
#: holds the new code to. ``str`` and ``bool`` cannot raise on a JSON value (apart from the
#: ``RecursionError`` the deep-text tests hold); the three objects and the two lists can.
OLD_LIVE: dict[str, Callable[[Any], Any]] = {
    "business_problem": str,
    "proposed_solution": str,
    "model_solution": dict,
    "estimated_value": dict,
    "missing_fields": _texts,
    "value_measurement_plan": _object,
    "cycle_time": str,
    "cycle_time_rationale": str,
    "risk_tier": str,
    "risk_tier_rationale": str,
    "regulatory_frameworks": _texts,
    "affects_consumers": bool,
    "uses_protected_attributes": bool,
    "question": str,
    "believe_enough_info": bool,
}

#: The fixture client's twins: a text is stored as it came, a list is ``list(...)``.
OLD_FIXTURE: dict[str, Callable[[Any], Any]] = {
    **OLD_LIVE,
    "business_problem": lambda v: v,
    "proposed_solution": lambda v: v,
    "missing_fields": _list,
    "cycle_time": lambda v: v,
    "cycle_time_rationale": lambda v: v,
    "risk_tier": lambda v: v,
    "risk_tier_rationale": lambda v: v,
    "regulatory_frameworks": _list,
}

#: The fields whose old coercion can refuse a JSON value.
CAN_REFUSE = (
    "model_solution",
    "estimated_value",
    "missing_fields",
    "value_measurement_plan",
    "regulatory_frameworks",
)

#: A JSON value of each kind a model can write, and the shapes that sit close to what a field
#: takes (a pair, a list of one-letter texts, a triple, an empty object). Nesting is moderate on
#: purpose: the deep cases have their own tests, and a deep value compares recursively.
SHAPES: list[tuple[str, Any]] = [
    ("text", "text"),
    ("empty-text", ""),
    ("null", None),
    ("zero", 0),
    ("int", 5),
    ("float", 2.5),
    ("true", True),
    ("false", False),
    ("empty-list", []),
    ("list-of-text", ["a"]),
    ("list-of-two-letters", ["ab"]),
    ("list-of-int", [1]),
    ("list-of-null", [None]),
    ("list-of-object", [{"a": 1}]),
    ("list-of-pair", [["a", "b"]]),
    ("list-of-number-pair", [[1, 2]]),  # a dict with a NUMBER for a key: JSON objects have none
    ("list-of-triple", [["a", "b", "c"]]),
    ("empty-object", {}),
    ("object", {"a": 1}),
    ("object-nested", {"a": {"b": [1, 2]}}),
    ("text-false", "false"),
    ("text-no", "no"),
    ("text-padded", "  x  "),
    ("list-with-empty-text", ["", "x"]),
    ("list-of-six", ["a", "b", "c", "d", "e", "f"]),
    ("nested-50", json.loads("[" * 50 + "]" * 50)),
    ("nested-200", json.loads("[" * 200 + "]" * 200)),
]


def _outcome(make: Callable[[Any], Any], value: Any) -> tuple[str, Any]:
    try:
        return ("built", make(value))
    except (TypeError, ValueError, RecursionError) as exc:
        return ("refused", type(exc).__name__)


def _refusals(make: Callable[[Any], Any]) -> set[Any]:
    """The classes the old coercion raised over the shapes (what it built is not collected)."""
    return {outcome[1] for _, value in SHAPES if (outcome := _outcome(make, value))[0] == "refused"}


def test_the_premise_exactly_the_five_fields_the_item_names_can_be_refused() -> None:
    """If this fails the grid below is exercising nothing, or the wrong fields."""
    for table in (OLD_LIVE, OLD_FIXTURE):
        refusing = {field for field, make in table.items() if _refusals(make)}
        assert refusing == set(CAN_REFUSE), refusing
        for field in ("model_solution", "estimated_value", "value_measurement_plan"):
            assert _refusals(table[field]) == {"TypeError", "ValueError"}, field
        for field in ("missing_fields", "regulatory_frameworks"):
            assert _refusals(table[field]) == {"TypeError"}, field


# --- the clients, each call with the payload that carries one field ---------------------------


@dataclass(frozen=True)
class Call:
    client: str  # "live" or "fixture"
    name: str  # the IntakeLLMClient method
    fields: tuple[str, ...]
    payload: Callable[[], dict[str, Any]]
    #: Run the call with ``payload`` as the model's reply (live) or the fixture's canned part.
    run: Callable[[dict[str, Any]], Any]


def _sdk(replies: list[str]) -> Any:
    import types

    from anthropic.types import TextBlock

    def create(**_kwargs: Any) -> Any:
        return types.SimpleNamespace(
            content=[TextBlock(text=replies.pop(0), type="text")], stop_reason=None
        )

    return types.SimpleNamespace(messages=types.SimpleNamespace(create=create))


def _live(payload: dict[str, Any]) -> AnthropicLLMClient:
    return AnthropicLLMClient(client=_sdk([json.dumps(payload)]))


def _fixture(**parts: Any) -> FixtureLLMClient:
    return FixtureLLMClient(
        {
            "qa_pairs": [{"question": "q", "answer": "a"}],
            "draft": _draft_payload(),
            "governance": _gov_payload(),
            **parts,
        }
    )


DRAFT_FIELDS = (
    "business_problem",
    "proposed_solution",
    "model_solution",
    "estimated_value",
    "missing_fields",
    "value_measurement_plan",
)
GOVERNANCE_FIELDS = (
    "cycle_time",
    "cycle_time_rationale",
    "risk_tier",
    "risk_tier_rationale",
    "regulatory_frameworks",
    "affects_consumers",
    "uses_protected_attributes",
)
QUESTION_FIELDS = ("question", "believe_enough_info")

CALLS = [
    Call(
        "live",
        "draft_report",
        DRAFT_FIELDS,
        _draft_payload,
        lambda p: _live(p).draft_report(_ctx()),
    ),
    Call(
        "live",
        "revise_report",
        DRAFT_FIELDS,
        _draft_payload,
        lambda p: _live(p).revise_report(GOOD_DRAFT, "feedback"),
    ),
    Call(
        "live",
        "classify_governance",
        GOVERNANCE_FIELDS,
        _gov_payload,
        lambda p: _live(p).classify_governance(GOOD_DRAFT),
    ),
    Call(
        "live",
        "next_question",
        QUESTION_FIELDS,
        lambda: {"question": "Q?", "believe_enough_info": False},
        lambda p: _live(p).next_question(_ctx()),
    ),
    Call(
        "fixture",
        "draft_report",
        DRAFT_FIELDS,
        _draft_payload,
        lambda p: _fixture(draft=p).draft_report(_ctx()),
    ),
    Call(
        "fixture",
        "revise_report",
        DRAFT_FIELDS,
        _draft_payload,
        lambda p: _fixture(revised_draft=p).revise_report(GOOD_DRAFT, "feedback"),
    ),
    Call(
        "fixture",
        "classify_governance",
        GOVERNANCE_FIELDS,
        _gov_payload,
        lambda p: _fixture(governance=p).classify_governance(GOOD_DRAFT),
    ),
]


#: The keys a reply may lack, with what the builder then uses; every other field is required and
#: its absence is the builder's own ``IntakeLLMError`` ("missing key" / "missing field").
OPTIONAL_DEFAULTS: dict[str, Any] = {
    "missing_fields": [],
    "value_measurement_plan": {},
    "regulatory_frameworks": [],
    "question": "",
    "believe_enough_info": False,
}


def test_the_grid_holds_every_field_of_the_result_types() -> None:
    """A field added to a result type must be added to the lists above and to both ``OLD`` tables,
    or this goes red: the differential cannot hold a field it does not list."""
    for cls, listed in (
        (DraftReportResult, DRAFT_FIELDS),
        (GovernanceClassification, GOVERNANCE_FIELDS),
        (NextQuestionResult, QUESTION_FIELDS),
    ):
        assert {f.name for f in dataclasses.fields(cls)} == set(listed), cls.__name__
    everything = {*DRAFT_FIELDS, *GOVERNANCE_FIELDS, *QUESTION_FIELDS}
    assert set(OLD_LIVE) == everything
    assert set(OLD_FIXTURE) == everything
    assert set(OPTIONAL_DEFAULTS) <= everything


def _id(call: Call) -> str:
    return f"{call.client}-{call.name}"


def _grid() -> list[Any]:
    return [pytest.param(call, id=_id(call)) for call in CALLS]


@pytest.mark.parametrize("call", _grid())
def test_every_field_of_every_shape_is_built_as_it_was_or_refused_by_the_intake_error(
    call: Call,
) -> None:
    """The differential. For each field and shape: the old coercion refused it, and the call now
    raises exactly ``IntakeLLMError``; or it built a value, and the call builds that same value."""
    table = OLD_LIVE if call.client == "live" else OLD_FIXTURE
    wrong: list[str] = []
    refused = 0
    for field in call.fields:
        for shape_id, value in SHAPES:
            payload = {**call.payload(), field: copy.deepcopy(value)}
            kind, old = _outcome(table[field], copy.deepcopy(value))
            try:
                result = call.run(payload)
            except IntakeLLMError as exc:
                got: tuple[str, Any] = ("IntakeLLMError", type(exc))
            except BaseException as exc:  # noqa: BLE001 - the class is what is reported
                got = ("bare", type(exc).__name__)
            else:
                got = ("built", getattr(result, field))
            if kind == "refused":
                refused += 1
                ok = got == ("IntakeLLMError", IntakeLLMError)
            else:
                ok = got == ("built", old)
            if not ok:
                wrong.append(f"{field}/{shape_id}: expected {kind} ({old!r}), got {got!r}")
    assert not wrong, "\n".join(wrong)
    if any(f in CAN_REFUSE for f in call.fields):
        assert refused, "the grid refused nothing: it is not exercising the fix"


@pytest.mark.parametrize("call", _grid())
def test_a_key_the_reply_lacks_is_refused_or_defaulted_as_it_was(call: Call) -> None:
    """Held beside the shapes because the change rewrote these very lines: swapping one
    ``parsed["x"]`` for ``parsed.get("x")`` would change a refusal into an accepted default."""
    wrong: list[str] = []
    for field in call.fields:
        payload = call.payload()
        del payload[field]
        try:
            result = call.run(payload)
        except IntakeLLMError as exc:
            got: tuple[str, Any] = ("IntakeLLMError", str(exc))
        except BaseException as exc:  # noqa: BLE001 - the class is what is reported
            got = ("bare", type(exc).__name__)
        else:
            got = ("built", getattr(result, field))
        if field in OPTIONAL_DEFAULTS:
            ok = got == ("built", OPTIONAL_DEFAULTS[field])
        else:
            ok = got[0] == "IntakeLLMError" and f"'{field}'" in got[1] and "missing" in got[1]
        if not ok:
            wrong.append(f"{field}: {got!r}")
    assert not wrong, "\n".join(wrong)


# --- the message and the chain -----------------------------------------------------------------

#: Shaped like a key, with no word in it that the source of this module or the library could spell.
SECRET = "sk-ant-api03-Zq8Lm2Xv9Rt4Yb7Nc1Hd"

#: (the part of the reply, how the builder is called, the prefix the message starts with)
BUILDERS = [
    pytest.param(_build_draft, _draft_payload, "draft_report", id="live-draft"),
    pytest.param(_build_governance, _gov_payload, "classify_governance", id="live-governance"),
    pytest.param(_fixture_draft, _draft_payload, "Fixture draft", id="fixture-draft"),
    pytest.param(_fixture_gov, _gov_payload, "Fixture governance", id="fixture-governance"),
]


@pytest.mark.parametrize("build, payload, where", BUILDERS)
def test_the_error_names_the_part_and_the_field_and_the_class_it_found(
    build: Callable[[dict[str, Any]], Any], payload: Callable[[], dict[str, Any]], where: str
) -> None:
    fields = [f for f in CAN_REFUSE if f in payload()]
    assert fields
    for field in fields:
        bad = 7
        with pytest.raises(IntakeLLMError) as refusal:
            build({**payload(), field: bad})
        message = str(refusal.value)
        assert type(refusal.value) is IntakeLLMError
        assert message.startswith(f"{where}: {field!r} has the wrong shape"), message
        assert "got int" in message, message
        assert isinstance(refusal.value.__cause__, (TypeError, ValueError))


class _Bomb:
    """A value whose iteration raises with a token in the text, standing for a reply a gateway
    echoed a key into. Every coercion of every field that can refuse iterates it."""

    def __iter__(self) -> Any:
        raise TypeError(SECRET)


@pytest.mark.parametrize("build, payload, where", BUILDERS)
def test_the_message_never_carries_what_the_coercion_said(
    build: Callable[[dict[str, Any]], Any], payload: Callable[[], dict[str, Any]], where: str
) -> None:
    """Held for every builder and every field that can refuse, the governance ones included. The
    chain's own text is the coercion's (here the token; for what ``dict()`` and iteration raise on
    a JSON value it is a length or a type, which the next test holds)."""
    fields = [f for f in CAN_REFUSE if f in payload()]
    assert fields
    for field in fields:
        with pytest.raises(IntakeLLMError) as refusal:
            build({**payload(), field: _Bomb()})
        assert (
            str(refusal.value) == f"{where}: {field!r} has the wrong shape: got _Bomb (TypeError)"
        )
        assert SECRET not in str(refusal.value)


#: What a reply that quotes a key can put where an object belongs: the old coercion refuses each
#: and says only a position or a length.
QUOTING = (SECRET, [SECRET], [SECRET, 1], [[SECRET, SECRET, SECRET]], [{"k": SECRET}])


def test_nothing_of_a_refused_json_value_is_printed_by_the_message_or_the_builtin_chain() -> None:
    """No six-character piece of the token appears in the message or the printed chain, so a
    credential cut at any point is not there either (the object fields are the ones a JSON value
    can refuse while holding text; the list fields refuse only a number or a bool)."""
    pieces = {SECRET[i : i + 6] for i in range(len(SECRET) - 5)}
    refused = 0
    for build, payload in (
        (_build_draft, _draft_payload),
        (_fixture_draft, _draft_payload),
    ):
        for field in ("model_solution", "estimated_value", "value_measurement_plan"):
            for bad in QUOTING:
                try:
                    build({**payload(), field: bad})
                except IntakeLLMError as exc:
                    refused += 1
                    shown = "".join(traceback.format_exception(exc))
                    leaked = [p for p in pieces if p in shown]
                    assert not leaked, (field, bad, leaked)
    assert refused >= 20, "the shapes stopped being refused: the check is not exercising anything"


def test_the_helper_alone_refuses_the_three_classes_and_passes_everything_else_through() -> None:
    def boom(cls: type[BaseException]) -> Callable[[Any], Any]:
        def make(_value: Any) -> Any:
            raise cls("detail that must not be printed: " + SECRET)

        return make

    for cls in (TypeError, ValueError, RecursionError):
        with pytest.raises(IntakeLLMError) as refusal:
            coerce_field("where", "field", boom(cls), "v")
        assert str(refusal.value) == f"where: 'field' has the wrong shape: got str ({cls.__name__})"
        assert refusal.value.__cause__.__class__ is cls
    # Anything that is not a coercion failure is not this helper's to translate.
    for cls in (
        KeyError,
        AttributeError,
        KeyboardInterrupt,
        MemoryError,
        RuntimeError,  # the parent of RecursionError, which is translated
        IndexError,
        OverflowError,
        ArithmeticError,
        OSError,
        AssertionError,
        NotImplementedError,
    ):
        with pytest.raises(cls):
            coerce_field("where", "field", boom(cls), "v")
    assert coerce_field("where", "field", dict, [["a", "b"]]) == {"a": "b"}


# --- deep values: the RecursionError that Python 3.14 raises ---------------------------------


def _deep(depth: int) -> Any:
    """``depth`` lists inside one another, built in a loop so building it cannot recurse."""
    value: Any = []
    for _ in range(depth):
        value = [value]
    return value


def _str_fails(depth: int) -> bool:
    try:
        str(_deep(depth))
    except RecursionError:
        return True
    return False


def _parser_fails(depth: int) -> bool:
    try:
        json.loads("[" * depth + "]" * depth)
    except RecursionError:
        return True
    return False


def _bracket(
    fails: Callable[[int], bool], lo: int = 500, hi: int = 200_000, resolution: int = 2_000
) -> tuple[int, int] | None:
    """``(passes, fails)``: a depth at which ``fails`` is false and one at which it is true, at most
    ``resolution`` apart, found by bisection (both predicates grow with depth); ``None`` if even
    ``hi`` passes. Bisection, not doubling: a doubling probe puts 3.14's two limits (about 70,000
    and 116,000) in the same bucket, and the test that needs them apart was skipped there. The
    resolution is coarse because ``str()`` takes most of a second near its limit on 3.14."""
    if not fails(hi):
        return None
    while hi - lo > resolution:
        mid = (lo + hi) // 2
        if fails(mid):
            hi = mid
        else:
            lo = mid
    return lo, hi


#: Where ``json.loads`` first fails on this interpreter, as a ``(passes, fails)`` bracket measured
#: here (cheap: it fails at once). ``str()`` is not bracketed: near its limit on 3.14 one call takes
#: most of a second, so it is asked at two chosen depths only. Measured from one stack depth and
#: used from another, so a limit is good to tens of levels; the uses below keep a far wider margin.
PARSING = _bracket(_parser_fails)


def _where_str_fails(depth: int | None) -> int | None:
    """``depth`` if ``str()`` raises ``RecursionError`` for that nesting on this interpreter."""
    return depth if depth is not None and _str_fails(depth) else None


#: A depth the parser itself cannot read (a fifth past where it first fails), and ``str()`` cannot
#: print: for a value given to a builder directly. ``None`` if ``str()`` prints it.
TOO_DEEP = _where_str_fails(PARSING[1] * 12 // 10 if PARSING is not None else 250_000)

#: A depth the parser READS (a tenth short of where it first fails) and ``str()`` cannot print,
#: which is a reply the live client parses and then cannot coerce: Python 3.14 and later. ``None``
#: on an interpreter where ``str()`` prints everything the parser reads.
ROUTE_DEPTH = _where_str_fails(PARSING[0] * 9 // 10 if PARSING is not None else None)

needs_a_printing_limit = pytest.mark.skipif(
    TOO_DEEP is None, reason="str() prints the nesting json.loads refuses on this interpreter"
)


class _Unprintable:
    """A value ``str()`` cannot print, as a text nested past 70,000 levels is on Python 3.14: its
    ``__str__`` raises the ``RecursionError`` that nesting raises. Instant, and the same on every
    interpreter, so each field's coercion is held without paying for a real deep value."""

    def __str__(self) -> str:
        raise RecursionError("maximum recursion depth exceeded")


#: Every field a live builder coerces with ``str()`` or with a list of ``str()``, with the part of
#: the reply it is in and whether the value is the field itself or an entry of it.
UNPRINTABLE_FIELDS = [
    pytest.param("draft_report", "business_problem", False, id="draft-business_problem"),
    pytest.param("draft_report", "proposed_solution", False, id="draft-proposed_solution"),
    pytest.param("draft_report", "missing_fields", True, id="draft-missing_fields-entry"),
    pytest.param("classify_governance", "cycle_time", False, id="governance-cycle_time"),
    pytest.param("classify_governance", "cycle_time_rationale", False, id="governance-rationale"),
    pytest.param("classify_governance", "risk_tier", False, id="governance-risk_tier"),
    pytest.param(
        "classify_governance", "risk_tier_rationale", False, id="governance-tier-rationale"
    ),
    pytest.param(
        "classify_governance", "regulatory_frameworks", True, id="governance-frameworks-entry"
    ),
    pytest.param("next_question", "question", False, id="question"),
]

_PAYLOADS = {
    "draft_report": _draft_payload,
    "classify_governance": _gov_payload,
    "next_question": lambda: {"question": "Q?", "believe_enough_info": False},
}


def _stubbed_client(monkeypatch: pytest.MonkeyPatch, parsed: dict[str, Any]) -> AnthropicLLMClient:
    """The live client with the parser out of the way: ``parsed`` is what the JSON read as."""
    monkeypatch.setattr(AnthropicLLMClient, "_call_json", lambda self, system, user: parsed)
    return AnthropicLLMClient(client=_sdk([]))


def _call(client: AnthropicLLMClient, method: str) -> Any:
    return {
        "draft_report": lambda: client.draft_report(_ctx()),
        "classify_governance": lambda: client.classify_governance(GOOD_DRAFT),
        "next_question": lambda: client.next_question(_ctx()),
    }[method]()


@pytest.mark.parametrize("method, field, as_entry", UNPRINTABLE_FIELDS)
def test_a_value_str_cannot_print_is_refused_by_every_live_method(
    monkeypatch: pytest.MonkeyPatch, method: str, field: str, as_entry: bool
) -> None:
    """Every field that is coerced with ``str()``, directly or entry by entry, ends as the intake
    error with the ``RecursionError`` as its cause, on every interpreter."""
    value = _Unprintable()
    parsed = {**_PAYLOADS[method](), field: [value] if as_entry else value}
    client = _stubbed_client(monkeypatch, parsed)
    with pytest.raises(IntakeLLMError) as refusal:
        _call(client, method)
    assert type(refusal.value) is IntakeLLMError
    assert str(refusal.value).startswith(f"{method}: {field!r} has the wrong shape")
    assert str(refusal.value).endswith("(RecursionError)")
    assert isinstance(refusal.value.__cause__, RecursionError)
    if method == "draft_report":  # the revision builds its draft with the same builder
        with pytest.raises(IntakeLLMError):
            client.revise_report(GOOD_DRAFT, "feedback")


@needs_a_printing_limit
def test_a_text_nested_past_what_str_can_print_is_refused_by_the_live_builder() -> None:
    """The real thing, once: a text nested past the depth ``str()`` fails at on this interpreter."""
    assert TOO_DEEP is not None
    with pytest.raises(IntakeLLMError) as refusal:
        _build_draft({**_draft_payload(), "business_problem": _deep(TOO_DEEP)})
    assert str(refusal.value).startswith("draft_report: 'business_problem' has the wrong shape")
    assert isinstance(refusal.value.__cause__, RecursionError)


@pytest.mark.skipif(
    ROUTE_DEPTH is None,
    reason=f"on this interpreter json.loads first fails between {PARSING} levels and str() prints "
    "everything it reads, so a real reply never reaches str() too deep to print "
    "(_extract_json refuses it first); the unprintable-value tests hold the rest",
)
def test_a_live_reply_the_parser_reads_but_str_cannot_print_ends_as_the_intake_error() -> None:
    """Python 3.14 and later: ``json.loads`` reads nesting that ``str()`` cannot print, so the
    parsed reply is a value no coercion can take. Before the fix this was a bare ``RecursionError``
    out of the live client, on the interpreter CI runs."""
    assert ROUTE_DEPTH is not None
    deep = "[" * ROUTE_DEPTH + "]" * ROUTE_DEPTH
    reply = '{"question": ' + deep + ', "believe_enough_info": false}'
    client = AnthropicLLMClient(client=_sdk([reply]))
    with pytest.raises(IntakeLLMError) as refusal:
        client.next_question(_ctx())
    assert type(refusal.value) is IntakeLLMError
    assert isinstance(refusal.value.__cause__, RecursionError)


# --- the real graph ---------------------------------------------------------------------------


def _replies(path: Path, **parts: Any) -> list[str]:
    fixture = load_fixture(path)
    chosen = {
        "question": QUESTION_REPLY,
        "draft": json.dumps(fixture["draft"]),
        "governance": json.dumps(fixture["governance"]),
        **parts,
    }
    return [chosen["question"], chosen["draft"], chosen["governance"]]


def _run_live(replies: list[str], review: tuple[str, ...] = ("ACCEPT",)) -> Any:
    return _live_agent(replies).run_scripted(
        stakeholder_id="s",
        session_id="wrong-shape",
        interview_answers=["a"],
        review_responses=list(review),
    )


WRONG_DRAFT_FIELDS = [
    pytest.param("model_solution", "text", id="model_solution-text"),
    pytest.param("model_solution", None, id="model_solution-null"),
    pytest.param("estimated_value", 5, id="estimated_value-number"),
    pytest.param("value_measurement_plan", [1], id="value_measurement_plan-list-of-number"),
    pytest.param("missing_fields", 3, id="missing_fields-number"),
]


@pytest.mark.parametrize("field, value", WRONG_DRAFT_FIELDS)
def test_a_live_draft_of_the_wrong_shape_ends_the_run_with_the_intake_error(
    subrogation_fixture_path: Path, field: str, value: Any
) -> None:
    draft = {**load_fixture(subrogation_fixture_path)["draft"], field: value}
    with pytest.raises(IntakeLLMError) as refusal:
        _run_live(_replies(subrogation_fixture_path, draft=json.dumps(draft)))
    assert type(refusal.value) is IntakeLLMError
    assert str(refusal.value).startswith(f"draft_report: {field!r} has the wrong shape")


def test_a_live_governance_reply_of_the_wrong_shape_ends_the_run_with_the_intake_error(
    subrogation_fixture_path: Path,
) -> None:
    governance = {
        **load_fixture(subrogation_fixture_path)["governance"],
        "regulatory_frameworks": 4,
    }
    with pytest.raises(IntakeLLMError) as refusal:
        _run_live(_replies(subrogation_fixture_path, governance=json.dumps(governance)))
    assert type(refusal.value) is IntakeLLMError
    assert str(refusal.value).startswith("classify_governance: 'regulatory_frameworks' has")


def test_a_live_revised_draft_of_the_wrong_shape_is_refused_before_a_governance_call_is_paid_for(
    subrogation_fixture_path: Path,
) -> None:
    fixture = load_fixture(subrogation_fixture_path)
    revised = json.dumps({**fixture["draft"], "model_solution": "text"})
    gov = json.dumps(fixture["governance"])
    replies = [*_replies(subrogation_fixture_path), revised, gov, gov]
    with pytest.raises(IntakeLLMError) as refusal:
        _run_live(replies, review=("please revise", "ACCEPT"))
    assert str(refusal.value).startswith("draft_report: 'model_solution' has the wrong shape")
    assert replies == [gov, gov], "the governance call on the refused draft was made"


def test_a_fixture_draft_of_the_wrong_shape_ends_the_run_with_the_intake_error(
    subrogation_fixture_path: Path,
) -> None:
    from model_project_constructor.agents.intake import IntakeAgent

    fixture = copy.deepcopy(load_fixture(subrogation_fixture_path))
    fixture["draft"]["model_solution"] = "text"
    agent = IntakeAgent(llm=FixtureLLMClient(fixture))
    with pytest.raises(IntakeLLMError) as refusal:
        agent.run_scripted(
            stakeholder_id="s",
            session_id="fx",
            interview_answers=[p["answer"] for p in fixture["qa_pairs"]],
            review_responses=["ACCEPT"],
        )
    assert str(refusal.value).startswith("Fixture draft: 'model_solution' has the wrong shape")


def test_an_untouched_reply_still_completes(subrogation_fixture_path: Path) -> None:
    report = _run_live(_replies(subrogation_fixture_path))
    assert report.status in {"COMPLETE", "DRAFT_INCOMPLETE"}


# --- the consumers of the error ---------------------------------------------------------------


def test_the_governance_sweep_scores_a_wrong_shape_reply_as_a_miss_and_does_not_abort(
    subrogation_fixture_path: Path,
) -> None:
    """Before the fix the sweep let the bare ``TypeError`` propagate (``_TRANSIENT_ERRORS`` holds
    ``IntakeLLMError``, not it) and ended a run that may be hours in."""
    from tests.eval.eval_corpus import load_governance_cases
    from tests.eval.governance_sweep import sweep_governance_agreement

    cases = list(load_governance_cases())[:1]
    assert cases
    bad = json.dumps({**_gov_payload(), "regulatory_frameworks": 4})

    def classify(draft: DraftReportResult) -> GovernanceClassification:
        client = AnthropicLLMClient(client=_sdk([bad] * 8))
        return client.classify_governance(draft)

    result = sweep_governance_agreement(cases, classify, n_samples=2, max_transient_retries=1)
    assert result.seam_failures == 2
    assert result.excluded_transient == 0
    assert result.cycle_matches == [False, False]


def test_the_pipeline_script_turns_a_wrong_shape_fixture_into_a_failed_intake_report(
    subrogation_fixture_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib.util

    from model_project_constructor.agents.intake import factory

    fixture = copy.deepcopy(load_fixture(subrogation_fixture_path))
    fixture["draft"]["model_solution"] = "text"
    bad = tmp_path / "wrong-shape.yaml"
    bad.write_text(yaml.safe_dump(fixture))
    monkeypatch.setattr(factory, "make_llm_client", lambda *a, **k: FixtureLLMClient(fixture))

    script = Path(__file__).resolve().parents[3] / "scripts" / "run_pipeline.py"
    spec = importlib.util.spec_from_file_location("_s320_run_pipeline_under_test", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    runner = module.build_intake_runner(
        llm_mode="both", fixture_path=str(bad), model="m", provider="anthropic"
    )
    report = runner()
    assert report.status == "DRAFT_INCOMPLETE"
    assert report.missing_fields == ["interview_aborted: IntakeLLMError"]
