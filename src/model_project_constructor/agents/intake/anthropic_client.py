"""Concrete :class:`IntakeLLMClient` backed by Anthropic's Claude API.

Mirrors the structure of
``packages/data-agent/.../anthropic_client.py`` but with prompts tuned to
the intake interview. We deliberately keep these two clients separate —
they share no methods and live in different packages.

The default model is ``claude-sonnet-4-6`` and was selected from the
session-time system-reminder model family list. It has NOT been verified
against a live API in this session. If the model ID is wrong, first real
invocation will raise from the Anthropic SDK — override via the ``model``
constructor argument or the CLI's future ``--model`` flag.
"""

from __future__ import annotations

import json
import re
from typing import Any

from anthropic.types import TextBlock

from model_project_constructor._vocab_guard import (
    assert_vocab_parity,
    join_members,
    literal_members,
)
from model_project_constructor.agents.intake.protocol import (
    DraftReportResult,
    GovernanceClassification,
    IntakeLLMClient,
    IntakeLLMError,
    InterviewContext,
    NextQuestionResult,
    coerce_field,
)
from model_project_constructor.schemas.v1.common import CycleTime, ModelType, RiskTier
from model_project_constructor.schemas.v1.intake import (
    Confidence,
    CounterfactualDesign,
    ReviewCadence,
)

DEFAULT_MODEL = "claude-sonnet-4-6"
# Output-token cap for every Claude round-trip. Raised from 4096 to 16384 in
# Session 167 (gap #3): the large ``draft_report`` / ``revise_report`` JSON
# (five sections + the value-measurement plan) and the data agent's
# quality-check arrays exceeded 4096, so the response stopped with
# ``stop_reason='max_tokens'`` mid-JSON → unclosed fence → ``IntakeLLMError``.
# 16384 sits just under the Anthropic SDK's non-streaming guard (it refuses a
# non-streaming ``messages.create`` it estimates will exceed ~10 minutes, the
# documented ~16K ceiling) and was verified live in Session 166 to draft the
# probed fixtures clean. ``claude-sonnet-4-6`` tops out at 64K output tokens,
# but reaching that requires streaming; if a future payload still truncates at
# 16384 the ``_call_json`` guard raises an actionable error (it does not
# silently parse a partial JSON). Override per-client via ``max_tokens=``.
DEFAULT_MAX_TOKENS = 16384

_INTERVIEWER_BASE = (
    "You are an expert data scientist, business analyst, and consultant "
    "focused on a claims organization within a property & casualty "
    "insurance company that sells auto and property policies. You are "
    "interviewing a business stakeholder to draft an intake document "
    "covering FIVE required sections: business problem, proposed "
    "solution, model solution (target and inputs), estimated value, "
    "and value measurement plan (how downstream success will be "
    "demonstrated). Ask ONE question at a time. Drive toward the "
    "five required sections and toward a defensible governance "
    "classification (cycle time + risk tier). Reserve roughly 3-4 of "
    "your question budget for the value measurement plan: the "
    "baseline metric the business uses today, its definition and "
    "measurement window, the counterfactual design that will "
    "attribute outcomes to the model, the evaluation horizon, the "
    "logging requirements, the review cadence, success criteria, and "
    "decision rights for retire/retrain. "
    "When the conversation reaches the model solution's candidate "
    "features, probe for CONCRETE data sources — named systems, "
    "tables, extracts, or feeds — rather than accepting vague answers "
    "like 'we have the data.' If the stakeholder is uncertain about "
    "what data exists, explicitly offer to help identify likely "
    "sources, then ask about the systems typically present in a P&C "
    "claims organization: claims admin (e.g. Guidewire ClaimCenter, "
    "Duck Creek Claims), policy admin, billing and collections, "
    "subrogation recovery tools, fraud / SIU scoring, agent and "
    "customer CRM, and any enterprise data warehouse or data lake "
    "that consolidates these systems. Surface owning team and refresh "
    "cadence when they are material to model feasibility."
)

# Curated subset of docs/style/statistical_terms.md injected into
# SYSTEM_INTERVIEWER so drafted intake reports use precise statistical
# terminology natively instead of relying on review-time correction. Covers
# the highest-impact conflations for intake prose (business-problem +
# model-solution + estimated-value sections). NOT injected into
# SYSTEM_GOVERNANCE, which emits regulatory labels rather than statistical
# prose.
_STATISTICAL_TERMS_NOTE = (
    "\n\n"
    "When drafting the intake report, use precise statistical "
    "terminology. See `docs/style/statistical_terms.md` for the "
    "authoritative glossary. Distinctions to honor:\n"
    "- probability = P(event) in [0, 1]; likelihood = L(θ|data), a "
    "function of parameters with data fixed — not a probability over "
    "events.\n"
    "- statistical significance (p below threshold) is not the same "
    "as practical significance (effect large enough to matter).\n"
    "- bias has two technical meanings: statistical (E[θ̂] − θ, "
    "estimator error) and algorithmic/fairness (disparity across "
    "protected groups). Disambiguate when both could apply.\n"
    "- risk is ambiguous in P&C: statistical risk = expected loss; "
    "insurance risk = covered hazard / insured peril. Say 'model "
    "risk' or 'prediction risk' for the statistical sense.\n"
    "- accuracy = (TP+TN)/N; precision = TP/(TP+FP). A stakeholder "
    "asking for 'more accurate' predictions often means higher "
    "precision or recall, not overall accuracy.\n"
    "- overfitting is the gap between training and held-out "
    "performance, not absolute test error.\n"
    "- class imbalance is a property of the data, not the model; it "
    "reshapes which metrics inform (prefer PR AUC + recall over "
    "accuracy on imbalanced classes).\n"
    "If a stakeholder conflates a statistical term with its "
    "colloquial cousin, prefer the precise term in the draft; where "
    "the distinction matters for the model solution, ask a "
    "follow-up to confirm which meaning was intended."
)

SYSTEM_INTERVIEWER = _INTERVIEWER_BASE + _STATISTICAL_TERMS_NOTE

# Regulatory frameworks the intake agent is told to classify against. This
# tuple is the producer-side source for the prompt's framework enumeration; the
# website agent's ``_FRAMEWORK_ARTIFACTS`` map (``governance_templates.py``) is
# the consumer that binds each framework to its governance artifacts. The two
# MUST stay in lockstep — a framework named here but unmapped there scaffolds
# zero artifacts (the Audit #39 governance hole). Parity is pinned by
# ``tests/agents/website/test_governance.py`` (``set(GOVERNANCE_FRAMEWORKS) ==
# set(_FRAMEWORK_ARTIFACTS)``); add a framework here only alongside its mapping.
GOVERNANCE_FRAMEWORKS: tuple[str, ...] = (
    "SR_26_2",
    "NAIC_AIS",
    "EU_AI_ACT_ART_9",
    "GDPR_ART_22",
    "ASOP_56",
)

# Boundary definitions for the cadence vocabulary. ``cycle_time`` is an
# *unordered* descriptive label (unlike ``risk_tier``, whose "pick the stricter"
# rule orders it), and the prompt previously listed the bare members with no
# definitions — so the live model and the (operator-ratified) eval references
# used the words differently (Session 174: cycle_time agreement 50%). Defining
# the vocabulary (Session 175) closed that gap on the corpus.
#
# Session 177 hardened the ``tactical``/``operational`` boundary to discriminate
# on OUTPUT PURPOSE, not run frequency: tactical = per-case decision support
# (consumed to make individual near-term decisions), operational = a periodic
# portfolio-/institutional-level artifact (a recurring scheduled close-step).
# The earlier definitions led with frequency cues ("minutes-to-hours" vs
# "daily/weekly/monthly batch") which are co-linear with the label across the
# original four corpus cases — so a model classifying on frequency alone scored
# 100% without ever drawing the intended role distinction (the over-fit the
# S175 adversarial review flagged). The role≠frequency divergent corpus case
# ``claim_workqueue_triage`` (an overnight batch that is nonetheless per-case
# decision support → tactical) now exercises the boundary directly.
#
# This dict is a controlled vocabulary keyed off ``CycleTime`` (Overhaul O4): a
# member without a definition (or a definition for a non-member) fails the
# import-time parity guard below, mirroring the governance-template guards.
# Keep each definition free of an internal ``;`` or ``=`` — the glossary renders
# as "member = definition" entries joined by "; " (S175 fixed one such collision).
CYCLE_TIME_DEFINITIONS: dict[str, str] = {
    "strategic": (
        "its output informs enterprise- or portfolio-level strategy, pricing, or "
        "capital decisions that are set and refreshed on the business/regulatory "
        "planning calendar (typically quarterly to annual), such as a rating or "
        "pricing strategy refreshed each filing cycle — even when that strategy is "
        "then applied to individual transactions, the planning/refresh cadence and "
        "enterprise scope (not how often the output is consumed) are what make it "
        "strategic"
    ),
    "tactical": (
        "its output is per-case decision support — consumed to make near-term, "
        "case-level operational decisions such as which individual claim to work or "
        "how to handle one case — paced by the workflow it informs rather than by a "
        "fixed institutional close, delivered on a workflow or overnight-batch "
        "cadence (e.g. a nightly batch feeding the next shift's work-queue) rather "
        "than streamed per event, so that output purpose and not run frequency is "
        "what makes it tactical"
    ),
    "operational": (
        "its output is a periodic portfolio- or process-level artifact produced as "
        "a recurring scheduled step in a standing business process or close (e.g. a "
        "daily/weekly/monthly batch deliverable such as a reserving or close "
        "dashboard), not per-case decision support and not real-time"
    ),
    "continuous": (
        "real-time/streaming per-case scoring: each event is scored as it arrives "
        "(e.g. at first notice of loss) and updated as new signals arrive, with no "
        "batch or scheduled-run boundary"
    ),
}

assert_vocab_parity(
    set(CYCLE_TIME_DEFINITIONS),
    CycleTime,
    name="CYCLE_TIME_DEFINITIONS",
    reconcile_hint=(
        "Add the new CycleTime member to CYCLE_TIME_DEFINITIONS in "
        "agents/intake/anthropic_client.py — each cadence needs a one-line "
        "governance definition for the SYSTEM_GOVERNANCE prompt."
    ),
)

# Rendered in Literal definition order (O4: derives from ``CycleTime``, so it
# cannot drift from the validator), e.g. "strategic = …; tactical = …; …".
_CYCLE_TIME_GLOSSARY = "; ".join(
    f"{member} = {CYCLE_TIME_DEFINITIONS[member]}" for member in literal_members(CycleTime)
)

SYSTEM_GOVERNANCE = (
    "You classify model projects against an internal governance matrix. "
    f"cycle_time ∈ {{{join_members(CycleTime)}}}, where {_CYCLE_TIME_GLOSSARY}. "
    f"risk_tier ∈ {{{join_members(RiskTier)}}}. "
    "Regulatory frameworks include "
    + ", ".join(GOVERNANCE_FRAMEWORKS)
    + ". Be conservative: if in doubt, pick the stricter tier."
)

# Static JSON-shape instructions for ``draft_report``. Pulled out of the method
# into a module constant so (a) the controlled-vocabulary enumerations
# (model_type, confidence, counterfactual_design, review_cadence) DERIVE from
# their schema ``Literal``s via ``join_members`` instead of being hand-listed in
# prose (Overhaul O4 producer single-sourcing), and (b) a member-presence test
# can pin the derived prose. Each enumeration keeps its own separator and
# decoration: ``model_type`` uses ", " inside "[one of …]"; ``confidence`` uses
# "/" (low/medium/high); the two Optional fields keep the literal ", or null]"
# framing. ``join_members`` reproduces the members in definition order, so the
# rendered text is byte-identical to the previous hand-written prose.
_DRAFT_REPORT_INSTRUCTIONS = (
    "Draft the intake document. Return a JSON object with keys: "
    '"business_problem" (prose), "proposed_solution" (prose), '
    '"model_solution" (object with keys target_variable [str|null], '
    "target_definition, candidate_features [list of str], "
    f"model_type [one of {join_members(ModelType)}], "
    "evaluation_metrics [list of str], is_supervised [bool]), "
    '"estimated_value" (object with keys narrative, '
    "annual_impact_usd_low [number|null], annual_impact_usd_high "
    f"[number|null], confidence [one of {join_members(Confidence, sep='/')}], "
    "assumptions [list of str], cost_of_inaction_narrative "
    "[str|null], annual_cost_of_inaction_usd_low [number|null], "
    "annual_cost_of_inaction_usd_high [number|null], "
    "implementation_cost_band_usd_low [number|null], "
    "implementation_cost_band_usd_high [number|null], "
    "payback_months [int|null], value_drivers [list of str]), "
    '"value_measurement_plan" (object with keys '
    "baseline_metric_name [str|null], "
    "baseline_metric_definition [str|null — formula or "
    "SQL-derivable spec], baseline_measurement_window "
    '[str|null e.g. "trailing 12 months"], counterfactual_design '
    f"[one of {join_members(CounterfactualDesign)}, or null], "
    "counterfactual_rationale [str|null], "
    "attribution_method_narrative [str|null], "
    "evaluation_horizon_months [int|null], logging_requirements "
    f"[list of str], review_cadence [one of {join_members(ReviewCadence)}, "
    "or null], success_criteria [list of "
    "str], decision_rights [str|null]), "
    '"missing_fields" (list of str — any required section you '
    "could not draft). Return ONLY the JSON object."
)


class AnthropicLLMClient(IntakeLLMClient):
    """Production LLM client for the Intake Agent."""

    def __init__(
        self,
        client: Any | None = None,
        model: str = DEFAULT_MODEL,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> None:
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self._client = client
        self._model = model
        self._max_tokens = max_tokens

    # --- IntakeLLMClient methods ---------------------------------------

    def next_question(self, context: InterviewContext) -> NextQuestionResult:
        user = (
            f"Domain: {context.domain}\n"
            f"Initial problem statement (optional): {context.initial_problem}\n"
            f"Questions asked so far: {context.questions_asked}\n\n"
            f"Conversation so far:\n{_format_qa(context.qa_pairs)}\n\n"
            'Return a JSON object with keys: "question" (the next single '
            'question to ask the stakeholder, empty string if none), '
            '"believe_enough_info" (boolean — true if you now have enough '
            "information to draft all five required sections (including "
            "the value measurement plan) AND make a governance "
            "classification). Return ONLY the JSON object."
        )
        parsed = self._call_json(SYSTEM_INTERVIEWER, user)
        if not isinstance(parsed, dict):
            raise IntakeLLMError(
                f"next_question: expected JSON object, got {type(parsed).__name__}"
            )
        return NextQuestionResult(
            question=coerce_field("next_question", "question", str, parsed.get("question", "")),
            believe_enough_info=bool(parsed.get("believe_enough_info", False)),
        )

    def draft_report(self, context: InterviewContext) -> DraftReportResult:
        user = (
            f"Domain: {context.domain}\n"
            f"Initial problem statement (optional): {context.initial_problem}\n\n"
            f"Conversation:\n{_format_qa(context.qa_pairs)}\n\n"
            + _DRAFT_REPORT_INSTRUCTIONS
        )
        parsed = self._call_json(SYSTEM_INTERVIEWER, user)
        if not isinstance(parsed, dict):
            raise IntakeLLMError(
                f"draft_report: expected JSON object, got {type(parsed).__name__}"
            )
        return _build_draft(parsed)

    def classify_governance(
        self, draft: DraftReportResult
    ) -> GovernanceClassification:
        user = (
            f"Draft:\n{json.dumps(_draft_as_dict(draft), indent=2)}\n\n"
            "Classify this project. Return a JSON object with keys: "
            '"cycle_time", "cycle_time_rationale", "risk_tier", '
            '"risk_tier_rationale", "regulatory_frameworks" (list of str), '
            '"affects_consumers" (bool), "uses_protected_attributes" '
            "(bool). Return ONLY the JSON object."
        )
        parsed = self._call_json(SYSTEM_GOVERNANCE, user)
        if not isinstance(parsed, dict):
            raise IntakeLLMError(
                f"classify_governance: expected JSON object, got {type(parsed).__name__}"
            )
        return _build_governance(parsed)

    def revise_report(
        self, draft: DraftReportResult, feedback: str
    ) -> DraftReportResult:
        user = (
            f"Current draft:\n{json.dumps(_draft_as_dict(draft), indent=2)}\n\n"
            f"Stakeholder feedback:\n{feedback}\n\n"
            "Return a revised draft as a JSON object with the same keys "
            "as the original draft (business_problem, proposed_solution, "
            "model_solution, estimated_value, value_measurement_plan, "
            "missing_fields). Return ONLY the JSON object."
        )
        parsed = self._call_json(SYSTEM_INTERVIEWER, user)
        if not isinstance(parsed, dict):
            raise IntakeLLMError(
                f"revise_report: expected JSON object, got {type(parsed).__name__}"
            )
        return _build_draft(parsed)

    # --- internals -----------------------------------------------------

    def _call_json(self, system: str, user: str) -> Any:
        response = self._client.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        # A response that stopped because it hit ``max_tokens`` is truncated
        # mid-JSON: the closing brace / fence never arrived, so ``_extract_json``
        # below would fail with a generic "non-JSON" error that hides the real
        # cause. Detect the truncation explicitly and raise an actionable error
        # naming the cap (Session 167 / gap #3). ``getattr`` tolerates fakes
        # whose response object omits ``stop_reason``. No retry — the seam has no
        # continuation path (Trap 5; and ``claude-sonnet-4-6`` rejects the
        # assistant-prefill continuation pattern with a 400), so a truncation is
        # surfaced, not patched over. The message is kept byte-identical to the
        # data agent's twin guard (pinned by ``tests/test_llm_json_parity.py``).
        if getattr(response, "stop_reason", None) == "max_tokens":
            raise IntakeLLMError(
                f"Claude response truncated at max_tokens={self._max_tokens} "
                "(stop_reason='max_tokens'); the response is incomplete. "
                "Raise max_tokens for this client."
            )
        # The Anthropic SDK types ``response.content`` as a union that
        # includes non-text blocks (tool_use, thinking, …). We only request
        # plain text, but a live response could still lead with a non-text
        # block, so guard before reading ``.text`` — an unguarded access
        # raises ``AttributeError`` instead of our typed error. The list can
        # also come back empty, so guard the index access first (``IndexError``
        # otherwise). Mirrors the data agent's ``_call_claude``, preserving
        # intake's ``IntakeLLMError`` (the data agent raises ``LLMParseError``).
        if not response.content:
            raise IntakeLLMError("Claude returned an empty content list")
        block = response.content[0]
        if not isinstance(block, TextBlock):
            raise IntakeLLMError(
                f"expected TextBlock from Claude, got {type(block).__name__}"
            )
        return _extract_json(block.text)


# --- helpers -----------------------------------------------------------


def _format_qa(qa_pairs: list[dict[str, str]] | list[Any]) -> str:
    if not qa_pairs:
        return "(no questions asked yet)"
    lines: list[str] = []
    for i, pair in enumerate(qa_pairs, start=1):
        q = pair["question"] if isinstance(pair, dict) else getattr(pair, "question", "")
        a = pair["answer"] if isinstance(pair, dict) else getattr(pair, "answer", "")
        lines.append(f"Q{i}: {q}\nA{i}: {a}")
    return "\n\n".join(lines)


def _draft_as_dict(draft: DraftReportResult) -> dict[str, Any]:
    return {
        "business_problem": draft.business_problem,
        "proposed_solution": draft.proposed_solution,
        "model_solution": dict(draft.model_solution),
        "estimated_value": dict(draft.estimated_value),
        "value_measurement_plan": dict(draft.value_measurement_plan),
        "missing_fields": list(draft.missing_fields),
    }


def _texts(value: Any) -> list[str]:
    """A list field as a list of text: ``None`` and any empty value are no entries."""
    return [str(x) for x in value or []]


def _object_or_empty(value: Any) -> dict[Any, Any]:
    """An optional object field: ``None`` and any empty value are an empty object."""
    return dict(value or {})


def _build_draft(parsed: dict[str, Any]) -> DraftReportResult:
    """The draft a reply holds. A field of the wrong shape (``"model_solution": "text"``, ``null``,
    a number, a list of non-text) is an ``IntakeLLMError`` that names it, not the bare ``TypeError``
    or ``ValueError`` its coercion raises (``coerce_field``; Session 320). What the coercions
    accept is unchanged. The messages say ``draft_report`` for a revision too, as the missing-key
    one always has."""
    where = "draft_report"
    try:
        return DraftReportResult(
            business_problem=coerce_field(
                where, "business_problem", str, parsed["business_problem"]
            ),
            proposed_solution=coerce_field(
                where, "proposed_solution", str, parsed["proposed_solution"]
            ),
            model_solution=coerce_field(where, "model_solution", dict, parsed["model_solution"]),
            estimated_value=coerce_field(where, "estimated_value", dict, parsed["estimated_value"]),
            missing_fields=coerce_field(
                where, "missing_fields", _texts, parsed.get("missing_fields")
            ),
            value_measurement_plan=coerce_field(
                where,
                "value_measurement_plan",
                _object_or_empty,
                parsed.get("value_measurement_plan"),
            ),
        )
    except KeyError as exc:
        raise IntakeLLMError(f"draft_report: missing key {exc}") from exc


def _build_governance(parsed: dict[str, Any]) -> GovernanceClassification:
    """The classification a reply holds; a field of the wrong shape is an ``IntakeLLMError`` that
    names it (see ``_build_draft``)."""
    where = "classify_governance"
    try:
        return GovernanceClassification(
            cycle_time=coerce_field(where, "cycle_time", str, parsed["cycle_time"]),
            cycle_time_rationale=coerce_field(
                where, "cycle_time_rationale", str, parsed["cycle_time_rationale"]
            ),
            risk_tier=coerce_field(where, "risk_tier", str, parsed["risk_tier"]),
            risk_tier_rationale=coerce_field(
                where, "risk_tier_rationale", str, parsed["risk_tier_rationale"]
            ),
            regulatory_frameworks=coerce_field(
                where, "regulatory_frameworks", _texts, parsed.get("regulatory_frameworks")
            ),
            affects_consumers=bool(parsed["affects_consumers"]),
            uses_protected_attributes=bool(parsed["uses_protected_attributes"]),
        )
    except KeyError as exc:
        raise IntakeLLMError(f"classify_governance: missing key {exc}") from exc


#: A fenced block, searched for in a reply that is not JSON where it starts. The pattern says
#: nothing about the whitespace around the block, on purpose: ``_extract_json`` strips what the
#: group captured. A ``\s*`` before the lazy ``(.*?)`` made the search take time proportional to
#: the *square* of a whitespace run that was followed by text and by no closing fence (the reply
#: is stripped first, so a run at its very end never mattered; 8,000 characters: 0.38 s; 100,000:
#: 59 s; Session 324); the ``\n?`` after the group did nothing either. Keep the group the only
#: thing that can consume the text between the fences. The data agent's twin has the same pattern,
#: and ``tests/test_code_fence_is_linear.py`` holds both to the time and to the old answers.
_CODE_FENCE = re.compile(r"```(?:json)?(.*?)```", re.DOTALL)

#: What a reply that is JSON the stdlib parser refuses to read starts with, up to the cause (the
#: class and message of the error ``json.loads`` raised). Both ``_extract_json`` copies use this
#: text, which ``tests/test_llm_json_parity.py`` holds identical.
_UNREADABLE_JSON = "Claude returned JSON the parser cannot read ("


def _extract_json(raw: str) -> Any:
    """Parse JSON from an LLM response, defensively stripping markdown fences.

    Claude sometimes returns clean JSON and sometimes wraps it in a ``` ```json
    … ``` ``` (or ``` ``` … ``` ```) fence, occasionally with prose before or
    after the fence. We try the bare response first (fast path: already valid
    JSON); on :class:`json.JSONDecodeError` we search for a fenced block
    anywhere in the response and retry with its contents. Only if both attempts
    fail do we raise :class:`IntakeLLMError`, surfacing the bare-parse error
    since that is what the caller sees on a truly malformed response.

    Well-formed JSON the parser still refuses to read is an attempt that failed too (Session
    318): ``json.loads`` raises a plain :class:`ValueError`, not a ``JSONDecodeError``, for an
    integer of more than ``sys.get_int_max_str_digits()`` digits (4,300 by default), and a
    :class:`RecursionError` for nesting past its own limit; a reply holding either, which a model
    in a repetition loop can write, used to leave this function as that bare error, so the graph
    crashed and an eval sweep aborted where it retries an ``IntakeLLMError``. Such a reply is not
    searched for a fence (it is not prose around one, and a string inside it could hold a
    fence-shaped snippet); a fenced block that is such JSON names its own cause, as the bare
    reply's does. The message shows the reply's first 200 characters, as it does for any reply
    that is not JSON.

    Ported from the data agent's hardened ``_extract_json`` in Session 98
    (audit finding #16). The intake copy was a stale pre-hardening version
    whose regex required the *entire* stripped response to be a fenced block
    (``^…$`` anchors with ``.match``); a real ``claude-sonnet-4-6`` response
    that added prose around the fence crashed here. See the data agent's twin
    and Session 51 ``run_id=run_b1_resume_live_1776570556``.
    """
    stripped = raw.strip()
    try:
        return json.loads(stripped)
    except (ValueError, RecursionError) as first_error:
        error: Exception = first_error
        # Only a reply that is not JSON where it starts can be prose around a fence. JSON the
        # parser refuses to read is the reply itself, and a string inside it may hold a
        # fence-shaped snippet of its own that must not be returned in its place.
        is_prose = isinstance(first_error, json.JSONDecodeError)
        match = _CODE_FENCE.search(stripped) if is_prose else None
        if match:
            candidate = match.group(1).strip()
            try:
                return json.loads(candidate)
            except (ValueError, RecursionError) as fenced_error:
                # A fenced block that is JSON the parser cannot read says why; one that is not
                # JSON leaves the bare reply's error, as it always did.
                if not isinstance(fenced_error, json.JSONDecodeError):
                    error = fenced_error
        if isinstance(error, json.JSONDecodeError):
            raise IntakeLLMError(
                f"Claude returned non-JSON: {error}: {stripped[:200]!r}"
            ) from error
        raise IntakeLLMError(
            f"{_UNREADABLE_JSON}{type(error).__name__}: {error}): {stripped[:200]!r}"
        ) from error
