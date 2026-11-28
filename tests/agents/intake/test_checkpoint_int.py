"""The intake graph refuses an integer its checkpoint serializer cannot carry, from a reply.

The intake graph stores what a model's replies say in its state: the next question, the draft
(six fields, three of them free-form dicts), the governance block. LangGraph's msgpack
``JsonPlusSerializer`` carries only a 64-bit integer, and a reply is JSON, which has no limit, so a
reply holding ``10**30`` made the graph raise ``TypeError: Integer exceeds 64-bit range`` out of its
own checkpoint, before any schema ran (``BACKLOG.md``, the Larkspur item; found by Session 315,
fixed by Session 317). Measured on the unfixed tree with the fixture client, which hands the graph
what a fixture says as it is: **every one** of ten channels crashed (each of the draft's three
dicts, a draft's text field, ``missing_fields``, ``regulatory_frameworks``, a governance text
field, the question, and a revised draft), and the control completed. The live client coerces the
text fields and the lists of text with ``str`` and the booleans with ``bool``, so it can carry one
only in the three dicts; the check does not rely on that, because ``IntakeLLMClient`` is a protocol
and other clients exist (the fixture client is one).

Each node that stores a reply now passes what it is about to store through
``refuse_wide_integers`` and raises ``IntakeLLMError``, the error a reply that cannot be parsed
already ends the run with, so every entry point treats it as it treats any bad reply. The first
layer of tests runs each node against a fake client, for every field of the reply type that node
stores; the field list is read from the dataclass, so a field added later gets a case. The second
layer runs the real graph. The third runs the two entry points that have their own handling.

The walk itself (what it reads, how deep, how it fails) is tested where it lives, in
``tests/data_agent_package/test_checkpoint_int.py``.
"""

from __future__ import annotations

import copy
import dataclasses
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


@pytest.mark.parametrize("value", ACCEPTED)
@pytest.mark.parametrize("node, good, run, name, annotation", CASES)
def test_the_edges_of_the_range_are_stored_as_they_came(
    node: str, good: Any, run: Run, name: str, annotation: Any, value: int
) -> None:
    reply = dataclasses.replace(good, **{name: _shape(annotation, value)})
    delta = run(reply)
    assert _carries(delta)
    assert _carries_the_value(delta, value)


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

#: The ten channels Session 317 measured crashing on the unfixed tree, and the revised draft.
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
    with pytest.raises(IntakeLLMError):
        _run(agent, fixture, None)


# --- layer 3: the two entry points that handle errors on their own -------------------------------


def _what_a_session_looks_like_after_the_draft_is_refused(
    db_path: Path, fixture: dict[str, Any]
) -> tuple[str, str, str]:
    """Drive the web UI's store to the answer that triggers the draft, which raises
    ``IntakeLLMError``; return the phase its snapshot then reads, what a second answer is told, and
    the snapshot's text."""
    from model_project_constructor.ui.intake.runner import IntakeSessionStore, InvalidPhaseError

    store = IntakeSessionStore(db_path=db_path, llm_factory=lambda _sid: FixtureLLMClient(fixture))
    try:
        store.start_session(stakeholder_id="alice", session_id="s")
        answers = answers_from_fixture(fixture)
        for answer in answers[:-1]:
            assert store.answer("s", answer).phase == "question"
        with pytest.raises(IntakeLLMError):
            store.answer("s", answers[-1])
        snapshot = store.get_snapshot("s")
        with pytest.raises(InvalidPhaseError) as again:
            store.answer("s", answers[-1])
        return snapshot.phase, str(again.value), repr(snapshot)
    finally:
        store.close()


def test_the_session_store_leaves_a_refused_draft_as_it_leaves_a_malformed_one(
    subrogation_fixture_path: Path, tmp_path: Path
) -> None:
    """The web UI keeps its state in a ``SqliteSaver``. A node that fails leaves the checkpoint
    before that node (here: seven answers stored, ``draft_report`` next) and the snapshot reads
    ``not_started``, whatever the reply was; that is older than this change and filed in
    ``BACKLOG.md``. What this test holds is that a wide integer ends the same way a reply with a
    missing key does, and no longer in the serializer's ``TypeError``."""
    wide = copy.deepcopy(load_fixture(subrogation_fixture_path))
    wide["draft"]["estimated_value"]["x"] = WIDE
    malformed = copy.deepcopy(load_fixture(subrogation_fixture_path))
    del malformed["draft"]["model_solution"]

    after_wide = _what_a_session_looks_like_after_the_draft_is_refused(tmp_path / "wide.db", wide)
    after_malformed = _what_a_session_looks_like_after_the_draft_is_refused(
        tmp_path / "malformed.db", malformed
    )
    assert after_wide[:2] == after_malformed[:2]
    assert str(WIDE) not in after_wide[2]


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
