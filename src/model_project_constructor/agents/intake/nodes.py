"""Intake Agent graph nodes.

Each node is a pure function over ``IntakeState`` and returns a delta dict.
Nodes that call ``interrupt()`` MUST NOT also call the LLM: on resume the
whole node re-executes from the top, so any pre-interrupt side effects fire
twice. We split plan-a-question (LLM, one-shot) from ask-user (interrupt only).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import interrupt

# The check lives in the standalone data-agent package, which cannot import this one (see its module
# docstring); this package depends on it already, so the intake agent reads it from there instead of
# holding a second copy of a walk that package's tests cover.
from model_project_constructor_data_agent.schemas import refuse_wide_integers

from model_project_constructor.agents.intake.protocol import (
    DraftReportResult,
    GovernanceClassification,
    IntakeLLMClient,
    IntakeLLMError,
    InterviewContext,
)
from model_project_constructor.agents.intake.state import (
    MAX_QUESTIONS,
    MAX_REVISIONS,
    IntakeState,
)
from model_project_constructor.schemas.v1.intake import (
    EstimatedValue,
    GovernanceMetadata,
    IntakeReport,
    ModelSolution,
    QAPair,
    ValueMeasurementPlan,
)

REVIEW_ACCEPT_TOKENS = {"accept", "yes", "approve", "approved", "ok", "looks good"}


def _context(state: IntakeState) -> InterviewContext:
    return InterviewContext(
        stakeholder_id=state["stakeholder_id"],
        session_id=state["session_id"],
        domain=state.get("domain", "pc_claims"),
        initial_problem=state.get("initial_problem"),
        qa_pairs=list(state.get("qa_pairs", [])),
        questions_asked=state.get("questions_asked", 0),
    )


#: What both of the graph's savers (``MemorySaver``, and the web UI's ``SqliteSaver``) write state
#: with, unless one is built with another; ``_store`` asks it.
_CHECKPOINT_SERDE = JsonPlusSerializer()


def _as_checkpointed(delta: dict[str, Any]) -> dict[str, Any]:
    """``delta`` inside an envelope of two containers, the depth the savers write a draft at.

    Two is measured, not read from a source: the deepest nesting either saver carries inside a
    stored draft is 250 levels, against 252 for the delta alone (langgraph-checkpoint 2.1.2,
    ``MemorySaver`` and ``SqliteSaver`` alike). What binds is not the path the keys below name. It
    is the pending-interrupt payload ``await_review`` builds (``interrupt({..., "draft_fields":
    ...})``, which both savers write) and, on ``MemorySaver``, the checkpoint metadata's
    ``writes[node]``; ``SqliteSaver.put`` of the checkpoint itself is one level shallower and does
    not bind. The keys are labels. The figure therefore depends on the shape of that interrupt
    payload in this file, and
    ``test_the_check_refuses_exactly_the_nesting_the_checkpoint_would_crash_on`` measures it again,
    per saver, on whatever is installed, and goes red when a release or an edit of ``await_review``
    moves it.
    """
    return {"checkpoint": {"channel_values": delta}}


def _why(exc: Exception) -> str:
    """The serializer's own words for refusing: its class and message, bounded, never raising.

    The serializer names the kind of refusal ("string contains surrogates", "Recursion limit
    reached", a type it cannot pack) and not the value, so this prints no text of the reply.
    """
    try:
        text = str(exc)
    except Exception:  # noqa: BLE001 - the reason for a refusal must not become the error
        text = "unprintable"
    return f"{type(exc).__name__}: {text[:200]}"


#: What a refusal says it found. The message never carries the dict's own content: not the function
#: it names, the variable it reads, or what it holds.
_ENCODING = "a dict shaped like the checkpoint library's own object encoding"


def _key_as_written(key: Any) -> Any:
    """``key`` as the checkpoint's JSON writer will have left it.

    ``JsonPlusSerializer.dumps`` ends in ``.encode("utf-8", "ignore")``, which drops a lone
    surrogate, so a key given as ``"l\\ud800c"`` is stored as ``"lc"`` and read back as the marker.
    ormsgpack 1.12 (the lock) refuses a surrogate in a key before that, but 1.10 and 1.11, which
    the declared range allows, fall back to JSON for it (found by Session 319's review). Only a
    key that is not ASCII can differ, so the common key is not touched.
    """
    if isinstance(key, str) and not key.isascii():
        return key.encode("utf-8", "ignore").decode("utf-8")
    return key


def _is_encoded_object(node: Mapping[Any, Any]) -> bool:
    """Whether ``node`` has the two marker keys of the checkpoint library's object encoding, with
    the version number the library reads.

    ``JsonPlusSerializer``'s JSON reader acts on ``{"lc": 2, "type": "constructor", ...}`` (it
    imports the module ``id`` names and calls the function with the dict's own ``args`` and
    ``kwargs``), and the ``langchain-core`` reviver behind it acts on ``{"lc": 1, ...}``:
    ``"secret"`` reads an environment variable, ``"not_implemented"`` raises, and
    ``"constructor"`` builds a ``langchain-core`` object or raises. They compare with ``==``, so
    ``True``, ``1.0`` and ``2.0`` count as 1 and 2, and so they do here. A key is read as the
    writer will leave it (``_key_as_written``).

    The test is on the two keys and not on the three ``type`` strings it knows today, and not on
    ``id``: a dict with no ``id``, or a ``type`` the reader does not know, is refused as well. That
    is deliberate over-refusal of a shape no reply has a reason to carry, and a library that adds a
    ``type`` tomorrow cannot reopen this by doing so. ``test_revivable_dicts.py`` holds it to what
    the installed reader acts on, over a grid of shapes, rather than to this docstring.
    """
    has_type = False
    versions: list[Any] = []
    for key, value in node.items():
        name = _key_as_written(key)
        if name == "type":
            has_type = True
        elif name == "lc":
            versions.append(value)
    return has_type and any(version == 1 or version == 2 for version in versions)


def _refuse_revivable_dicts(delta: Mapping[str, Any]) -> None:
    """Raise ``ValueError`` if a channel of ``delta`` holds, at any depth, a dict in the checkpoint
    library's object encoding (see ``_is_encoded_object``), naming the channel.

    It reads dicts and other mappings, lists, tuples and sets. An object that only holds a dict
    once the serializer has encoded it (a ``deque``, a dataclass, a model) is not read: no JSON
    reply and no YAML fixture makes one, a custom ``IntakeLLMClient`` can, and the web UI's inert
    saver is what covers that. The walk is iterative, so a fixture nested past any stack cannot
    make it raise ``RecursionError``. It reads each container once, so a shared sub-structure (a
    diamond of ``2**60`` paths) or a cycle cannot make it run long or forever, and it keeps what it
    has read alive until it returns, as ``refuse_wide_integers`` does, because an ``id`` can be
    reused once its object is freed. A dict key is not read as a value: a key cannot be a dict.
    """
    for channel, value in delta.items():
        read: dict[int, Any] = {}
        stack: list[Any] = [value]
        while stack:
            node = stack.pop()
            if isinstance(node, Mapping):
                if id(node) in read:
                    continue
                read[id(node)] = node
                if _is_encoded_object(node):
                    raise ValueError(
                        f"{channel} holds {_ENCODING} (keys 'lc' and 'type'), which a saver that "
                        "revives such dicts, as SqliteSaver does when it reads a checkpoint back, "
                        "would turn into a call or an error"
                    )
                stack.extend(node.values())
            elif isinstance(node, (list, tuple, set, frozenset)):
                if id(node) in read:
                    continue
                read[id(node)] = node
                stack.extend(node)


def _store(delta: dict[str, Any], *, node: str) -> dict[str, Any]:
    """``delta``, once the checkpoint serializer is known to carry it.

    A node's delta goes into the graph's state, and LangGraph's msgpack serializer refuses a good
    deal that a model's reply, which is JSON, can hold: an integer outside a signed or unsigned
    64-bit one (``TypeError: Integer exceeds 64-bit range``), a string holding a lone surrogate
    (a JSON escape such as ``"\\ud800"`` that is not half of a pair: ``string contains
    surrogates``), and nesting past about 250 levels (``Recursion limit reached``). It raises out
    of the graph's own checkpoint, before any schema has looked at the value, and an eval sweep
    that sees a ``TypeError`` aborts where it retries an ``IntakeLLMError``. Refusing here ends the
    run with ``IntakeLLMError``, the error a reply that cannot be parsed already gets, and nothing
    of the refused delta is stored.

    There are three steps and the third is the rule. The first, ``refuse_wide_integers``, names an
    integer: where it is (dict keys included, since the live client builds each free-form dict
    with ``dict(...)``, so a reply that gives a list of pairs where an object belongs turns the
    first of each pair into a key) and how many bits it has, never its digits. The second,
    ``_refuse_revivable_dicts``, is about a *read*, not a write: it names the channel that holds a
    dict in the checkpoint library's own object encoding (``lc`` and ``type`` keys), which
    ``SqliteSaver`` turns back into a function call, an environment read or an error when it reads
    the checkpoint's metadata (found by Session 318's review, closed by Session 319; the web UI's
    saver is also made inert, in ``ui/intake/saver.py``, and this step covers a caller who builds
    the graph with a saver of their own). The third asks the serializer itself, with the delta
    placed as the savers write a draft, so nothing here lists what it refuses: a list is how
    Sessions 315 to 317 each left a place out. It is as wide as the serializer's own msgpack path,
    an ``Enum``, dataclass, model or deque holding an integer included, and its message names the
    node and the serializer's reason, not where.

    What it does not cover (each filed in ``BACKLOG.md``, the Larkspur item): a saver built with
    another serializer; the other consumer of the same delta, ``SqliteSaver``'s JSON dump of each
    write into the checkpoint's metadata, which refuses a dict key that is not text, a number, a
    bool or ``None`` and a ``memoryview`` (a YAML fixture's date key makes one; no JSON reply
    can); the ``question`` channel, which ``ask_user`` stores again inside its own interrupt
    payload two levels deeper than the envelope allows, so a question that is itself nested is let
    through up to two levels early (a YAML fixture only: the live client makes it text); an
    installed serializer older than the one this was measured on (before langgraph-checkpoint
    2.0.22 or ormsgpack 1.12 a lone surrogate is dropped, not refused, and with checkpoint 2.1.2
    beside ormsgpack 1.10 or 1.11 the graph still crashes in the interrupt payload, which this
    cannot see); the part of a reply that is not stored (the live client keeps six draft fields and
    drops the rest); and a reply the client cannot read at all, which ``_extract_json`` refuses (an
    integer of more than 4,300 digits, nesting past ``json.loads``' own limit). The third step asks
    what the serializer *carries*, not what its reader does with it, which is why the second step
    exists; a reader other than ``JsonPlusSerializer``'s (a saver whose reader runs something else
    on a stored dict) is not asked about. The website agent's graph takes a ``checkpointer`` too
    and has no such check; nothing in this repository gives it a ``SqliteSaver``, but its
    docstring invites one (filed in ``BACKLOG.md``; the data agent's graph takes none). Found by
    Session 315; the intake and data *reports* were bounded by Sessions 315 and 316 with
    ``CheckpointInt`` and ``CheckpointDict``.
    """
    try:
        refuse_wide_integers(delta, include_keys=True)
    except ValueError as exc:
        raise IntakeLLMError(f"{node}: {exc}") from exc
    try:
        _refuse_revivable_dicts(delta)
    except ValueError as exc:
        raise IntakeLLMError(f"{node}: {exc}") from exc
    try:
        _CHECKPOINT_SERDE.dumps_typed(_as_checkpointed(delta))
    except Exception as exc:  # noqa: BLE001 - whatever the serializer refuses, the saver would
        raise IntakeLLMError(
            f"{node}: the checkpoint serializer cannot carry this reply ({_why(exc)})"
        ) from exc
    return delta


def make_nodes(llm: IntakeLLMClient) -> dict[str, Any]:
    """Build the callable nodes bound to a given LLM client."""

    def plan_next_question(state: IntakeState) -> dict[str, Any]:
        result = llm.next_question(_context(state))
        return _store(
            {
                "pending_question": result.question,
                "believe_enough_info": result.believe_enough_info,
            },
            node="plan_next_question",
        )

    def ask_user(state: IntakeState) -> dict[str, Any]:
        question = state.get("pending_question") or ""
        answer = interrupt(
            {
                "kind": "question",
                "question": question,
                "question_number": state.get("questions_asked", 0) + 1,
            }
        )
        if not isinstance(answer, str):
            answer = str(answer)
        qa_pairs = list(state.get("qa_pairs", []))
        qa_pairs.append({"question": question, "answer": answer})
        return {
            "qa_pairs": qa_pairs,
            "pending_question": None,
            "questions_asked": state.get("questions_asked", 0) + 1,
        }

    def evaluate_interview(state: IntakeState) -> dict[str, Any]:
        asked = state.get("questions_asked", 0)
        enough = state.get("believe_enough_info", False)
        complete = enough or asked >= MAX_QUESTIONS
        return {"interview_complete": complete}

    def draft_report_node(state: IntakeState) -> dict[str, Any]:
        draft = llm.draft_report(_context(state))
        return _store({"draft_fields": _draft_to_dict(draft)}, node="draft_report")

    def classify_governance_node(state: IntakeState) -> dict[str, Any]:
        draft_fields = state.get("draft_fields") or {}
        draft = _dict_to_draft(draft_fields)
        gov = llm.classify_governance(draft)
        return _store({"governance_fields": _governance_to_dict(gov)}, node="classify_governance")

    def await_review(state: IntakeState) -> dict[str, Any]:
        response = interrupt(
            {
                "kind": "review",
                "draft_fields": state.get("draft_fields"),
                "governance_fields": state.get("governance_fields"),
                "revision_cycles": state.get("revision_cycles", 0),
            }
        )
        if not isinstance(response, str):
            response = str(response)
        accepted = response.strip().lower() in REVIEW_ACCEPT_TOKENS
        return {"review_response": response, "review_accepted": accepted}

    def revise_node(state: IntakeState) -> dict[str, Any]:
        draft_fields = state.get("draft_fields") or {}
        draft = _dict_to_draft(draft_fields)
        feedback = state.get("review_response") or ""
        revised = llm.revise_report(draft, feedback)
        # Refuse a revised draft before paying for a governance call on it.
        draft_delta = _store({"draft_fields": _draft_to_dict(revised)}, node="revise")
        # Governance must be re-derived from the revised draft.
        gov = llm.classify_governance(revised)
        return {
            **draft_delta,
            **_store(
                {
                    "governance_fields": _governance_to_dict(gov),
                    "revision_cycles": state.get("revision_cycles", 0) + 1,
                },
                node="revise",
            ),
        }

    def finalize_node(state: IntakeState) -> dict[str, Any]:
        asked = state.get("questions_asked", 0)
        accepted = state.get("review_accepted", False)
        revisions = state.get("revision_cycles", 0)

        draft_fields = state.get("draft_fields") or {}

        missing: list[str] = list(draft_fields.get("missing_fields") or [])
        if (
            asked >= MAX_QUESTIONS
            and not state.get("believe_enough_info", False)
            and "questions_cap_reached" not in missing
        ):
            missing.append("questions_cap_reached")
        if (
            not accepted
            and revisions >= MAX_REVISIONS
            and "revision_cap_reached" not in missing
        ):
            missing.append("revision_cap_reached")
        # Plan §3.3: a COMPLETE IntakeReport must carry a value_measurement_plan
        # whose baseline_metric_name and evaluation_horizon_months are both
        # populated. Earlier draft cycles may omit the plan entirely; the
        # finalize node is the structural gate.
        vmp = draft_fields.get("value_measurement_plan") or {}
        if (
            (not vmp.get("baseline_metric_name") or not vmp.get("evaluation_horizon_months"))
            and "value_measurement_plan_incomplete" not in missing
        ):
            missing.append("value_measurement_plan_incomplete")

        status = "COMPLETE" if accepted and not missing else "DRAFT_INCOMPLETE"

        # Validate through Pydantic so downstream receivers can trust the
        # shape. We keep the validated report *out* of state (LangGraph
        # checkpointers serialize dicts cleanly; IntakeReport would need
        # custom codec support), and instead store the dicts and
        # reconstruct the report on demand via :func:`build_intake_report`.
        build_intake_report(state, status=status, missing=missing)

        return {"status": status, "missing_fields": missing}

    return {
        "plan_next_question": plan_next_question,
        "ask_user": ask_user,
        "evaluate_interview": evaluate_interview,
        "draft_report": draft_report_node,
        "classify_governance": classify_governance_node,
        "await_review": await_review,
        "revise": revise_node,
        "finalize": finalize_node,
    }


def route_after_evaluate(state: IntakeState) -> str:
    return "draft_report" if state.get("interview_complete") else "plan_next_question"


def route_after_review(state: IntakeState) -> str:
    if state.get("review_accepted", False):
        return "finalize"
    if state.get("revision_cycles", 0) >= MAX_REVISIONS:
        return "finalize"
    return "revise"


# --- helpers: dataclass ↔ dict round trips ------------------------------------


def _draft_to_dict(draft: DraftReportResult) -> dict[str, Any]:
    return {
        "business_problem": draft.business_problem,
        "proposed_solution": draft.proposed_solution,
        "model_solution": dict(draft.model_solution),
        "estimated_value": dict(draft.estimated_value),
        "value_measurement_plan": dict(draft.value_measurement_plan),
        "missing_fields": list(draft.missing_fields),
    }


def _dict_to_draft(d: dict[str, Any]) -> DraftReportResult:
    return DraftReportResult(
        business_problem=d["business_problem"],
        proposed_solution=d["proposed_solution"],
        model_solution=dict(d["model_solution"]),
        estimated_value=dict(d["estimated_value"]),
        missing_fields=list(d.get("missing_fields") or []),
        value_measurement_plan=dict(d.get("value_measurement_plan") or {}),
    )


def _governance_to_dict(gov: GovernanceClassification) -> dict[str, Any]:
    return {
        "cycle_time": gov.cycle_time,
        "cycle_time_rationale": gov.cycle_time_rationale,
        "risk_tier": gov.risk_tier,
        "risk_tier_rationale": gov.risk_tier_rationale,
        "regulatory_frameworks": list(gov.regulatory_frameworks),
        "affects_consumers": gov.affects_consumers,
        "uses_protected_attributes": gov.uses_protected_attributes,
    }


def build_intake_report(
    state: IntakeState,
    *,
    status: str,
    missing: list[str],
) -> IntakeReport:
    """Assemble + validate an ``IntakeReport`` from the final state.

    Raises :class:`IntakeLLMError` if the draft/governance produced by the
    LLM doesn't conform to the v1 schema — this preserves the
    fail-loud-at-boundary contract of §12.
    """

    draft_fields = state.get("draft_fields") or {}
    governance_fields = state.get("governance_fields") or {}
    try:
        model_solution = ModelSolution(**draft_fields["model_solution"])
        estimated_value = EstimatedValue(**draft_fields["estimated_value"])
        governance = GovernanceMetadata(**governance_fields)
        vmp_dict = draft_fields.get("value_measurement_plan") or {}
        value_measurement_plan = (
            ValueMeasurementPlan(**vmp_dict) if vmp_dict else None
        )
        return IntakeReport(
            status=status,  # type: ignore[arg-type]
            missing_fields=list(missing),
            business_problem=draft_fields["business_problem"],
            proposed_solution=draft_fields["proposed_solution"],
            model_solution=model_solution,
            estimated_value=estimated_value,
            value_measurement_plan=value_measurement_plan,
            governance=governance,
            stakeholder_id=state["stakeholder_id"],
            session_id=state["session_id"],
            created_at=datetime.now(UTC),
            questions_asked=state.get("questions_asked", 0),
            revision_cycles=state.get("revision_cycles", 0),
            qa_pairs=[
                QAPair(question=qa["question"], answer=qa["answer"])
                for qa in (state.get("qa_pairs") or [])
            ],
        )
    except Exception as exc:  # pragma: no cover - exercised via tests
        raise IntakeLLMError(
            f"Failed to build IntakeReport from draft/governance: {exc}"
        ) from exc
