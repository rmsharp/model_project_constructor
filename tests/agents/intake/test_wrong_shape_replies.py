"""A reply whose field has the wrong shape ends the run with the intake's own error.

``BACKLOG.md`` (the Larkspur item, "Found by Sessions 317 and 318, not ruled") filed it: a model's
reply of the wrong shape (``"model_solution": "text"``, ``null``, a number, a list of non-text)
used to leave ``_build_draft`` and ``_build_governance`` as a bare ``TypeError`` or ``ValueError``,
1,684 of the 1,690 crashes Session 318's differential left. Nothing in the intake graph catches
either, so the web UI answered HTTP 500 and the CLI printed a traceback, and an eval sweep, which
retries and then scores or excludes an ``IntakeLLMError`` and lets anything else abort the run,
aborted a run that may be hours in. The same shape in a YAML fixture ended the same way, from the
fixture client's twin of the builders.

The rule is one, in two places (``anthropic_client`` for a live reply and ``fixture`` for a canned
one): **each coercion of one field of a reply goes through** ``protocol.coerce_field``, which turns
what the coercion raises (``TypeError``, ``ValueError``, and ``RecursionError``, which Python 3.14
raises for ``str()`` of a text nested past about 70,000 levels that its ``json.loads`` still reads)
into ``IntakeLLMError`` naming the reply's part and the field.

**What these tests hold, and what they leave alone on purpose.** The fix must not change what is
accepted. Both builders coerce leniently (``dict([["a", "b"]])`` is ``{"a": "b"}``; ``list("ab")``
is two letters; ``bool("false")`` is true), and the eval sweeps' verdicts were measured through
that leniency; narrowing it would change the instrument, not fix a crash. So the differential here
is against the coercions as they stood, written out in ``OLD`` below: for every field, every shape
and every client, a shape the old coercion refused must now be an ``IntakeLLMError`` and a shape it
accepted must build exactly what it built. The lenient acceptances are filed in ``BACKLOG.md``;
nothing here endorses them.

Layers: the premise (the old coercions do refuse, and exactly in the five fields the item names),
the grid (every field, shape and client), the message and the chain, the deep text, the real graph
with the real live client over a faked SDK and with a fixture, and two consumers of the error (the
governance sweep and the pipeline script).
"""

from __future__ import annotations

import copy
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
    coerce_field,
)
from tests.agents.intake.test_anthropic_client import _ctx, _draft_payload, _gov_payload
from tests.agents.intake.test_checkpoint_int import GOOD_DRAFT, QUESTION_REPLY, _live_agent
from tests.json_limits import PAST_THE_PARSER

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
    ("list-of-triple", [["a", "b", "c"]]),
    ("empty-object", {}),
    ("object", {"a": 1}),
    ("object-nested", {"a": {"b": [1, 2]}}),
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


# --- the message and the chain -----------------------------------------------------------------

SECRET = "sk-ant-SECRET-0123456789"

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


@pytest.mark.parametrize("build, payload, where", BUILDERS)
def test_nothing_of_the_reply_is_printed_by_the_error_or_its_chain(
    build: Callable[[dict[str, Any]], Any], payload: Callable[[], dict[str, Any]], where: str
) -> None:
    """A token a gateway echoes into a reply must not reach a log through the refusal (Sessions
    276 to 278 closed the same hole for the exception's text)."""
    for field in (f for f in CAN_REFUSE if f in payload()):
        for bad in (SECRET, [SECRET], [[SECRET, SECRET, SECRET]], [SECRET, 1]):
            try:
                build({**payload(), field: bad})
            except IntakeLLMError as exc:
                shown = "".join(traceback.format_exception(exc))
                assert SECRET not in shown, (field, bad, shown)
            else:  # an accepted shape builds; the leak question is only about a refusal
                pass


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
    for cls in (KeyError, AttributeError, KeyboardInterrupt, MemoryError):
        with pytest.raises(cls):
            coerce_field("where", "field", boom(cls), "v")
    assert coerce_field("where", "field", dict, [["a", "b"]]) == {"a": "b"}


# --- deep text: the RecursionError that Python 3.14 raises ------------------------------------


def _first_depth_str_cannot_print() -> int | None:
    """A nesting depth ``str()`` raises ``RecursionError`` for, on this interpreter (found by
    doubling from 1,000), or ``None``. Built in a loop, so building it cannot recurse."""
    depth = 1_000
    while depth <= 1 << 20:
        value: Any = []
        for _ in range(depth):
            value = [value]
        try:
            str(value)
        except RecursionError:
            return depth
        depth *= 2
    return None


PAST_PRINTING = _first_depth_str_cannot_print()
needs_a_printing_limit = pytest.mark.skipif(
    PAST_PRINTING is None, reason="this interpreter prints any nesting up to a million levels"
)


def _deep(depth: int) -> Any:
    value: Any = []
    for _ in range(depth):
        value = [value]
    return value


#: Every field the live builders coerce with ``str()``, with the part of the reply it is in.
TEXT_FIELDS = [
    pytest.param("draft_report", "business_problem", id="draft-business_problem"),
    pytest.param("draft_report", "proposed_solution", id="draft-proposed_solution"),
    pytest.param("classify_governance", "cycle_time", id="governance-cycle_time"),
    pytest.param("classify_governance", "cycle_time_rationale", id="governance-rationale"),
    pytest.param("classify_governance", "risk_tier", id="governance-risk_tier"),
    pytest.param("classify_governance", "risk_tier_rationale", id="governance-tier-rationale"),
    pytest.param("next_question", "question", id="question"),
]

_PAYLOADS = {
    "draft_report": _draft_payload,
    "classify_governance": _gov_payload,
    "next_question": lambda: {"question": "Q?", "believe_enough_info": False},
}


@needs_a_printing_limit
@pytest.mark.parametrize("method, field", TEXT_FIELDS)
def test_a_text_nested_past_what_str_can_print_is_refused_by_every_live_method(
    monkeypatch: pytest.MonkeyPatch, method: str, field: str
) -> None:
    """The parser is stubbed out so this holds on every interpreter: on 3.13 ``json.loads`` and
    ``str()`` fail at the same depth (9,999), so a real reply never reaches ``str()`` that deep; on
    3.14 ``str()`` fails at 69,728 and the parser only at 116,213 (the next test)."""
    assert PAST_PRINTING is not None
    parsed = {**_PAYLOADS[method](), field: _deep(PAST_PRINTING)}
    monkeypatch.setattr(AnthropicLLMClient, "_call_json", lambda self, system, user: parsed)
    client = AnthropicLLMClient(client=_sdk([]))
    calls = {
        "draft_report": lambda: client.draft_report(_ctx()),
        "classify_governance": lambda: client.classify_governance(GOOD_DRAFT),
        "next_question": lambda: client.next_question(_ctx()),
    }
    with pytest.raises(IntakeLLMError) as refusal:
        calls[method]()
    assert type(refusal.value) is IntakeLLMError
    assert str(refusal.value).startswith(f"{method}: {field!r} has the wrong shape")
    assert isinstance(refusal.value.__cause__, RecursionError)
    if method == "draft_report":  # the revision builds its draft with the same builder
        with pytest.raises(IntakeLLMError):
            client.revise_report(GOOD_DRAFT, "feedback")


@needs_a_printing_limit
@pytest.mark.parametrize("build, payload, where", BUILDERS[:2])
def test_the_live_builders_refuse_a_deep_text_given_directly(
    build: Callable[[dict[str, Any]], Any], payload: Callable[[], dict[str, Any]], where: str
) -> None:
    assert PAST_PRINTING is not None
    text_field = "business_problem" if "business_problem" in payload() else "cycle_time"
    with pytest.raises(IntakeLLMError) as refusal:
        build({**payload(), text_field: _deep(PAST_PRINTING)})
    assert str(refusal.value).startswith(f"{where}: {text_field!r} has the wrong shape")


@pytest.mark.skipif(
    PAST_PRINTING is None or PAST_THE_PARSER is None or PAST_PRINTING >= PAST_THE_PARSER,
    reason="on this interpreter json.loads fails no later than str(), so a reply never parses and "
    "then fails to print (_extract_json refuses it first); the stubbed test above holds the rest",
)
def test_a_live_reply_the_parser_reads_but_str_cannot_print_ends_as_the_intake_error() -> None:
    """Python 3.14: ``json.loads`` reads nesting that ``str()`` cannot print, so the parsed reply
    is a text no coercion can take. Before the fix this was a bare ``RecursionError`` out of the
    client, on the interpreter CI runs."""
    assert PAST_PRINTING is not None
    deep = "[" * PAST_PRINTING + "]" * PAST_PRINTING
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
