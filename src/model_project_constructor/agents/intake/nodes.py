"""Intake Agent graph nodes.

Each node is a pure function over ``IntakeState`` and returns a delta dict.
Nodes that call ``interrupt()`` MUST NOT also call the LLM: on resume the
whole node re-executes from the top, so any pre-interrupt side effects fire
twice. We split plan-a-question (LLM, one-shot) from ask-user (interrupt only).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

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


def _store(delta: dict[str, Any], *, node: str) -> dict[str, Any]:
    """``delta``, once no integer in it is one the checkpoint serializer cannot carry.

    A node's delta goes into the graph's state, and LangGraph's msgpack serializer packs only a
    signed or unsigned 64-bit integer: it raises ``TypeError: Integer exceeds 64-bit range`` for
    anything else, out of the graph's own checkpoint and before any schema has looked at the
    value. A model's reply is JSON, which has no such limit, and nothing between the reply and the
    state bounded it. The live client coerces the text fields and not the draft's three free-form
    dicts, so a value in one of those can be wide; and it builds each with ``dict(...)``, so a
    reply that gives a list of pairs where an object belongs turns an integer into a *key*, which
    the serializer refuses too (the walk reads keys here, though not for the data report, whose
    JSON dump turns them into text). ``IntakeLLMClient`` is a protocol, so a client that coerces
    nothing (the fixture client) can put an integer in any field. Refusing here ends the run with
    ``IntakeLLMError``, the error a reply that cannot be parsed already gets, and nothing of the
    refused delta is stored. The message names the node and where the integer is and never prints
    it.

    Not read: an ``Enum``, dataclass, model or deque holding an integer, which no JSON reply and
    no YAML fixture can produce; and what else the serializer refuses that is not an integer (a
    lone-surrogate string, nesting about 250 levels deep). A reply with an integer of more than
    4,300 digits never gets this far: the live client's ``json.loads`` raises a plain
    ``ValueError`` first. Both are filed in ``BACKLOG.md`` (the Larkspur item). Found by Session
    315; the intake and data *reports* were bounded by Sessions 315 and 316 with ``CheckpointInt``
    and ``CheckpointDict``.
    """
    try:
        return refuse_wide_integers(delta, include_keys=True)
    except ValueError as exc:
        raise IntakeLLMError(f"{node}: {exc}") from exc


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
