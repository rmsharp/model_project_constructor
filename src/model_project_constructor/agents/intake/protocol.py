"""LLM boundary for the Intake Agent.

Mirrors the shape of the Data Agent's ``LLMClient`` protocol but is kept
*separate* on purpose: the two agents have no method overlap and the Phase 2B
refactor relies on the standalone data agent not knowing anything about the
main package. See architecture-plan §7.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

from model_project_constructor.agents.intake.state import QAPair

_T = TypeVar("_T")


@dataclass
class InterviewContext:
    """Read-only snapshot of the interview passed to the LLM."""

    stakeholder_id: str
    session_id: str
    domain: str
    initial_problem: str | None
    qa_pairs: list[QAPair]
    questions_asked: int


@dataclass
class NextQuestionResult:
    """Returned by :meth:`IntakeLLMClient.next_question`.

    ``believe_enough_info`` is the LLM's own judgement that it has gathered
    enough to draft the report. The agent still enforces the hard 20-question
    cap from §4.1 independently.
    """

    question: str
    believe_enough_info: bool


@dataclass
class DraftReportResult:
    """Business-section draft returned by :meth:`IntakeLLMClient.draft_report`.

    These are the fields that go into ``IntakeReport`` minus governance,
    metadata, and identity. ``model_solution``, ``estimated_value``, and
    ``value_measurement_plan`` are dict-shaped here and validated later when
    we build the Pydantic model. ``value_measurement_plan`` is optional at
    the draft layer (LLM may produce an empty plan during early interviews);
    the finalize node enforces a populated plan for ``COMPLETE`` status.
    """

    business_problem: str
    proposed_solution: str
    model_solution: dict[str, Any]
    estimated_value: dict[str, Any]
    missing_fields: list[str] = field(default_factory=list)
    value_measurement_plan: dict[str, Any] = field(default_factory=dict)


@dataclass
class GovernanceClassification:
    """Governance sub-prompt output — maps onto ``GovernanceMetadata``."""

    cycle_time: str
    cycle_time_rationale: str
    risk_tier: str
    risk_tier_rationale: str
    regulatory_frameworks: list[str]
    affects_consumers: bool
    uses_protected_attributes: bool


class IntakeLLMClient(Protocol):
    """Strategy for the intake agent's four LLM calls.

    Every call returns a fully-formed structured result. Parsing, retries, and
    error mapping live on the concrete side (``AnthropicLLMClient``); nodes
    treat this protocol as total.
    """

    def next_question(self, context: InterviewContext) -> NextQuestionResult: ...

    def draft_report(self, context: InterviewContext) -> DraftReportResult: ...

    def classify_governance(
        self, draft: DraftReportResult
    ) -> GovernanceClassification: ...

    def revise_report(
        self, draft: DraftReportResult, feedback: str
    ) -> DraftReportResult: ...


class IntakeLLMError(RuntimeError):
    """A response cannot be used: raised by concrete LLM clients when it cannot be parsed, and by
    the graph's ``_store`` when what it holds cannot be checkpointed (an integer past 64 bits, a
    lone surrogate, nesting past the serializer's limit). The interview and governance eval sweeps
    retry it; on exhaustion the interview sweep excludes the sample and the governance sweep
    scores it a non-agreement."""


def coerce_field(where: str, field_name: str, make: Callable[[Any], _T], value: Any) -> _T:
    """``make(value)``, the coercion of one field of a model's reply, or ``IntakeLLMError``.

    A reply is JSON a model wrote, so a field can have any shape: ``"model_solution": "text"``,
    ``null``, a number, a list of non-text. The builders coerce each field to the type the report
    wants (``dict(...)``, ``[str(x) for x in ...]``, ``str(...)``) and that raises ``TypeError``
    or ``ValueError`` for a shape it cannot take, and ``RecursionError`` for a value nested past
    what ``str()`` can print (Python 3.14 and later: ``json.loads`` reads about 116,000 levels and
    ``str()`` prints about 70,000; before 3.14 they fail at about the same depth, so a parsed reply
    never holds such a value). Nothing in the graph catches those, so they ended the run as a bare
    error, which an eval sweep (it retries and then scores or excludes an ``IntakeLLMError`` and
    lets anything else abort the run) did not take for a bad reply (Session 320, from
    ``BACKLOG.md``'s Larkspur item). What this changes is that class. The web UI and the CLI end a
    failed node of any kind as they always did, with an HTTP 500 and a traceback; both are filed.

    Only those three classes are translated, and only from this one call: a ``KeyError`` for a key
    the reply lacks is the builder's own, and anything else is a defect that should surface. The
    coercion itself is whatever the caller passes, so a shape the builder accepted before is
    accepted now, as the same value. The message names the part of the reply (``where``), the field
    and the Python type of the value (``str``, ``int``, ``NoneType``) and the class the coercion
    raised, never the value or the exception's text, because a reply can quote a token. The
    exception is chained as ``__cause__``, and its own text names a length, not content.
    """
    try:
        return make(value)
    except (TypeError, ValueError, RecursionError) as exc:
        raise IntakeLLMError(
            f"{where}: {field_name!r} has the wrong shape: got {type(value).__name__} "
            f"({type(exc).__name__})"
        ) from exc
