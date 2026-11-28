"""The intake graph refuses an integer its checkpoint serializer cannot carry, from a reply.

The intake graph stores what a model's replies say in its state: the next question, the draft
(six fields, three of them free-form dicts), the governance block. LangGraph's msgpack
``JsonPlusSerializer`` carries only a 64-bit integer, and a reply is JSON, which has no limit, so a
reply holding ``10**30`` made the graph raise ``TypeError: Integer exceeds 64-bit range`` out of its
own checkpoint, before any schema ran (``BACKLOG.md``, the Larkspur item; found by Session 315,
fixed by Session 317). Measured on the unfixed tree with the fixture client, which hands the graph
what a fixture says as it is: **every one** of ten channels crashed (each of the draft's three
dicts, one of them again nested in a list, a draft's text field, ``missing_fields``,
``regulatory_frameworks``, a governance text field, the question, and a revised draft), and the
control completed. The live client coerces the text fields and the lists of text with ``str`` and
the booleans with ``bool``, so it can carry a wide integer as a *value* only in the three dicts. It
builds each dict with ``dict(...)``, so a reply that gives a list of pairs where an object belongs
turns an integer into a *key*, which the serializer refuses too; the independent review of the fix
found that route. The check does not rely on either: ``IntakeLLMClient`` is a protocol and other
clients exist (the fixture client is one).

Each node that stores a reply now passes what it is about to store, keys included, through
``refuse_wide_integers`` and raises ``IntakeLLMError``, the error a reply that cannot be parsed
already ends the run with, so every entry point treats it as it treats any bad reply. The first
layer of tests runs each node against a fake client, for every field of the reply type that node
stores; the field list is read from the dataclass, so a field added later gets a case. The second
layer runs the real graph, and the real live client over a faked SDK. The third runs the two entry
points that have their own handling.

The walk itself (what it reads, how deep, how it fails) is tested where it lives, in
``tests/data_agent_package/test_checkpoint_int.py``.

Session 318: ``_store`` also asks the serializer itself, after the walk, so a lone surrogate,
nesting past the serializer's limit and an object holding a wide integer are refused too; those
tests are in ``test_checkpoint_refusals.py``, and what the check still does not cover is in
``_store``'s docstring and ``BACKLOG.md`` (the Larkspur item).
"""

from __future__ import annotations

import copy
import dataclasses
import json
import typing
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from model_project_constructor.agents.intake import FixtureLLMClient, IntakeAgent
from model_project_constructor.agents.intake.fixture import (
    answers_from_fixture,
    load_fixture,
    review_sequence_from_fixture,
)
from model_project_constructor.agents.intake.nodes import make_nodes
from model_project_constructor.agents.intake.protocol import (
    DraftReportResult,
    GovernanceClassification,
    IntakeLLMError,
    NextQuestionResult,
)
from model_project_constructor.agents.intake.state import initial_state
from model_project_constructor.schemas.v1.common import CHECKPOINT_INT_MAX, CHECKPOINT_INT_MIN

WIDE = 10**30
#: Past 4,300 digits, ``str`` of an integer raises ``ValueError`` in CPython, so a refusal that
#: printed the integer would turn into a different error.
HUGE = 10**5000

#: What the serializer refuses, with explicit ids: pytest's own id for an integer calls ``str``.
REFUSED = [
    pytest.param(WIDE, id="10**30"),
    pytest.param(-WIDE, id="-10**30"),
    pytest.param(CHECKPOINT_INT_MAX + 1, id="2**64"),
    pytest.param(CHECKPOINT_INT_MIN - 1, id="-2**63-1"),
    pytest.param(HUGE, id="10**5000"),
]
#: The two edges the serializer still carries.
ACCEPTED = [
    pytest.param(CHECKPOINT_INT_MIN, id="-2**63"),
    pytest.param(CHECKPOINT_INT_MAX, id="2**64-1"),
]


def _carries(value: Any) -> bool:
    """Whether the serializer the graphs use writes ``value`` and reads back the same one."""
    serializer = JsonPlusSerializer()
    try:
        kind, data = serializer.dumps_typed(value)
    except TypeError:
        return False
    return bool(serializer.loads_typed((kind, data)) == value)


def test_the_premise_the_serializer_refuses_what_the_nodes_store() -> None:
    """Without this, "the node refused" proves nothing about the crash."""
    assert _carries({"draft_fields": {"estimated_value": {"x": [{"y": CHECKPOINT_INT_MAX}]}}})
    assert not _carries({"draft_fields": {"estimated_value": {"x": [{"y": WIDE}]}}})
    assert not _carries({"pending_question": CHECKPOINT_INT_MIN - 1})


# --- layer 1: each node, each field of the reply it stores ---------------------------------------

GOOD_QUESTION = NextQuestionResult(question="Q?", believe_enough_info=False)
GOOD_DRAFT = DraftReportResult(
    business_problem="bp",
    proposed_solution="ps",
    model_solution={"target_variable": "t"},
    estimated_value={"narrative": "n"},
    missing_fields=[],
    value_measurement_plan={"baseline_metric_name": "bm"},
)
GOOD_GOVERNANCE = GovernanceClassification(
    cycle_time="tactical",
    cycle_time_rationale="r",
    risk_tier="tier_3_moderate",
    risk_tier_rationale="r",
    regulatory_frameworks=["SR_26_2"],
    affects_consumers=True,
    uses_protected_attributes=False,
)
GOOD_DRAFT_FIELDS = {
    "business_problem": "bp",
    "proposed_solution": "ps",
    "model_solution": {"target_variable": "t"},
    "estimated_value": {"narrative": "n"},
    "value_measurement_plan": {"baseline_metric_name": "bm"},
    "missing_fields": [],
}


class _Fake:
    """An ``IntakeLLMClient`` whose replies are whatever the test hands it."""

    def __init__(
        self,
        *,
        question: Any = GOOD_QUESTION,
        draft: Any = GOOD_DRAFT,
        governance: Any = GOOD_GOVERNANCE,
        revised: Any = GOOD_DRAFT,
    ) -> None:
        self._question = question
        self._draft = draft
        self._governance = governance
        self._revised = revised

    def next_question(self, context: Any) -> Any:
        return self._question

    def draft_report(self, context: Any) -> Any:
        return self._draft

    def classify_governance(self, draft: Any) -> Any:
        return self._governance

    def revise_report(self, draft: Any, feedback: str) -> Any:
        return self._revised


def _state(**overrides: Any) -> Any:
    state = initial_state(stakeholder_id="s", session_id="sess")
    state.update(overrides)  # type: ignore[typeddict-item]
    return state


def _plan(reply: Any) -> dict[str, Any]:
    return make_nodes(_Fake(question=reply))["plan_next_question"](_state())


def _draft(reply: Any) -> dict[str, Any]:
    return make_nodes(_Fake(draft=reply))["draft_report"](_state())


def _classify(reply: Any) -> dict[str, Any]:
    nodes = make_nodes(_Fake(governance=reply))
    return nodes["classify_governance"](_state(draft_fields=GOOD_DRAFT_FIELDS))


def _revise_draft(reply: Any) -> dict[str, Any]:
    nodes = make_nodes(_Fake(revised=reply))
    return nodes["revise"](_state(draft_fields=GOOD_DRAFT_FIELDS, review_response="more"))


def _revise_governance(reply: Any) -> dict[str, Any]:
    nodes = make_nodes(_Fake(governance=reply))
    return nodes["revise"](_state(draft_fields=GOOD_DRAFT_FIELDS, review_response="more"))


#: How to run a node against a fake that answers with a given reply.
Run = Callable[[Any], dict[str, Any]]

#: (what the case is called, the node it drives, the reply type that node stores, a good reply,
#: how to run it)
DRIVERS: list[tuple[str, str, type, Any, Run]] = [
    ("plan_next_question", "plan_next_question", NextQuestionResult, GOOD_QUESTION, _plan),
    ("draft_report", "draft_report", DraftReportResult, GOOD_DRAFT, _draft),
    (
        "classify_governance",
        "classify_governance",
        GovernanceClassification,
        GOOD_GOVERNANCE,
        _classify,
    ),
    ("revise/draft", "revise", DraftReportResult, GOOD_DRAFT, _revise_draft),
    ("revise/governance", "revise", GovernanceClassification, GOOD_GOVERNANCE, _revise_governance),
]


def _shape(annotation: Any, value: int) -> Any:
    """``value`` where a field of this type would hold one, buried so a shallow check misses it."""
    kind = typing.get_origin(annotation) or annotation
    if kind in (str, bool):
        return value
    if kind is dict:
        return {"outer": [{"inner": value}]}
    if kind is list:
        return [value]
    raise AssertionError(f"teach this test how to put an integer in a {annotation!r} field")


def _cases() -> list[Any]:
    cases = []
    for label, node, result_type, good, run in DRIVERS:
        hints = typing.get_type_hints(result_type)
        for field in dataclasses.fields(result_type):
            name = field.name
            cases.append(
                pytest.param(node, good, run, name, hints[name], id=f"{label}.{name}")
            )
    return cases


CASES = _cases()


def test_the_cases_are_not_silently_empty() -> None:
    """The cases are read from the dataclasses: a broken read would make the tests below vacuous."""
    ids = {case.id for case in CASES}
    assert {
        "plan_next_question.question",
        "draft_report.estimated_value",
        "draft_report.missing_fields",
        "classify_governance.regulatory_frameworks",
        "classify_governance.affects_consumers",
        "revise/draft.model_solution",
        "revise/governance.risk_tier",
    } <= ids
    assert len(CASES) == len(ids)
    # The value lists and the channel table are written out here, so they can be emptied by mistake.
    assert len(REFUSED) == 5
    assert len(ACCEPTED) == 2
    assert len(CHANNELS) == 11


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("node, good, run, name, annotation", CASES)
def test_a_wide_integer_in_any_field_of_a_reply_is_refused_before_it_is_stored(
    node: str, good: Any, run: Run, name: str, annotation: Any, value: int
) -> None:
    reply = dataclasses.replace(good, **{name: _shape(annotation, value)})
    with pytest.raises(IntakeLLMError) as refusal:
        run(reply)
    # The class a reply that cannot be parsed already gets, not a subclass and not a ``ValueError``.
    assert type(refusal.value) is IntakeLLMError
    message = str(refusal.value)
    assert message.startswith(f"{node}: integer at ")
    assert "bits, outside the range the checkpoint serializer carries" in message
    # Never the integer itself (``str`` of one past 4,300 digits would raise instead).
    if value.bit_length() < 10_000:
        assert str(abs(value)) not in message


@pytest.mark.parametrize("value", ACCEPTED)
@pytest.mark.parametrize("node, good, run, name, annotation", CASES)
def test_the_edges_of_the_range_are_stored_as_they_came(
    node: str, good: Any, run: Run, name: str, annotation: Any, value: int
) -> None:
    reply = dataclasses.replace(good, **{name: _shape(annotation, value)})
    delta = run(reply)
    assert _carries(delta)
    assert _carries_the_value(delta, value)


#: The cases whose reply field is a free-form dict: the only fields a *key* can sit in.
DICT_CASES: list[Any] = [case for case in CASES if typing.get_origin(case.values[4]) is dict]


@pytest.mark.parametrize("key", REFUSED)
@pytest.mark.parametrize("node, good, run, name, annotation", DICT_CASES)
def test_a_wide_integer_used_as_a_dict_key_is_refused_too(
    node: str, good: Any, run: Run, name: str, annotation: Any, key: int
) -> None:
    """A reply that gives a list of pairs where an object belongs becomes a dict with an integer
    key (``dict([[10**30, "x"]])`` in the live client), and the serializer refuses a key as it
    refuses a value. The review of the fix found this route; the walk had read values only."""
    reply = dataclasses.replace(good, **{name: {"outer": [{key: "x"}]}})
    with pytest.raises(IntakeLLMError) as refusal:
        run(reply)
    assert type(refusal.value) is IntakeLLMError
    message = str(refusal.value)
    assert message.startswith(f"{node}: integer at ")
    assert "['outer'][0][<key>] has " in message
    if key.bit_length() < 10_000:
        assert str(abs(key)) not in message


@pytest.mark.parametrize("key", ACCEPTED)
@pytest.mark.parametrize("node, good, run, name, annotation", DICT_CASES)
def test_the_edge_integers_are_accepted_as_keys_too(
    node: str, good: Any, run: Run, name: str, annotation: Any, key: int
) -> None:
    reply = dataclasses.replace(good, **{name: {"outer": [{key: "x"}]}})
    assert _carries(run(reply))


def _carries_the_value(delta: dict[str, Any], value: int) -> bool:
    """The edge integer is in the stored delta unchanged (not clamped, not turned into text)."""
    stack: list[Any] = [delta]
    while stack:
        node = stack.pop()
        if isinstance(node, bool):
            continue
        if node == value and type(node) is int:
            return True
        if isinstance(node, dict):
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return False


def test_the_refusal_names_the_node_and_where_the_integer_is_and_never_prints_it() -> None:
    reply = dataclasses.replace(GOOD_DRAFT, estimated_value={"drivers": [{"x": WIDE}]})
    with pytest.raises(IntakeLLMError) as refusal:
        _draft(reply)
    message = str(refusal.value)
    assert message.startswith("draft_report: ")
    assert "['draft_fields']['estimated_value']['drivers'][0]['x']" in message
    assert "has 100 bits" in message
    assert str(WIDE) not in message
    # The integer is in the stored draft's place and the cause is the walk's own error.
    assert isinstance(refusal.value.__cause__, ValueError)


def test_a_governance_integer_is_located_under_the_governance_key() -> None:
    reply = dataclasses.replace(GOOD_GOVERNANCE, regulatory_frameworks=["SR_26_2", WIDE])
    with pytest.raises(IntakeLLMError) as refusal:
        _classify(reply)
    assert "['governance_fields']['regulatory_frameworks'][1]" in str(refusal.value)
    assert str(refusal.value).startswith("classify_governance: ")


def test_the_revise_node_refuses_a_revised_draft_but_not_a_good_one() -> None:
    delta = _revise_draft(GOOD_DRAFT)
    assert delta["revision_cycles"] == 1
    with pytest.raises(IntakeLLMError):
        _revise_draft(dataclasses.replace(GOOD_DRAFT, model_solution={"x": WIDE}))


class _CountingFake(_Fake):
    """A fake that counts the governance calls made to it."""

    classified = 0

    def classify_governance(self, draft: Any) -> Any:
        self.classified += 1
        return super().classify_governance(draft)


def test_a_refused_revised_draft_is_not_sent_for_a_governance_call() -> None:
    """A governance call is a billed model call; one on a draft that is about to be refused is
    wasted (a finding of the review of the fix)."""
    state = _state(draft_fields=GOOD_DRAFT_FIELDS, review_response="more")
    wide = _CountingFake(revised=dataclasses.replace(GOOD_DRAFT, model_solution={"x": WIDE}))
    with pytest.raises(IntakeLLMError):
        make_nodes(wide)["revise"](state)
    assert wide.classified == 0

    fine = _CountingFake()
    make_nodes(fine)["revise"](state)
    assert fine.classified == 1


def test_a_good_reply_is_stored_unchanged() -> None:
    assert _plan(GOOD_QUESTION) == {"pending_question": "Q?", "believe_enough_info": False}
    assert _draft(GOOD_DRAFT)["draft_fields"] == GOOD_DRAFT_FIELDS
    assert _classify(GOOD_GOVERNANCE)["governance_fields"]["regulatory_frameworks"] == ["SR_26_2"]


# --- layer 2: the real graph ---------------------------------------------------------------------


def _set(path: list[Any], value: Any) -> Callable[[dict[str, Any]], None]:
    def mutate(fixture: dict[str, Any]) -> None:
        holder: Any = fixture
        for step in path[:-1]:
            holder = holder[step]
        holder[path[-1]] = value

    return mutate


def _add_a_revised_draft(fixture: dict[str, Any]) -> None:
    fixture["revised_draft"] = copy.deepcopy(fixture["draft"])
    fixture["revised_draft"]["estimated_value"]["extra"] = WIDE


#: A field of the draft that validates and takes an integer, for the edge cases.
HORIZON = ["draft", "value_measurement_plan", "evaluation_horizon_months"]

#: The ten channels Session 317 measured crashing on the unfixed tree (the last is a revised
#: draft), and a dict key, which the review of the fix found.
CHANNELS = [
    pytest.param(_set(["draft", "estimated_value", "x"], WIDE), None, id="estimated_value"),
    pytest.param(_set(["draft", "estimated_value", "x"], [1, [WIDE]]), None, id="nested-in-a-list"),
    pytest.param(_set(["draft", "model_solution", "x"], WIDE), None, id="model_solution"),
    pytest.param(
        _set(["draft", "value_measurement_plan", "x"], WIDE), None, id="value_measurement_plan"
    ),
    pytest.param(_set(["draft", "business_problem"], WIDE), None, id="business_problem"),
    pytest.param(_set(["draft", "missing_fields"], [WIDE]), None, id="missing_fields"),
    pytest.param(
        _set(["governance", "regulatory_frameworks"], [WIDE]), None, id="regulatory_frameworks"
    ),
    pytest.param(_set(["governance", "cycle_time"], WIDE), None, id="cycle_time"),
    pytest.param(_set(["qa_pairs", 0, "question"], WIDE), None, id="question"),
    pytest.param(_add_a_revised_draft, ["please revise", "ACCEPT"], id="revised_draft"),
    pytest.param(_set(["draft", "model_solution", WIDE], "x"), None, id="dict-key"),
]


def _agent_and_fixture(
    path: Path, mutate: Callable[[dict[str, Any]], None]
) -> tuple[Any, dict[str, Any]]:
    fixture = copy.deepcopy(load_fixture(path))
    mutate(fixture)
    return IntakeAgent(llm=FixtureLLMClient(fixture)), fixture


def _run(agent: IntakeAgent, fixture: dict[str, Any], review: list[str] | None) -> Any:
    return agent.run_scripted(
        stakeholder_id=fixture["stakeholder_id"],
        session_id=fixture["session_id"],
        domain=fixture.get("domain", "pc_claims"),
        initial_problem=fixture.get("initial_problem"),
        interview_answers=answers_from_fixture(fixture),
        review_responses=review or review_sequence_from_fixture(fixture),
    )


@pytest.mark.parametrize("mutate, review", CHANNELS)
def test_a_reply_with_a_wide_integer_ends_the_run_with_the_intake_error_and_stores_nothing(
    subrogation_fixture_path: Path,
    mutate: Callable[[dict[str, Any]], None],
    review: list[str] | None,
) -> None:
    agent, fixture = _agent_and_fixture(subrogation_fixture_path, mutate)
    with pytest.raises(IntakeLLMError) as refusal:
        _run(agent, fixture, review)
    assert type(refusal.value) is IntakeLLMError
    # It is this refusal, not a later one that would have failed on any value in that place.
    assert "outside the range the checkpoint serializer carries" in str(refusal.value)
    config = {"configurable": {"thread_id": fixture["session_id"]}}
    # Whatever the checkpoint holds is what was stored before the refused step.
    assert str(WIDE) not in repr(agent.graph.get_state(config).values)


def test_the_unmodified_fixture_still_completes(subrogation_fixture_path: Path) -> None:
    agent, fixture = _agent_and_fixture(subrogation_fixture_path, lambda fixture: None)
    assert _run(agent, fixture, None).status == "COMPLETE"


@pytest.mark.parametrize("edge", ACCEPTED)
def test_an_edge_integer_in_a_real_field_still_completes_and_arrives(
    subrogation_fixture_path: Path, edge: int
) -> None:
    agent, fixture = _agent_and_fixture(subrogation_fixture_path, _set(HORIZON, edge))
    report = _run(agent, fixture, None)
    assert report.status == "COMPLETE"
    assert report.value_measurement_plan is not None
    assert report.value_measurement_plan.evaluation_horizon_months == edge


@pytest.mark.parametrize("value", REFUSED)
def test_the_same_field_one_step_past_the_edge_is_refused(
    subrogation_fixture_path: Path, value: int
) -> None:
    agent, fixture = _agent_and_fixture(subrogation_fixture_path, _set(HORIZON, value))
    with pytest.raises(IntakeLLMError) as refusal:
        _run(agent, fixture, None)
    assert "outside the range the checkpoint serializer carries" in str(refusal.value)


def _wide_value_in_the_object(draft: dict[str, Any]) -> None:
    draft["model_solution"]["x"] = WIDE


def _pairs_where_an_object_belongs(draft: dict[str, Any]) -> None:
    draft["model_solution"] = [[WIDE, "x"]]


def _live_agent(replies: list[str]) -> IntakeAgent:
    """The real ``AnthropicLLMClient`` and the real graph; only the SDK's ``messages.create`` is a
    fake that hands back the next scripted reply as the model's text."""
    import types

    from anthropic.types import TextBlock

    from model_project_constructor.agents.intake.anthropic_client import AnthropicLLMClient

    def create(**_kwargs: Any) -> Any:
        return types.SimpleNamespace(
            content=[TextBlock(text=replies.pop(0), type="text")], stop_reason=None
        )

    sdk = types.SimpleNamespace(messages=types.SimpleNamespace(create=create))
    return IntakeAgent(llm=AnthropicLLMClient(client=sdk))


QUESTION_REPLY = json.dumps({"question": "Q?", "believe_enough_info": True})


@pytest.mark.parametrize(
    "shape, where",
    [
        pytest.param(
            _wide_value_in_the_object, "['draft_fields']['model_solution']['x']", id="value"
        ),
        pytest.param(
            _pairs_where_an_object_belongs, "['draft_fields']['model_solution'][<key>]", id="key"
        ),
    ],
)
def test_the_live_client_over_a_faked_sdk_is_refused_by_both_routes(
    subrogation_fixture_path: Path, shape: Callable[[dict[str, Any]], None], where: str
) -> None:
    """A model that puts the integer in the object, or answers with a list of pairs where the
    prompt asked for an object (``dict(...)`` then makes it a key), ends the run with the intake
    error at the draft, not with the serializer's ``TypeError``."""
    draft = copy.deepcopy(load_fixture(subrogation_fixture_path)["draft"])
    shape(draft)
    agent = _live_agent([QUESTION_REPLY, json.dumps(draft)])
    with pytest.raises(IntakeLLMError) as refusal:
        agent.run_scripted(
            stakeholder_id="s",
            session_id="live",
            interview_answers=["a"],
            review_responses=["ACCEPT"],
        )
    assert str(refusal.value).startswith(f"draft_report: integer at {where} has 100 bits")


def test_the_same_faked_sdk_completes_when_nothing_is_wide(subrogation_fixture_path: Path) -> None:
    fixture = load_fixture(subrogation_fixture_path)
    agent = _live_agent(
        [QUESTION_REPLY, json.dumps(fixture["draft"]), json.dumps(fixture["governance"])]
    )
    report = agent.run_scripted(
        stakeholder_id="s", session_id="live", interview_answers=["a"], review_responses=["ACCEPT"]
    )
    assert report.status == "COMPLETE"


# --- layer 3: the two entry points that handle errors on their own -------------------------------


class _Faulty:
    """The fixture client, except that its ``at``-th ``method`` call misbehaves. With ``wide`` false
    it raises ``IntakeLLMError``: the twin, any other reply that cannot be used. With ``wide`` true
    it returns its reply with a wide integer where a model's reply can carry one."""

    def __init__(self, fixture: dict[str, Any], *, method: str, at: int, wide: bool) -> None:
        self._inner = FixtureLLMClient(fixture)
        self._method = method
        self._at = at
        self._wide = wide
        self._calls = 0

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
            return dataclasses.replace(result, question=WIDE)
        if isinstance(result, GovernanceClassification):
            return dataclasses.replace(result, regulatory_frameworks=[WIDE])
        return dataclasses.replace(result, estimated_value={"x": WIDE})

    def next_question(self, context: Any) -> Any:
        return self._call("next_question", context)

    def draft_report(self, context: Any) -> Any:
        return self._call("draft_report", context)

    def classify_governance(self, draft: Any) -> Any:
        return self._call("classify_governance", draft)

    def revise_report(self, draft: Any, feedback: str) -> Any:
        return self._call("revise_report", draft, feedback)


def _seen(call: Callable[[], Any]) -> tuple[Any, ...]:
    """What a caller of the store sees: the error's class, or what the snapshot reads."""
    try:
        snapshot = call()
    except Exception as exc:  # noqa: BLE001 - the class is what is compared
        return ("raises", type(exc).__name__)
    return (
        "reads",
        snapshot.phase,
        snapshot.status,
        snapshot.revision_cycles,
        snapshot.report is not None,
    )


def _after_a_failed_node(
    db_path: Path, fixture: dict[str, Any], *, method: str, at: int, wide: bool
) -> tuple[Any, ...]:
    """Drive the web UI's session store (a ``SqliteSaver``) through every answer and then a review
    that asks for a revision, until the step in which the faulty call raises ``IntakeLLMError``;
    return which step that was and what the store then shows and says."""
    from model_project_constructor.ui.intake.runner import IntakeSessionStore

    client = _Faulty(fixture, method=method, at=at, wide=wide)
    store = IntakeSessionStore(db_path=db_path, llm_factory=lambda _sid: client)
    try:
        store.start_session(stakeholder_id="alice", session_id="s")
        steps = [("answer", a) for a in answers_from_fixture(fixture)]
        steps.append(("review", "please revise"))
        failed_at = None
        for index, (kind, text) in enumerate(steps):
            try:
                getattr(store, kind)("s", text)
            except IntakeLLMError:
                failed_at = index
                break
        assert failed_at is not None, "no step failed"
        return (
            failed_at,
            _seen(lambda: store.get_snapshot("s")),
            _seen(lambda: store.answer("s", "again")),
            _seen(lambda: store.review("s", "again")),
        )
    finally:
        store.close()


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
    subrogation_fixture_path: Path, tmp_path: Path, method: str, at: int
) -> None:
    """What a session looks like after a node fails depends on the node, and is older than this
    change (``BACKLOG.md``, the Larkspur item): after the draft or a question the snapshot reads
    ``not_started`` and a further answer is refused; after the governance call every read of the
    session raises; after a revision the unrevised draft reads as the session's report. This test
    holds only that a refused wide integer leaves exactly what an ``IntakeLLMError`` for any other
    reason leaves at the same node, and no longer ends in the serializer's ``TypeError``."""
    fixture = copy.deepcopy(load_fixture(subrogation_fixture_path))
    twin = _after_a_failed_node(tmp_path / "twin.db", fixture, method=method, at=at, wide=False)
    refused = _after_a_failed_node(tmp_path / "wide.db", fixture, method=method, at=at, wide=True)
    assert refused == twin
    assert str(WIDE) not in repr(refused)


def test_the_pipeline_script_turns_the_refusal_into_a_failed_intake_report(
    subrogation_fixture_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Before the fix the saved reason read ``TypeError``; now it names the intake's own error."""
    import importlib.util

    from model_project_constructor.agents.intake import factory

    fixture = copy.deepcopy(load_fixture(subrogation_fixture_path))
    fixture["draft"]["estimated_value"]["x"] = WIDE
    wide_fixture = tmp_path / "wide.yaml"
    wide_fixture.write_text(yaml.safe_dump(fixture))
    monkeypatch.setattr(factory, "make_llm_client", lambda *a, **k: FixtureLLMClient(fixture))

    script = Path(__file__).resolve().parents[3] / "scripts" / "run_pipeline.py"
    spec = importlib.util.spec_from_file_location("_s317_run_pipeline_under_test", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    runner = module.build_intake_runner(
        llm_mode="both", fixture_path=str(wide_fixture), model="m", provider="anthropic"
    )
    report = runner()
    assert report.status == "DRAFT_INCOMPLETE"
    assert report.missing_fields == ["interview_aborted: IntakeLLMError"]
