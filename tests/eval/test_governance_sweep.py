"""Deterministic tests for the governance-agreement sweep's *statistics*.

Mirrors ``test_sql_sweep`` and ``test_interview_sweep``: a fake classifier stands
in for the live client, so the sampling, pooling and failure-classification logic
is exercised with zero API calls.

The load-bearing assertions are the ones the two pre-sweep call sites disagreed
about (Session 225):

* each case is sampled ``n_samples`` times and pooled — the discipline
  ``shadow_run`` and ``test_eval_live`` both already had, now single-sourced;
* a transient is retried up to the bound and, on recovery, costs nothing —
  ``shadow_run`` scored the first blip immediately and ``test_eval_live`` died
  on it;
* an exhausted ``IntakeLLMError`` is **scored** a non-agreement, so the pooled
  denominator never shrinks;
* an exhausted ``IntakeLLMError`` does **not** fabricate a laxer-tier miss —
  the zero-tolerance ``GOVERNANCE_LAXER_MISSES_MAX = 0`` bar must never be fed
  by a seam failure, which is the Session 219 shape that cost a cutover verdict;
* an exhausted **transport** error is **excluded** and counted, because no model
  output exists to judge and ``classify_governance``'s seam does not wrap SDK
  transport errors at all (``anthropic_client._call_json`` calls
  ``messages.create`` bare) — before this module one such error aborted the whole
  ~2.5-hour shadow run;
* a non-transient still propagates on the first attempt, unretried;
* every counter reaches the summary line, and every note carries ``str(exc)``;
* a prediction whose ``risk_tier`` is outside the four is a seam failure, not an abort
  (Session 323): retried, scored a non-agreement, never a laxer miss, never excluded, while a
  bad *reference* tier and the scorer itself stay loud.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, get_args

import anthropic
import httpx
import pytest

from model_project_constructor.agents.intake.protocol import (
    DraftReportResult,
    GovernanceClassification,
    IntakeLLMError,
)
from model_project_constructor.schemas.v1.common import RiskTier
from tests.eval.eval_corpus import GovernanceCase, load_governance_cases
from tests.eval.eval_scoring import is_laxer_tier, pass_rate, score_governance
from tests.eval.eval_thresholds import (
    GOVERNANCE_CYCLE_TIME_AGREEMENT_MIN,
    GOVERNANCE_LAXER_MISSES_MAX,
    RISK_TIER_STRICTNESS,
)
from tests.eval.governance_sweep import (
    GovernanceSweepResult,
    governance_sweep_summary,
    sweep_governance_agreement,
)
from tests.eval.interview_sweep import N_SAMPLES


def _draft(marker: str) -> DraftReportResult:
    return DraftReportResult(
        business_problem=marker,
        proposed_solution="s",
        model_solution={},
        estimated_value={},
    )


def _classification(
    *, cycle_time: str = "tactical", risk_tier: str = "tier_2_high"
) -> GovernanceClassification:
    return GovernanceClassification(
        cycle_time=cycle_time,
        cycle_time_rationale="",
        risk_tier=risk_tier,
        risk_tier_rationale="",
        regulatory_frameworks=[],
        affects_consumers=False,
        uses_protected_attributes=False,
    )


def _case(
    case_id: str = "c1", *, cycle_time: str = "tactical", risk_tier: str = "tier_2_high"
) -> GovernanceCase:
    """One authored case whose reference is exactly ``_classification()``'s default."""
    return GovernanceCase(
        case_id=case_id,
        draft=_draft(case_id),
        reference=_classification(cycle_time=cycle_time, risk_tier=risk_tier),
        provenance="authored for eval",
    )


# Constructed with a throwaway httpx request so the deterministic suite needs no
# API key — the same pattern ``test_sql_sweep`` uses. ``APITimeoutError`` is a
# subclass of ``APIConnectionError``.
def _req() -> httpx.Request:
    return httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def _timeout() -> anthropic.APITimeoutError:
    return anthropic.APITimeoutError(request=_req())


def _conn_error() -> anthropic.APIConnectionError:
    return anthropic.APIConnectionError(message="dropped", request=_req())


@dataclass
class _FakeClassifier:
    """A ``classify_governance``-shaped double recording every call it receives.

    ``error_times`` bounds how many *calls* raise: ``None`` means every call,
    ``1`` means only the first (so the retry recovers), ``0`` means none.
    ``error_sequence`` is the per-call form, needed to mix transient classes
    within one sample: entry *i* is raised on call *i*, ``None`` succeeds, and
    running off the end succeeds.
    """

    predicted: GovernanceClassification | None = None
    error: Exception | None = None
    error_times: int | None = None
    error_sequence: list[Exception | None] | None = None
    calls: list[str] = field(default_factory=list)

    def __call__(self, draft: DraftReportResult) -> GovernanceClassification:
        self.calls.append(draft.business_problem)
        if self.error_sequence is not None:
            idx = len(self.calls) - 1
            if idx < len(self.error_sequence):
                queued = self.error_sequence[idx]
                if queued is not None:
                    raise queued
        if self.error is not None and (
            self.error_times is None or len(self.calls) <= self.error_times
        ):
            raise self.error
        return self.predicted if self.predicted is not None else _classification()


@dataclass
class _ScriptedClassifier:
    """A ``classify_governance``-shaped double that plays one scripted outcome per call.

    Each entry is a classification to return or an exception to raise; running off the end
    repeats the last entry. Needed where one sample must see *different* outcomes on its
    attempts (a wrong tier, then a valid one), which ``_FakeClassifier`` cannot express.
    """

    script: list[GovernanceClassification | Exception]
    calls: list[str] = field(default_factory=list)

    def __call__(self, draft: DraftReportResult) -> GovernanceClassification:
        self.calls.append(draft.business_problem)
        step = self.script[min(len(self.calls), len(self.script)) - 1]
        if isinstance(step, Exception):
            raise step
        return step


# --- sampling -------------------------------------------------------------


def test_each_case_is_sampled_n_times() -> None:
    """The real corpus, sampled — 5 cases x N samples, pooled into one rate."""
    cases = load_governance_cases()
    classifier = _FakeClassifier()

    result = sweep_governance_agreement(cases, classifier, n_samples=5)

    assert len(classifier.calls) == len(cases) * 5
    assert len(result.cycle_matches) == len(cases) * 5


def test_n_samples_is_honoured_per_case() -> None:
    cases = [_case("a"), _case("b")]
    classifier = _FakeClassifier()

    sweep_governance_agreement(cases, classifier, n_samples=3)

    assert classifier.calls == ["a", "a", "a", "b", "b", "b"]


def test_a_matching_prediction_scores_agreement_and_no_laxer_miss() -> None:
    result = sweep_governance_agreement([_case()], _FakeClassifier(), n_samples=2)

    assert result.cycle_matches == [True, True]
    assert result.risk_acceptable == [True, True]
    assert result.laxer_misses == 0
    assert result.seam_failures == 0
    assert result.excluded_transient == 0


def test_a_disagreeing_cycle_time_scores_a_miss() -> None:
    classifier = _FakeClassifier(predicted=_classification(cycle_time="operational"))

    result = sweep_governance_agreement([_case()], classifier, n_samples=2)

    assert result.cycle_matches == [False, False]
    # risk_tier still agrees, so the diagnostic and the zero-tolerance count hold.
    assert result.risk_acceptable == [True, True]
    assert result.laxer_misses == 0


def test_a_laxer_tier_prediction_is_counted() -> None:
    """tier_3_moderate against a tier_2_high reference is strictly laxer."""
    classifier = _FakeClassifier(predicted=_classification(risk_tier="tier_3_moderate"))

    result = sweep_governance_agreement([_case()], classifier, n_samples=2)

    assert result.laxer_misses == 2
    assert result.risk_acceptable == [False, False]


def test_a_stricter_tier_prediction_is_not_a_miss() -> None:
    """The prompt instructs "pick the stricter tier if in doubt" (S173)."""
    classifier = _FakeClassifier(predicted=_classification(risk_tier="tier_1_critical"))

    result = sweep_governance_agreement([_case()], classifier, n_samples=2)

    assert result.laxer_misses == 0
    assert result.risk_acceptable == [True, True]


# --- transient policy -----------------------------------------------------


@pytest.mark.parametrize("exc_factory", [lambda: IntakeLLMError("blip"), _timeout, _conn_error])
def test_a_recovered_transient_costs_nothing(exc_factory: object) -> None:
    """One blip, then success: scored clean, with the retry visible."""
    classifier = _FakeClassifier(error=exc_factory(), error_times=1)  # type: ignore[operator]
    notes: list[str] = []

    result = sweep_governance_agreement(
        [_case()], classifier, n_samples=1, on_event=notes.append
    )

    assert result.cycle_matches == [True]
    assert result.seam_failures == 0
    assert result.excluded_transient == 0
    assert result.transient_retries == 1
    assert len(classifier.calls) == 2
    assert any("retrying" in note for note in notes)


def test_an_exhausted_seam_error_is_scored_not_excluded() -> None:
    """The denominator must not shrink — see the module docstring's argument."""
    classifier = _FakeClassifier(error=IntakeLLMError("unparseable"))
    notes: list[str] = []

    result = sweep_governance_agreement(
        [_case()], classifier, n_samples=2, on_event=notes.append
    )

    assert result.cycle_matches == [False, False]
    assert result.risk_acceptable == [False, False]
    assert result.seam_failures == 2
    assert result.excluded_transient == 0
    # 2 samples x (1 attempt + 2 retries)
    assert len(classifier.calls) == 6
    assert result.transient_retries == 4
    assert any("non-agreement" in note for note in notes)


def test_an_exhausted_seam_error_does_not_fabricate_a_laxer_miss() -> None:
    """The zero-tolerance bar must never be fed by a seam failure (S219).

    A sample that produced no classification produced no *tier*, so counting it
    a laxer miss would convert one blip into a NO-GO on a bar whose maximum is 0
    — precisely the pathology this whole item exists to remove.
    """
    classifier = _FakeClassifier(error=IntakeLLMError("unparseable"))

    result = sweep_governance_agreement([_case()], classifier, n_samples=5)

    assert result.seam_failures == 5
    assert result.laxer_misses == 0


def test_an_exhausted_transport_error_is_excluded_not_scored() -> None:
    """No model output exists to judge, so scoring one would measure the network."""
    classifier = _FakeClassifier(error=_timeout())
    notes: list[str] = []

    result = sweep_governance_agreement(
        [_case()], classifier, n_samples=2, on_event=notes.append
    )

    assert result.cycle_matches == []
    assert result.risk_acceptable == []
    assert result.seam_failures == 0
    assert result.excluded_transient == 2
    assert result.laxer_misses == 0
    assert any("excluded" in note for note in notes)


def test_a_scored_failure_wins_over_an_exclusion_within_one_sample() -> None:
    """Mixed evidence is scored, never excluded (the ``sql_sweep`` rule).

    A sample that raised ``IntakeLLMError`` and then timed out has *produced
    judgeable output*, so excluding it would drop a real model-quality
    observation from the denominator.
    """
    classifier = _FakeClassifier(
        error_sequence=[IntakeLLMError("bad json"), _timeout(), _timeout()]
    )

    result = sweep_governance_agreement([_case()], classifier, n_samples=1)

    assert result.seam_failures == 1
    assert result.excluded_transient == 0
    assert result.cycle_matches == [False]


def test_a_scored_failure_wins_in_either_order() -> None:
    """The scored class landing *last* must win too, not just landing first.

    ``scored_exc`` is kept separate from ``last_exc`` precisely so a mixed
    sequence names the failure being scored rather than whichever error happened
    to land last. With the scored error in the middle, reading only the last
    attempt would excluded this sample instead of scoring it.
    """
    classifier = _FakeClassifier(
        error_sequence=[_timeout(), IntakeLLMError("bad json"), _timeout()]
    )
    notes: list[str] = []

    result = sweep_governance_agreement(
        [_case()], classifier, n_samples=1, on_event=notes.append
    )

    assert result.seam_failures == 1
    assert result.excluded_transient == 0
    assert result.cycle_matches == [False]
    # The terminal note names the scored exception, not the timeout that landed last.
    terminal = notes[-1]
    assert "IntakeLLMError" in terminal
    assert "bad json" in terminal
    assert "non-agreement" in terminal


def test_the_exclusion_path_spends_and_reports_its_retries() -> None:
    """``transient_retries`` was asserted on the scored and recovered paths only."""
    classifier = _FakeClassifier(error=_timeout())

    result = sweep_governance_agreement([_case()], classifier, n_samples=2)

    assert result.excluded_transient == 2
    # 2 samples x 2 retries each, and 2 x 3 attempts spent.
    assert result.transient_retries == 4
    assert len(classifier.calls) == 6


def test_the_default_sample_count_is_the_shared_n_samples() -> None:
    """The live gate passes no ``n_samples``, so this default *is* its denominator.

    ``N_SAMPLES`` is single-sourced in ``interview_sweep`` and is the §3.4 N>=5
    floor; pinning it here means a change to that constant cannot silently move
    the governance gate's sample size.
    """
    classifier = _FakeClassifier()

    result = sweep_governance_agreement([_case()], classifier)

    assert N_SAMPLES >= 5
    assert len(classifier.calls) == N_SAMPLES
    assert len(result.cycle_matches) == N_SAMPLES


def test_a_non_transient_propagates_unretried() -> None:
    """A real harness bug must surface loudly, not be laundered into a rate."""
    classifier = _FakeClassifier(error=ValueError("harness bug"))

    with pytest.raises(ValueError, match="harness bug"):
        sweep_governance_agreement([_case()], classifier, n_samples=3)

    assert len(classifier.calls) == 1


def test_an_api_status_error_is_not_treated_as_transient() -> None:
    """``APIStatusError`` (4xx/5xx) is a *sibling* of ``APIConnectionError``.

    Auth failures, bad model ids and rate limits must abort, not be retried into
    a measured miss (FM #18) — the same rule both sibling sweeps apply.
    """
    status = anthropic.APIStatusError(
        "bad request",
        response=httpx.Response(400, request=_req()),
        body=None,
    )
    classifier = _FakeClassifier(error=status)

    with pytest.raises(anthropic.APIStatusError):
        sweep_governance_agreement([_case()], classifier, n_samples=3)

    assert len(classifier.calls) == 1


# --- invariants and reporting ---------------------------------------------


def test_the_two_per_sample_lists_stay_the_same_length() -> None:
    """``cycle_matches`` and ``risk_acceptable`` are both per-sample.

    They diverge from ``laxer_misses`` on a seam failure by design (see the
    module docstring), but never from each other. The sequence below **exhausts**
    the first sample (three consecutive seam errors) so the divergence is
    actually exercised: without a scored exhaustion in the run this test would
    pass on the clean path alone and prove nothing.
    """
    classifier = _FakeClassifier(
        error_sequence=[IntakeLLMError("x"), IntakeLLMError("x"), IntakeLLMError("x")]
    )

    result = sweep_governance_agreement([_case("a"), _case("b")], classifier, n_samples=2)

    assert result.seam_failures == 1
    assert len(result.cycle_matches) == len(result.risk_acceptable) == 4
    # The divergence itself: one sample is False in the diagnostic list while the
    # gated zero-tolerance count stays clean.
    assert result.risk_acceptable.count(False) == 1
    assert result.laxer_misses == 0


def test_total_exclusion_scores_zero_not_one() -> None:
    """An all-excluded sweep fails its bar rather than passing vacuously.

    ``CapabilityRate.rate`` is ``0.0`` when ``total`` is 0, so a provider whose
    every governance call timed out cannot clear the 0.90 gate on an empty
    denominator.
    """
    classifier = _FakeClassifier(error=_conn_error())

    result = sweep_governance_agreement([_case()], classifier, n_samples=3)

    rate = pass_rate("governance_cycle_time", result.cycle_matches)
    assert result.excluded_transient == 3
    assert not rate.meets(GOVERNANCE_CYCLE_TIME_AGREEMENT_MIN)


def test_summary_carries_every_counter_with_its_value() -> None:
    """Labels alone are not enough — a swapped or inverted value must fail here.

    Constructing the result directly (rather than running a sweep) does double
    duty: it is the tripwire proving every field added after the two lists still
    carries a default, which is what keeps this two-argument construction valid.
    """
    # The two fractions are deliberately DIFFERENT (2/3 vs 3/4). Giving them the
    # same value would make a swap of the two invisible — which is the exact
    # defect this test exists to catch, and which a mutation run caught here.
    # The unequal lengths are impossible for real sweep output and fine for a
    # directly-constructed result: this pins the formatter, not the invariant.
    result = GovernanceSweepResult(
        cycle_matches=[True, False, True],
        risk_acceptable=[True, True, True, False],
        laxer_misses=1,
        seam_failures=2,
        transient_retries=3,
        excluded_transient=4,
    )

    line = governance_sweep_summary(result)

    assert "governance_cycle_time 2/3" in line
    assert "risk_tier_acceptable 3/4" in line
    assert "laxer_misses 1" in line
    assert "seam_failures 2" in line
    assert "transient_retries 3" in line
    assert "excluded_transient 4" in line


def test_the_result_is_constructible_from_its_two_lists_alone() -> None:
    """Every counter carries a default; adding a required field would break this."""
    result = GovernanceSweepResult(cycle_matches=[True], risk_acceptable=[True])

    assert (result.laxer_misses, result.seam_failures) == (0, 0)
    assert (result.transient_retries, result.excluded_transient) == (0, 0)


def test_every_note_carries_the_exception_text_not_just_the_type() -> None:
    """Session 219's verdict-deciding event was unattributable without this.

    ``all``, not ``any``: the helper emits three distinct note kinds (retry,
    scored exhaustion, exclusion) and the docstring's rule is stated over every
    one of them. An ``any`` here would be satisfied by the terminal note alone
    and would not notice a retry note that dropped its message.
    """
    classifier = _FakeClassifier(error=IntakeLLMError("missing key 'risk_tier'"))
    notes: list[str] = []

    result = sweep_governance_agreement(
        [_case()], classifier, n_samples=1, on_event=notes.append
    )

    assert result.seam_failures == 1
    # 2 retry notes + 1 scored-exhaustion note, and every one names the message.
    assert len(notes) == 3
    assert all("missing key 'risk_tier'" in note for note in notes)


def test_the_exclusion_note_also_carries_the_exception_text() -> None:
    """The transport tier's terminal note is the other half of the same rule."""
    classifier = _FakeClassifier(error=_conn_error())
    notes: list[str] = []

    sweep_governance_agreement([_case()], classifier, n_samples=1, on_event=notes.append)

    excluded = [note for note in notes if "excluded" in note]
    assert len(excluded) == 1
    assert "dropped" in excluded[0]
    assert "APIConnectionError" in excluded[0]


def test_the_sweep_is_silent_without_an_event_sink() -> None:
    """``on_event`` defaults to a no-op, exactly as both sibling sweeps do."""
    classifier = _FakeClassifier(error=IntakeLLMError("bad"))

    result = sweep_governance_agreement([_case()], classifier, n_samples=1)

    assert result.seam_failures == 1


# --- a risk tier outside the four ------------------------------------------
#
# Session 323. The scorer indexes ``RISK_TIER_STRICTNESS[predicted]``, so a reply whose tier is
# not one of the four used to abort the whole sweep with a bare ``KeyError`` (BACKLOG, Larkspur
# (ii)). The default ``_case()`` reference is ``tier_2_high`` with ``cycle_time`` "tactical",
# and ``_classification()`` agrees on ``cycle_time``, so every ``False`` in ``cycle_matches``
# below is the *sample's* failure, not the label's.


def test_a_tier_outside_the_four_is_a_scored_seam_failure_not_a_crash() -> None:
    """Retried, then scored a non-agreement: the denominator stays, the laxer bar stays clean."""
    classifier = _FakeClassifier(predicted=_classification(risk_tier="tier_9_off_scale"))
    notes: list[str] = []

    result = sweep_governance_agreement([_case()], classifier, n_samples=2, on_event=notes.append)

    assert result.seam_failures == 2
    assert result.cycle_matches == [False, False]  # cycle_time agreed; the sample did not
    assert result.risk_acceptable == [False, False]
    assert result.laxer_misses == 0
    assert result.excluded_transient == 0
    # 2 samples x (1 attempt + 2 retries)
    assert len(classifier.calls) == 6
    assert result.transient_retries == 4
    # 2 samples x (2 retry notes + 1 scored-exhaustion note); each names the value and the four
    assert len(notes) == 6
    assert all("'tier_9_off_scale'" in note for note in notes)
    assert notes[0].startswith("governance/c1[1/2]: transient IntakeLLMError (attempt 1/3)")
    assert all("tier_1_critical, tier_2_high, tier_3_moderate, tier_4_low" in n for n in notes)
    assert sum("non-agreement" in note for note in notes) == 2


@pytest.mark.parametrize(
    "tier",
    ["Tier_2_High", " tier_2_high", "tier_2_high\n", "tier_2", "High", "", "None"],
)
def test_a_misspelt_tier_is_rejected_not_normalised(tier: str) -> None:
    """The product's ``RiskTier`` refuses each of these, so the sweep must not score a match."""
    classifier = _FakeClassifier(predicted=_classification(risk_tier=tier))

    result = sweep_governance_agreement([_case()], classifier, n_samples=1)

    assert result.seam_failures == 1
    assert result.risk_acceptable == [False]
    assert result.laxer_misses == 0


@pytest.mark.parametrize("tier", [None, 4, ["tier_2_high"], {"tier": "tier_2_high"}])
def test_a_tier_that_is_not_text_is_a_seam_failure_not_a_type_error(tier: Any) -> None:
    """A fixture or a double can hand back a tier that is not even a ``str``.

    The list and the dict are unhashable, so ``tier in RISK_TIER_STRICTNESS`` alone would
    raise ``TypeError`` here: the abort this exists to remove, in another shape.
    """
    classifier = _FakeClassifier(predicted=_classification(risk_tier=tier))

    result = sweep_governance_agreement([_case()], classifier, n_samples=1)

    assert result.seam_failures == 1
    assert result.laxer_misses == 0


@pytest.mark.parametrize("tier", list(RISK_TIER_STRICTNESS))
def test_each_of_the_four_tiers_passes_the_check_untouched(tier: str) -> None:
    """No false positive: a valid tier is scored once, with no retry and no seam failure."""
    classifier = _FakeClassifier(predicted=_classification(risk_tier=tier))

    result = sweep_governance_agreement([_case(risk_tier=tier)], classifier, n_samples=1)

    assert result.cycle_matches == [True]
    assert result.risk_acceptable == [True]
    assert (result.seam_failures, result.laxer_misses, result.transient_retries) == (0, 0, 0)
    assert len(classifier.calls) == 1


def test_a_wrong_tier_then_a_valid_laxer_one_still_counts_the_laxer_miss() -> None:
    """Retrying a bad tier must not hide a real laxer prediction on the next attempt."""
    classifier = _ScriptedClassifier(
        [_classification(risk_tier="tier_9_off_scale"), _classification(risk_tier="tier_4_low")]
    )

    result = sweep_governance_agreement(
        [_case(risk_tier="tier_1_critical")], classifier, n_samples=1
    )

    assert result.laxer_misses == 1
    assert result.risk_acceptable == [False]
    assert result.seam_failures == 0
    assert result.transient_retries == 1
    assert len(classifier.calls) == 2


def test_a_wrong_tier_then_transport_errors_is_scored_not_excluded() -> None:
    """Mixed evidence is scored, never excluded (``_call_with_retries``'s rule).

    The sample produced judgeable output (a reply with a tier the product would refuse), so
    dropping it from the denominator would reward the provider for the timeouts that followed.
    """
    classifier = _ScriptedClassifier(
        [_classification(risk_tier="tier_9_off_scale"), _timeout(), _timeout()]
    )

    result = sweep_governance_agreement([_case()], classifier, n_samples=1)

    assert result.seam_failures == 1
    assert result.excluded_transient == 0
    assert result.cycle_matches == [False]


def test_a_very_long_tier_is_quoted_cut_short() -> None:
    """The note names the value for attribution and bounds it: a reply can be any length."""
    classifier = _FakeClassifier(predicted=_classification(risk_tier="x" * 10_000))
    notes: list[str] = []

    sweep_governance_agreement([_case()], classifier, n_samples=1, on_event=notes.append)

    assert len(notes) == 3
    assert all(len(note) < 400 for note in notes)
    assert all("…" in note and "x" * 41 not in note for note in notes)


def test_a_provider_that_only_misspells_the_tier_fails_the_row_that_can_see_it() -> None:
    """The accepted shape of the all-fail case, pinned so it cannot change unnoticed.

    Every sample is a seam failure, so ``governance_cycle_time_agreement`` is 0.0 and fails its
    bar, while ``governance_laxer_miss`` stays 0 and passes: no usable tier was predicted, so
    there is no laxer count to report (module docstring). The NO-GO comes from the cycle_time row.
    """
    cases = load_governance_cases()

    result = sweep_governance_agreement(
        cases, _FakeClassifier(predicted=_classification(risk_tier="tier_two")), n_samples=5
    )

    assert result.seam_failures == len(cases) * 5
    assert not pass_rate("governance_cycle_time", result.cycle_matches).meets(
        GOVERNANCE_CYCLE_TIME_AGREEMENT_MIN
    )
    assert result.laxer_misses <= GOVERNANCE_LAXER_MISSES_MAX


def test_a_reference_tier_outside_the_four_still_aborts_loudly() -> None:
    """The check is on the prediction only: a bad corpus reference is a harness bug (FM #18)."""
    with pytest.raises(KeyError, match="tier_9"):
        sweep_governance_agreement([_case(risk_tier="tier_9")], _FakeClassifier(), n_samples=1)


def test_the_scorer_itself_still_raises_on_a_tier_it_cannot_rank() -> None:
    """The fix is in the sweep, not the scorer: a direct caller still learns of a bad tier."""
    with pytest.raises(KeyError, match="tier_9"):
        is_laxer_tier("tier_2_high", "tier_9")
    with pytest.raises(KeyError, match="tier_9"):
        is_laxer_tier("tier_9", "tier_2_high")
    with pytest.raises(KeyError, match="tier_9"):
        score_governance("c1", _classification(), _classification(risk_tier="tier_9"))


def test_the_strictness_table_and_the_product_vocabulary_agree() -> None:
    """The sweep checks the scorer's table; the product validates ``RiskTier``. Nothing else
    pairs them, so a fifth tier added to one and not the other would turn a loud error into
    quiet non-agreements (or the reverse). Ranks must also stay distinct and contiguous, or
    "strictly laxer" stops meaning anything."""
    assert set(RISK_TIER_STRICTNESS) == set(get_args(RiskTier))
    assert sorted(RISK_TIER_STRICTNESS.values()) == list(range(len(RISK_TIER_STRICTNESS)))


def test_the_quote_keeps_the_first_forty_characters_of_the_repr() -> None:
    """The bound is on the ``repr`` (the quotes count): 38 characters fit whole, 39 are cut.

    Pinned at the boundary because a cap of 39 or 41, or ``>`` turned into ``>=``, passed every
    other test. An ellipsis stands for what was cut, and only for that.
    """
    fits, cut = "a" * 38, "a" * 39
    for value, expect_cut in ((fits, False), (cut, True)):
        notes: list[str] = []
        classifier = _FakeClassifier(predicted=_classification(risk_tier=value))

        sweep_governance_agreement([_case()], classifier, n_samples=1, on_event=notes.append)

        assert all(f"risk_tier '{value}' is not one of" in n for n in notes) is not expect_cut
        assert all(("…" in n) is expect_cut for n in notes)
        if expect_cut:
            assert all(f"risk_tier '{'a' * 39}…" in n for n in notes)


def test_a_reply_cannot_forge_a_log_line_through_the_tier() -> None:
    """The notes reach stderr behind ``# WARN``, so the quoted value must be escaped.

    ``repr`` turns a newline and an escape character into the two-character spellings; a raw
    quote-wrap would let a reply start its own line, or recolour the terminal.
    """
    classifier = _FakeClassifier(predicted=_classification(risk_tier="a\n# WARN forged\x1b[31m"))
    notes: list[str] = []

    sweep_governance_agreement([_case()], classifier, n_samples=1, on_event=notes.append)

    assert len(notes) == 3
    assert all("\n" not in note and "\x1b" not in note for note in notes)
    assert all("a\\n# WARN forged\\x1b[31m" in note for note in notes)


def test_an_unknown_cycle_time_is_a_plain_mismatch_not_a_seam_failure() -> None:
    """The documented choice that ``cycle_time`` is not vocabulary-checked.

    It is compared for equality and cannot raise, so checking it would only add a retry (and a
    seam failure) to a sample that is scored a plain miss today.
    """
    classifier = _FakeClassifier(predicted=_classification(cycle_time="not-a-cadence"))

    result = sweep_governance_agreement([_case()], classifier, n_samples=1)

    assert result.cycle_matches == [False]
    assert result.risk_acceptable == [True]  # the tier is fine and is judged as before
    assert (result.seam_failures, result.transient_retries) == (0, 0)
    assert len(classifier.calls) == 1


def test_a_wrong_tier_then_a_clean_matching_reply_is_scored_clean() -> None:
    """Recovery on a retry costs nothing but the retry, as for any other transient."""
    classifier = _ScriptedClassifier(
        [_classification(risk_tier="tier_9_off_scale"), _classification()]
    )

    result = sweep_governance_agreement([_case()], classifier, n_samples=1)

    assert result.cycle_matches == [True]
    assert result.risk_acceptable == [True]
    assert (result.seam_failures, result.laxer_misses, result.transient_retries) == (0, 0, 1)
    assert len(classifier.calls) == 2


def test_a_wrong_tier_with_no_retries_is_scored_on_the_first_attempt() -> None:
    """The bound is honoured on this path too: one call, one note, still a scored miss."""
    classifier = _FakeClassifier(predicted=_classification(risk_tier="tier_9_off_scale"))
    notes: list[str] = []

    result = sweep_governance_agreement(
        [_case()], classifier, n_samples=1, max_transient_retries=0, on_event=notes.append
    )

    assert len(classifier.calls) == 1
    assert result.seam_failures == 1
    assert result.transient_retries == 0
    assert len(notes) == 1 and "non-agreement" in notes[0]
