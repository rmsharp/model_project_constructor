"""The intake graph refuses what its checkpoint serializer refuses besides an integer.

Session 317 bounded one thing a model's reply can carry that the graph's checkpoint cannot: an
integer past 64 bits (``test_checkpoint_int.py``). It left three more that end the run in an error
that is not the intake's own (``BACKLOG.md``, the Larkspur item, "Found by Session 317, not ruled";
measured on the unfixed tree by Session 318 with the fixture client, which stores what a fixture
says as it is, and with the real live client over a faked SDK):

* a **lone surrogate** in any string, a value or a dict key (a JSON escape such as ``"\\ud800"``
  that is not half of a pair): the serializer raises ``TypeError: string contains surrogates``;
* **nesting** past about 250 levels: ``TypeError: Recursion limit reached``;
* in a *live* reply only, an **integer of more than 4,300 digits** (``json.loads`` raises a plain
  ``ValueError``, which is not a ``JSONDecodeError``, so the parser's own error is never raised) and
  nesting past what ``json.loads`` itself reads (a ``RecursionError``).

Each of the last two is one rule, in two places. ``_extract_json`` (both copies, the intake
agent's and the data agent's, which a parity guard holds together) turns what ``json.loads`` cannot
read into the stage's own parse error. ``_store`` asks the checkpoint serializer itself, with the
delta placed as the checkpoint holds it, rather than listing what it refuses: a list is how Sessions
315 to 317 each missed a place. These tests therefore do not hard-code where the serializer's
limits are: the differential layer measures them on the graph as installed, with the check switched
off, and holds the check to exactly that.

The lone-surrogate and nesting premises are the *installed serializer's*, and they hold on
langgraph-checkpoint 2.0.22 or later with ormsgpack 1.12 or later (the lock). Below that it falls
back to JSON for a lone surrogate (dropping it) and carries about a thousand levels, so nothing
crashes and there is nothing to refuse; the tests that assume the refusal skip, with that reason,
instead of failing (Session 318's review ran the declared minimum: 132 of them failed). The two
limits of ``json.loads`` are the interpreter's, measured in ``tests/json_limits.py``.

Layers: each node and each field of the reply it stores (against a fake client); the real graph
with both savers the project uses; the real live client over a faked SDK; the two entry points that
handle errors on their own. The helpers are Session 317's, imported from ``test_checkpoint_int``.
"""

from __future__ import annotations

import collections
import contextlib
import copy
import dataclasses
import enum
import importlib.util
import json
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from pydantic import BaseModel

import model_project_constructor.agents.intake.nodes as nodes_module
from model_project_constructor.agents.intake import FixtureLLMClient, IntakeAgent
from model_project_constructor.agents.intake import anthropic_client as intake_client
from model_project_constructor.agents.intake import bedrock_client as intake_bedrock
from model_project_constructor.agents.intake import opencode_client as intake_opencode
from model_project_constructor.agents.intake.fixture import load_fixture
from model_project_constructor.agents.intake.graph import build_intake_graph
from model_project_constructor.agents.intake.protocol import (
    GovernanceClassification,
    IntakeLLMError,
    NextQuestionResult,
)
from tests.agents.intake import test_checkpoint_int as _s317
from tests.agents.intake.test_checkpoint_int import (
    CASES,
    DICT_CASES,
    QUESTION_REPLY,
    Run,
    _carries,
    _live_agent,
    _run,
    _set,
    _shape,
)
from tests.json_limits import DIGIT_LIMIT, PAST_THE_PARSER

LONE_HIGH = "\ud800"
LONE_LOW = "\udfff"
#: Far past the serializer's limit (about 250 levels) and well inside what ``deepcopy`` and ``repr``
#: take, so a test failing on it is failing on the check and not on the test's own handling.
TOO_DEEP = 400

#: Text the serializer carries, and which a check that listed surrogates by a loose rule (any code
#: point above the BMP, anything unusual) would refuse by mistake.
VALID_TEXT = [
    pytest.param("\U0001f600", id="astral-emoji"),
    pytest.param(chr(0x10FFFF), id="last-code-point"),
    pytest.param("caf\u00e9 \u4e2d\u6587", id="accents-and-cjk"),
    pytest.param("a\x00b", id="nul"),
    pytest.param("\ufffd", id="replacement-character"),
    pytest.param("\ufffe\uffff", id="noncharacters"),
]

#: The text an error raised for a value the serializer refuses starts with, after the node's name.
REFUSAL = "the checkpoint serializer cannot carry this reply ("
#: What a live reply's JSON that ``json.loads`` cannot read ends the run with.
UNREADABLE = "Claude returned JSON the parser cannot read ("

LIMIT = DIGIT_LIMIT
JUST_OVER = LIMIT + 1
#: Text of nesting ``json.loads`` raises ``RecursionError`` for on this interpreter.
DEEP_TEXT = "[" * (PAST_THE_PARSER or 0) + "]" * (PAST_THE_PARSER or 0)


def nested(depth: int) -> dict[str, Any]:
    value: Any = "leaf"
    for _ in range(depth):
        value = {"k": value}
    return value


def _refuses(value: Any) -> bool:
    """Whether the installed serializer *raises* on ``value``. Not whether a round trip differs:
    where it falls back to JSON for a lone surrogate, it drops the character and nothing raises."""
    try:
        JsonPlusSerializer().dumps_typed(value)
    except TypeError:
        return True
    return False


REFUSES_SURROGATES = _refuses({"x": LONE_HIGH})
REFUSES_DEPTH = _refuses(nested(TOO_DEEP))
HAS_SQLITE = importlib.util.find_spec("langgraph.checkpoint.sqlite") is not None

needs_surrogate_refusal = pytest.mark.skipif(
    not REFUSES_SURROGATES,
    reason="this serializer carries a lone surrogate (langgraph-checkpoint < 2.0.22 or "
    "ormsgpack < 1.12): there is nothing to refuse",
)
needs_depth_refusal = pytest.mark.skipif(
    not REFUSES_DEPTH,
    reason=f"this serializer carries nesting {TOO_DEEP} levels deep (langgraph-checkpoint < "
    "2.0.22, about 1,020): there is nothing to refuse",
)
needs_the_digit_limit = pytest.mark.skipif(
    LIMIT == 0, reason="no limit on the digits of an integer's text here (PYTHONINTMAXSTRDIGITS=0)"
)
needs_a_parser_limit = pytest.mark.skipif(
    PAST_THE_PARSER is None, reason="json.loads reads any nesting this interpreter can build"
)
needs_sqlite = pytest.mark.skipif(
    not HAS_SQLITE, reason="the ui extra (langgraph-checkpoint-sqlite) is not installed"
)

SURROGATES = [
    pytest.param(LONE_HIGH, id="high", marks=needs_surrogate_refusal),
    pytest.param(LONE_LOW, id="low", marks=needs_surrogate_refusal),
]
#: What the entry-point tests put in a reply: a lone surrogate, or nesting past the serializer's.
BAD = [
    pytest.param(LONE_HIGH, id="surrogate", marks=needs_surrogate_refusal),
    pytest.param(nested(TOO_DEEP), id="too-deep", marks=needs_depth_refusal),
]


def _contains(value: Any, wanted: Any) -> bool:
    """Whether ``wanted`` is in ``value`` unchanged, at any depth."""
    stack: list[Any] = [value]
    while stack:
        node = stack.pop()
        if type(node) is type(wanted) and node == wanted:
            return True
        if isinstance(node, dict):
            stack.extend(node.keys())
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return False


def test_the_premise_the_serializer_carries_the_valid_text() -> None:
    """Without this, "stored as it came" proves nothing about over-refusal."""
    assert _carries({"x": "plain"})
    assert _carries(nested(10))
    for param in VALID_TEXT:
        assert _carries({"x": param.values[0]}), param.id
    # A pair JSON escapes as two halves is one character once parsed, and that is carried.
    assert json.loads('"\\ud83d\\ude00"') == "\U0001f600"
    assert _carries({"x": json.loads('"\\ud83d\\ude00"')})


@needs_surrogate_refusal
def test_the_premise_the_serializer_refuses_a_lone_surrogate_wherever_it_sits() -> None:
    """Without this, "the node refused" proves nothing about the crash."""
    assert _refuses({"x": LONE_HIGH})
    assert _refuses({"x": LONE_LOW})
    assert _refuses({"x": ["a", LONE_HIGH]})
    assert _refuses({LONE_HIGH: "x"})


@needs_depth_refusal
def test_the_premise_the_serializer_refuses_nesting_past_its_limit() -> None:
    assert _refuses(nested(TOO_DEEP))
    assert not _refuses(nested(10))


# --- layer 1: each node, each field of the reply it stores ---------------------------------------


def _refused(run: Run, reply: Any, node: str) -> IntakeLLMError:
    with pytest.raises(IntakeLLMError) as refusal:
        run(reply)
    # The class a reply that cannot be parsed already gets: not a subclass, not the serializer's.
    assert type(refusal.value) is IntakeLLMError
    message = str(refusal.value)
    assert message.startswith(f"{node}: {REFUSAL}"), message
    # Never the offending text: a lone surrogate cannot even be encoded, so a message that carried
    # one would raise here instead of being read.
    message.encode("utf-8")
    assert isinstance(refusal.value.__cause__, TypeError)
    return refusal.value


@pytest.mark.parametrize("value", SURROGATES)
@pytest.mark.parametrize("node, good, run, name, annotation", CASES)
def test_a_lone_surrogate_in_any_field_of_a_reply_is_refused_before_it_is_stored(
    node: str, good: Any, run: Run, name: str, annotation: Any, value: str
) -> None:
    _refused(run, dataclasses.replace(good, **{name: _shape(annotation, value)}), node)


@pytest.mark.parametrize("key", SURROGATES)
@pytest.mark.parametrize("node, good, run, name, annotation", DICT_CASES)
def test_a_lone_surrogate_used_as_a_dict_key_is_refused_too(
    node: str, good: Any, run: Run, name: str, annotation: Any, key: str
) -> None:
    """A reply that gives a list of pairs where an object belongs makes a dict whose key is whatever
    the first of each pair was, so a key is as reachable from a live reply as a value."""
    _refused(run, dataclasses.replace(good, **{name: {"outer": [{key: "x"}]}}), node)


@needs_depth_refusal
@pytest.mark.parametrize("node, good, run, name, annotation", CASES)
def test_nesting_past_what_the_serializer_carries_is_refused(
    node: str, good: Any, run: Run, name: str, annotation: Any
) -> None:
    _refused(run, dataclasses.replace(good, **{name: _shape(annotation, nested(TOO_DEEP))}), node)


@pytest.mark.parametrize("text", VALID_TEXT)
@pytest.mark.parametrize("node, good, run, name, annotation", CASES)
def test_valid_text_is_stored_as_it_came(
    node: str, good: Any, run: Run, name: str, annotation: Any, text: str
) -> None:
    """A check that refused unusual text by a rule of its own would turn good replies into errors;
    this one asks the serializer, so what it carries passes unchanged."""
    delta = run(dataclasses.replace(good, **{name: _shape(annotation, text)}))
    assert _carries(delta)
    assert _contains(delta, text)


class _Level(enum.Enum):
    SMALL = 1
    WIDE = 10**30


@dataclasses.dataclass
class _Holder:
    value: int


class _Model(BaseModel):
    value: int


#: An object no JSON reply and no YAML fixture can produce, but another ``IntakeLLMClient`` can
#: (it is a protocol), holding an integer: ``(what holds it, the same holding a small one)``.
OBJECTS = [
    pytest.param(_Level.WIDE, _Level.SMALL, id="enum"),
    pytest.param(_Holder(10**30), _Holder(1), id="dataclass"),
    pytest.param(_Model(value=10**30), _Model(value=1), id="model"),
    pytest.param(collections.deque([10**30]), collections.deque([1]), id="deque"),
]


@pytest.mark.parametrize("wide, small", OBJECTS)
def test_an_object_holding_a_wide_integer_is_refused_and_one_holding_a_small_one_is_not(
    wide: Any, small: Any
) -> None:
    """Session 317 listed these as not read: the integer walk does not look inside an ``Enum``, a
    dataclass, a model or a deque. The serializer does, and is asked, so they need no list."""
    assert _carries({"x": small})
    assert not _carries({"x": wide})
    good = dataclasses.replace(_s317.GOOD_DRAFT, estimated_value={"x": small})
    assert _s317._draft(good)["draft_fields"]["estimated_value"] == {"x": small}
    _refused(
        _s317._draft,
        dataclasses.replace(_s317.GOOD_DRAFT, estimated_value={"x": wide}),
        "draft_report",
    )


class _Unprintable(Exception):
    def __str__(self) -> str:
        raise RuntimeError("no text")


class _RefusingSerializer:
    """A stand-in for the serializer that refuses with whatever it is given."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    def dumps_typed(self, value: Any) -> Any:
        raise self._error


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(TypeError("string contains surrogates"), id="TypeError"),
        pytest.param(ValueError("a value"), id="ValueError"),
        pytest.param(OverflowError("too big"), id="OverflowError"),
        pytest.param(RecursionError("deep"), id="RecursionError"),
        pytest.param(UnicodeEncodeError("utf-8", "x", 0, 1, "surrogates"), id="UnicodeEncodeError"),
        pytest.param(_Unprintable(), id="an-error-that-cannot-print-itself"),
    ],
)
def test_whatever_the_serializer_refuses_with_is_refused_not_only_a_type_error(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """The check is "the saver would raise", so the class of what it raises is not the question: a
    serializer backend that raised ``ValueError`` or ``OverflowError`` (the older ones did for an
    integer) would otherwise crash the graph again."""
    monkeypatch.setattr(nodes_module, "_CHECKPOINT_SERDE", _RefusingSerializer(error))
    with pytest.raises(IntakeLLMError) as refusal:
        _s317._draft(_s317.GOOD_DRAFT)
    message = str(refusal.value)
    assert message.startswith(f"draft_report: {REFUSAL}{type(error).__name__}: ")
    assert refusal.value.__cause__ is error


def test_the_reason_is_bounded_and_a_message_that_cannot_print_does_not_replace_the_refusal() -> (
    None
):
    long_message = "x" * 5000
    assert nodes_module._why(TypeError(long_message)) == f"TypeError: {'x' * 200}"
    assert nodes_module._why(_Unprintable()) == "_Unprintable: unprintable"


@needs_surrogate_refusal
def test_the_refusal_names_the_node_and_the_serializers_reason_and_prints_no_text() -> None:
    reply = dataclasses.replace(_s317.GOOD_DRAFT, business_problem=LONE_HIGH)
    refusal = _refused(_s317._draft, reply, "draft_report")
    assert str(refusal) == (
        "draft_report: the checkpoint serializer cannot carry this reply "
        "(TypeError: string contains surrogates)"
    )


def test_an_integer_the_walk_names_is_still_named_by_the_walk() -> None:
    """The serializer is the second line: an integer keeps its own message, with the path."""
    reply = dataclasses.replace(_s317.GOOD_DRAFT, estimated_value={"drivers": [{"x": 10**30}]})
    with pytest.raises(IntakeLLMError) as refusal:
        _s317._draft(reply)
    assert str(refusal.value).startswith(
        "draft_report: integer at "
        "['draft_fields']['estimated_value']['drivers'][0]['x'] has 100 bits"
    )


class _CountingFake(_s317._Fake):
    classified = 0

    def classify_governance(self, draft: Any) -> Any:
        self.classified += 1
        return super().classify_governance(draft)


@pytest.mark.parametrize("bad", BAD)
def test_a_refused_revised_draft_is_not_sent_for_a_governance_call(bad: Any) -> None:
    """A governance call is a billed model call; one on a draft that is about to be refused is
    wasted. Session 317 held it for an integer, and it is the same ``_store`` call."""
    state = _s317._state(draft_fields=_s317.GOOD_DRAFT_FIELDS, review_response="more")
    fake = _CountingFake(revised=dataclasses.replace(_s317.GOOD_DRAFT, model_solution={"x": bad}))
    with pytest.raises(IntakeLLMError):
        nodes_module.make_nodes(fake)["revise"](state)
    assert fake.classified == 0


# --- layer 2: the real graph, both savers, held to what the checkpoint really does ---------------

SAVERS = ["memory", pytest.param("sqlite", marks=needs_sqlite)]
#: The savers the unparametrized tests loop over.
AVAILABLE_SAVERS = ["memory", *(["sqlite"] if HAS_SQLITE else [])]


@contextlib.contextmanager
def _graph_agent(saver: str, fixture: dict[str, Any]) -> Iterator[IntakeAgent]:
    """The graph as the CLI builds it (``MemorySaver``) or as the web UI does (``SqliteSaver``).
    The ``ui`` extra is imported here and not at the top, so a checkout without it still collects
    this module; the connection is closed when the run is over."""
    agent = IntakeAgent(llm=FixtureLLMClient(fixture))
    connection: sqlite3.Connection | None = None
    if saver == "sqlite":
        from langgraph.checkpoint.sqlite import SqliteSaver

        connection = sqlite3.connect(":memory:", check_same_thread=False)
        agent.graph = build_intake_graph(
            FixtureLLMClient(fixture), checkpointer=SqliteSaver(connection)
        )
    try:
        yield agent
    finally:
        if connection is not None:
            connection.close()


def _outcome(saver: str, path: Path, mutate: Callable[[dict[str, Any]], None]) -> str:
    """How a whole scripted interview ends: ``completed``, ``refused`` by this check, ``schema``
    (the report failed its own validation after everything was checkpointed), or a class name."""
    fixture = copy.deepcopy(load_fixture(path))
    mutate(fixture)
    try:
        with _graph_agent(saver, fixture) as agent:
            _run(agent, fixture, None)
    except IntakeLLMError as exc:
        return "refused" if REFUSAL in str(exc) else "schema"
    except Exception as exc:  # noqa: BLE001 - the class is what is compared
        return type(exc).__name__
    return "completed"


def _unchecked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Switch the check off: the graph then does what it did before it existed."""
    monkeypatch.setattr(nodes_module, "_store", lambda delta, *, node: delta)


def _deep(depth: int) -> Callable[[dict[str, Any]], None]:
    return _set(["draft", "estimated_value", "x"], nested(depth))


@needs_surrogate_refusal
@needs_depth_refusal
def test_the_unchecked_graph_crashes_on_nesting_and_on_a_surrogate(
    subrogation_fixture_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The oracle the differential test below leans on must itself behave: with the check off, the
    graph really does crash in the serializer, on both savers."""
    _unchecked(monkeypatch)
    for saver in AVAILABLE_SAVERS:
        assert _outcome(saver, subrogation_fixture_path, _deep(TOO_DEEP)) == "TypeError"
        assert (
            _outcome(
                saver, subrogation_fixture_path, _set(["draft", "business_problem"], LONE_HIGH)
            )
            == "TypeError"
        )
        assert _outcome(saver, subrogation_fixture_path, _deep(3)) == "schema"


@needs_depth_refusal
@pytest.mark.parametrize("saver", SAVERS)
def test_the_check_refuses_exactly_the_nesting_the_checkpoint_would_crash_on(
    saver: str, subrogation_fixture_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The limit is not written into the check or into this test. It is measured here, on the
    graph as installed, by running every depth with the check off, and the check is held to it at
    each depth around the edge: it never lets a depth through that the checkpoint then crashes on,
    and refuses nothing the checkpoint carries. Where the checkpoint wraps a delta deeper than the
    check assumes (a new langgraph), this turns red at the first depth that differs."""
    with monkeypatch.context() as unchecked:
        _unchecked(unchecked)
        lo, hi = 1, TOO_DEEP  # carried, crashes
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if _outcome(saver, subrogation_fixture_path, _deep(mid)) == "TypeError":
                hi = mid
            else:
                lo = mid
        edge = lo
        depths = sorted({1, 10, 100, *range(edge - 3, edge + 4), TOO_DEEP})
        crashes = {
            d: _outcome(saver, subrogation_fixture_path, _deep(d)) == "TypeError" for d in depths
        }
    assert 100 < edge < TOO_DEEP, f"the edge, {edge}, is not where this test expects one"
    assert crashes[edge] is False and crashes[edge + 1] is True
    for depth in depths:
        outcome = _outcome(saver, subrogation_fixture_path, _deep(depth))
        assert outcome != "TypeError", f"the check let depth {depth} through to the serializer"
        assert (outcome == "refused") == crashes[depth], (
            f"depth {depth}: the checkpoint {'crashes' if crashes[depth] else 'carries'} it "
            f"and the check says {outcome}"
        )
    assert {"refused", "schema"} <= {
        _outcome(saver, subrogation_fixture_path, _deep(d)) for d in (edge, edge + 1)
    }


@needs_surrogate_refusal
@pytest.mark.parametrize("saver", SAVERS)
@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(_set(["draft", "business_problem"], LONE_HIGH), id="text"),
        pytest.param(_set(["draft", "model_solution", LONE_LOW], "x"), id="key"),
        pytest.param(_set(["governance", "regulatory_frameworks"], [LONE_HIGH]), id="list"),
        pytest.param(_set(["qa_pairs", 0, "question"], LONE_HIGH), id="question"),
    ],
)
def test_a_surrogate_ends_the_run_with_the_intake_error_on_both_savers(
    saver: str,
    mutate: Callable[[dict[str, Any]], None],
    subrogation_fixture_path: Path,
) -> None:
    assert _outcome(saver, subrogation_fixture_path, mutate) == "refused"


@pytest.mark.parametrize("saver", SAVERS)
@pytest.mark.parametrize("text", VALID_TEXT)
def test_valid_text_in_a_real_field_still_goes_through_the_whole_graph(
    saver: str, text: str, subrogation_fixture_path: Path
) -> None:
    fixture = copy.deepcopy(load_fixture(subrogation_fixture_path))
    _set(["draft", "business_problem"], text)(fixture)
    with _graph_agent(saver, fixture) as agent:
        report = _run(agent, fixture, None)
    assert report.business_problem == text


@needs_surrogate_refusal
@pytest.mark.parametrize("saver", SAVERS)
def test_a_refused_reply_stores_nothing_of_it(saver: str, subrogation_fixture_path: Path) -> None:
    fixture = copy.deepcopy(load_fixture(subrogation_fixture_path))
    _set(["draft", "business_problem"], LONE_HIGH)(fixture)
    with _graph_agent(saver, fixture) as agent:
        with pytest.raises(IntakeLLMError):
            _run(agent, fixture, None)
        config = {"configurable": {"thread_id": fixture["session_id"]}}
        values = agent.graph.get_state(config).values
    # ``repr`` escapes a lone surrogate, so looking for it there could never fail: look for the
    # value itself, and for the draft the refused reply would have been stored as.
    assert not _contains(values, LONE_HIGH)
    assert "draft_fields" not in values


# --- layer 3: the real live client, over a faked SDK ---------------------------------------------


def _draft_with(draft: dict[str, Any], **over: Any) -> dict[str, Any]:
    out = copy.deepcopy(draft)
    out.update(over)
    return out


def _with_a_long_integer(reply: dict[str, Any], digits: int) -> str:
    """``reply`` as JSON text with one integer of ``digits`` digits, which ``json.dumps`` itself
    would refuse to write (and which ``json.loads`` refuses to read, past the limit). It is in a
    key of its own: past the limit it is never read, so where it sits does not matter."""
    return json.dumps({**reply, "extra": "@@INT@@"}).replace('"@@INT@@"', "1" * digits)


def _draft_with_a_long_integer(draft: dict[str, Any], digits: int) -> str:
    """The draft as JSON text with the integer in a field the client keeps (``estimated_value``),
    so that an integer the parser does read reaches the graph's state."""
    text = json.dumps(_draft_with(draft, estimated_value={"x": "@@INT@@"}))
    return text.replace('"@@INT@@"', "1" * digits)


def _live(replies: list[str], review: tuple[str, ...] = ("ACCEPT",)) -> Any:
    return _live_agent(replies).run_scripted(
        stakeholder_id="s",
        session_id="live",
        interview_answers=["a"],
        review_responses=list(review),
    )


def _replies(path: Path, **parts: Any) -> list[str]:
    """The three replies of a short interview, each as text, with any of them replaced."""
    fixture = load_fixture(path)
    chosen = {
        "question": QUESTION_REPLY,
        "draft": json.dumps(fixture["draft"]),
        "governance": json.dumps(fixture["governance"]),
        **parts,
    }
    return [chosen["question"], chosen["draft"], chosen["governance"]]


#: (the part of the interview that carries it, how the reply is made from the fixture's, the node
#: that stores it)
SURROGATE_REPLIES = [
    pytest.param(
        "draft",
        lambda d, g: _draft_with(d, business_problem=LONE_HIGH),
        "draft_report",
        marks=needs_surrogate_refusal,
        id="draft-text",
    ),
    pytest.param(
        "draft",
        lambda d, g: _draft_with(d, model_solution={"x": LONE_HIGH}),
        "draft_report",
        marks=needs_surrogate_refusal,
        id="draft-dict-value",
    ),
    pytest.param(
        "draft",
        lambda d, g: _draft_with(d, model_solution={LONE_LOW: "x"}),
        "draft_report",
        marks=needs_surrogate_refusal,
        id="draft-dict-key",
    ),
    pytest.param(
        "draft",
        lambda d, g: _draft_with(d, missing_fields=[LONE_LOW]),
        "draft_report",
        marks=needs_surrogate_refusal,
        id="draft-list",
    ),
    pytest.param(
        "draft",
        lambda d, g: _draft_with(d, estimated_value={"x": nested(TOO_DEEP)}),
        "draft_report",
        marks=needs_depth_refusal,
        id="draft-too-deep",
    ),
    pytest.param(
        "question",
        lambda d, g: {"question": LONE_HIGH, "believe_enough_info": True},
        "plan_next_question",
        marks=needs_surrogate_refusal,
        id="question",
    ),
    pytest.param(
        "governance",
        lambda d, g: {**g, "cycle_time_rationale": LONE_HIGH},
        "classify_governance",
        marks=needs_surrogate_refusal,
        id="governance-text",
    ),
    pytest.param(
        "governance",
        lambda d, g: {**g, "regulatory_frameworks": [LONE_HIGH]},
        "classify_governance",
        marks=needs_surrogate_refusal,
        id="governance-list",
    ),
]


@pytest.mark.parametrize("part, make, node", SURROGATE_REPLIES)
def test_a_live_reply_a_checkpoint_would_refuse_ends_the_run_with_the_intake_error(
    subrogation_fixture_path: Path, part: str, make: Callable[..., Any], node: str
) -> None:
    fixture = load_fixture(subrogation_fixture_path)
    reply = json.dumps(make(fixture["draft"], fixture["governance"]))
    with pytest.raises(IntakeLLMError) as refusal:
        _live(_replies(subrogation_fixture_path, **{part: reply}))
    assert type(refusal.value) is IntakeLLMError
    assert str(refusal.value).startswith(f"{node}: {REFUSAL}")
    str(refusal.value).encode("utf-8")


@needs_surrogate_refusal
def test_a_live_revised_draft_is_refused_before_a_governance_call_is_paid_for(
    subrogation_fixture_path: Path,
) -> None:
    fixture = load_fixture(subrogation_fixture_path)
    revised = json.dumps(_draft_with(fixture["draft"], model_solution={"x": LONE_HIGH}))
    gov = json.dumps(fixture["governance"])
    replies = [*_replies(subrogation_fixture_path), revised, gov, gov]
    with pytest.raises(IntakeLLMError) as refusal:
        _live(replies, review=("please revise", "ACCEPT"))
    assert str(refusal.value).startswith(f"revise: {REFUSAL}")
    assert replies == [gov, gov], "the governance call on the refused draft was made"


def test_an_escaped_surrogate_pair_is_one_character_and_the_run_completes(
    subrogation_fixture_path: Path,
) -> None:
    """The model writes an emoji as the two escapes JSON allows; ``json.loads`` joins them. A check
    that refused surrogate *escapes* by looking at the reply's text would refuse this."""
    fixture = load_fixture(subrogation_fixture_path)
    # ``json.dumps`` writes an astral character as the two escapes, as a model may.
    draft = json.dumps(_draft_with(fixture["draft"], business_problem="loss \U0001f600"))
    assert "\\ud83d\\ude00" in draft
    report = _live(_replies(subrogation_fixture_path, draft=draft))
    assert report.business_problem == "loss \U0001f600"


@needs_the_digit_limit
@pytest.mark.parametrize(
    "part, make",
    [
        pytest.param("draft", lambda d, g, n: _draft_with_a_long_integer(d, n), id="draft"),
        pytest.param(
            "question",
            lambda d, g, n: _with_a_long_integer(
                {"question": "Q?", "believe_enough_info": True}, n
            ),
            id="question",
        ),
        pytest.param("governance", lambda d, g, n: _with_a_long_integer(g, n), id="governance"),
        pytest.param(
            "draft",
            lambda d, g, n: (
                "Here you go:\n```json\n" + _draft_with_a_long_integer(d, n) + "\n```\nDone."
            ),
            id="draft-in-a-fence",
        ),
    ],
)
def test_a_live_reply_with_an_integer_past_the_parsers_limit_ends_the_run_with_the_intake_error(
    subrogation_fixture_path: Path, part: str, make: Callable[..., str]
) -> None:
    fixture = load_fixture(subrogation_fixture_path)
    reply = make(fixture["draft"], fixture["governance"], JUST_OVER)
    with pytest.raises(IntakeLLMError) as refusal:
        _live(_replies(subrogation_fixture_path, **{part: reply}))
    assert type(refusal.value) is IntakeLLMError
    message = str(refusal.value)
    assert message.startswith(f"{UNREADABLE}ValueError: "), message
    assert str(LIMIT) in message
    # The reply's first 200 characters are shown, as for any reply that is not JSON, and not more.
    assert message.endswith(f"): {reply.strip()[:200]!r}")
    assert isinstance(refusal.value.__cause__, ValueError)


@needs_the_digit_limit
def test_an_integer_at_the_parsers_limit_still_parses_and_is_refused_by_the_walk(
    subrogation_fixture_path: Path,
) -> None:
    """One digit fewer is read; the walk then names it, as it names any integer past 64 bits."""
    fixture = load_fixture(subrogation_fixture_path)
    draft = _draft_with_a_long_integer(fixture["draft"], LIMIT)
    with pytest.raises(IntakeLLMError) as refusal:
        _live(_replies(subrogation_fixture_path, draft=draft))
    assert str(refusal.value).startswith("draft_report: integer at ['draft_fields']")
    assert "bits, outside the range the checkpoint serializer carries" in str(refusal.value)


@needs_a_parser_limit
@pytest.mark.parametrize("fenced", [False, True], ids=["bare", "fenced"])
def test_a_live_reply_nested_past_what_the_parser_reads_ends_the_run_with_the_intake_error(
    subrogation_fixture_path: Path, fenced: bool
) -> None:
    deep = '{"business_problem": "b", "estimated_value": ' + DEEP_TEXT + "}"
    reply = f"Sure:\n```json\n{deep}\n```" if fenced else deep
    with pytest.raises(IntakeLLMError) as refusal:
        _live(_replies(subrogation_fixture_path, draft=reply))
    message = str(refusal.value)
    assert message.startswith(f"{UNREADABLE}RecursionError: "), message
    assert message.endswith(f"): {reply.strip()[:200]!r}")
    assert isinstance(refusal.value.__cause__, RecursionError)


def test_a_reply_that_is_not_json_keeps_its_own_message() -> None:
    """The messages for a reply that is simply not JSON, and for a fenced block that is not either,
    are what they were; only the cases the parser could not even attempt are new."""
    with pytest.raises(IntakeLLMError) as plain:
        intake_client._extract_json("this is not json")
    assert str(plain.value).startswith("Claude returned non-JSON: Expecting value")
    with pytest.raises(IntakeLLMError) as fenced:
        intake_client._extract_json("```json\nnot valid json\n```")
    assert str(fenced.value).startswith("Claude returned non-JSON: Expecting value")


@needs_the_digit_limit
def test_the_error_names_the_block_that_could_not_be_read() -> None:
    """Prose around a fenced block whose body holds the long integer: it is the fenced block's
    error, not the prose's, that says why. A bare reply that cannot be read keeps its own error
    when the fence is no better."""
    body = "1" * JUST_OVER
    with pytest.raises(IntakeLLMError) as long_in_fence:
        intake_client._extract_json(f"Here:\n```json\n[{body}]\n```")
    assert str(long_in_fence.value).startswith(f"{UNREADABLE}ValueError: ")
    # It is the fenced block's error that is chained, not the prose's decode error.
    assert type(long_in_fence.value.__cause__) is ValueError
    # The bare reply's own error stands when the fenced block is not JSON at all.
    with pytest.raises(IntakeLLMError) as bare:
        intake_client._extract_json(f"[{body}] ```json\nnot json\n```")
    assert str(bare.value).startswith(f"{UNREADABLE}ValueError: ")


@needs_the_digit_limit
def test_a_string_inside_unreadable_json_is_not_returned_as_if_it_were_a_fenced_reply() -> None:
    """The reply is JSON the parser cannot read; a fence-shaped snippet in one of its strings is
    not the reply (a reviewer found ``{"t": "```{}```", "n": <long integer>}`` returning ``{}``)."""
    with pytest.raises(IntakeLLMError) as refusal:
        intake_client._extract_json('{"t": "```{}```", "n": ' + "1" * JUST_OVER + "}")
    assert str(refusal.value).startswith(f"{UNREADABLE}ValueError: ")


def test_the_other_live_clients_read_replies_with_the_same_parser() -> None:
    """The ``opencode`` and Bedrock clients add only a transport, so the rule above covers them
    only while they keep the one parser and the one ``_call_json``."""
    assert intake_opencode._extract_json is intake_client._extract_json
    assert intake_bedrock.BedrockLLMClient._call_json is intake_client.AnthropicLLMClient._call_json


@needs_a_parser_limit
def test_the_opencode_client_turns_an_unreadable_answer_into_the_intake_error() -> None:
    client = intake_opencode.OpenCodeLLMClient.__new__(intake_opencode.OpenCodeLLMClient)
    client._run = lambda system, user: DEEP_TEXT  # type: ignore[method-assign]
    with pytest.raises(IntakeLLMError):
        client._call_json("system", "user")


# --- layer 4: the two entry points that handle errors on their own -------------------------------


class _FaultyWith(_s317._Faulty):
    """Session 317's faulty client, except that what it puts in the reply is ``bad``."""

    bad: Any = LONE_HIGH

    def _call(self, method: str, *args: Any) -> Any:
        result = getattr(self._inner, method)(*args)
        if method != self._method:
            return result
        self._calls += 1
        if self._calls != self._at:
            return result
        if not self._wide:
            raise IntakeLLMError("a reply that cannot be used")
        if isinstance(result, NextQuestionResult):
            return dataclasses.replace(result, question=self.bad)
        if isinstance(result, GovernanceClassification):
            return dataclasses.replace(result, regulatory_frameworks=[self.bad])
        return dataclasses.replace(result, estimated_value={"x": self.bad})


@needs_sqlite
@pytest.mark.parametrize("bad", BAD)
@pytest.mark.parametrize(
    "method, at",
    [
        pytest.param("next_question", 3, id="plan_next_question"),
        pytest.param("draft_report", 1, id="draft_report"),
        pytest.param("classify_governance", 1, id="classify_governance"),
        pytest.param("revise_report", 1, id="revise"),
        pytest.param("classify_governance", 2, id="revise/governance"),
    ],
)
def test_the_session_store_leaves_a_refused_reply_as_it_leaves_any_other_bad_one(
    subrogation_fixture_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    at: int,
    bad: Any,
) -> None:
    """The web UI's session after the failed node is whatever an ``IntakeLLMError`` for any other
    reason leaves at that node (filed in ``BACKLOG.md``); this holds only that the new refusals
    leave the same, and no longer end in the serializer's ``TypeError``."""
    pytest.importorskip("fastapi", reason="the ui extra is not installed")
    monkeypatch.setattr(_FaultyWith, "bad", bad)
    monkeypatch.setattr(_s317, "_Faulty", _FaultyWith)
    fixture = copy.deepcopy(load_fixture(subrogation_fixture_path))
    twin = _s317._after_a_failed_node(
        tmp_path / "twin.db", fixture, method=method, at=at, wide=False
    )
    refused = _s317._after_a_failed_node(
        tmp_path / "bad.db", fixture, method=method, at=at, wide=True
    )
    assert refused == twin
    assert "TypeError" not in repr(refused)


@pytest.mark.parametrize("bad", BAD)
def test_the_pipeline_script_turns_the_refusal_into_a_failed_intake_report(
    subrogation_fixture_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bad: Any,
) -> None:
    import importlib.util

    import yaml

    from model_project_constructor.agents.intake import factory

    clean = copy.deepcopy(load_fixture(subrogation_fixture_path))
    dirty = copy.deepcopy(clean)
    dirty["draft"]["estimated_value"]["x"] = bad
    # The script reads the answers from a file; a lone surrogate cannot be written to one.
    fixture_file = tmp_path / "clean.yaml"
    fixture_file.write_text(yaml.safe_dump(clean))
    monkeypatch.setattr(factory, "make_llm_client", lambda *a, **k: FixtureLLMClient(dirty))

    script = Path(__file__).resolve().parents[3] / "scripts" / "run_pipeline.py"
    spec = importlib.util.spec_from_file_location("_s318_run_pipeline_under_test", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    runner = module.build_intake_runner(
        llm_mode="both", fixture_path=str(fixture_file), model="m", provider="anthropic"
    )
    report = runner()
    assert report.status == "DRAFT_INCOMPLETE"
    assert report.missing_fields == ["interview_aborted: IntakeLLMError"]
