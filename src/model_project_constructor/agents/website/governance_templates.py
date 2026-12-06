"""Governance file content generators for the Website Agent (Phase 4B).

Sibling to :mod:`templates` (which handles the Phase 4A *base* scaffold).
Keeping the two modules separate makes the 4A→4B split visible in review
and leaves ``templates.py`` untouched so the 4A acceptance tests keep
pinning the base scaffold byte-for-byte.

Responsibility (architecture-plan §8.2, §8.3, §11):

- Emit governance artifacts proportional to ``risk_tier`` and
  ``cycle_time`` from the intake report's ``GovernanceMetadata`` block.
- Emit ``data/datasheet_<query>.md`` per primary query in the data
  report (Gebru 2021 datasheet per query — "always" per §8.2).
- Emit ``.gitlab-ci.yml`` and ``.pre-commit-config.yaml`` (classified as
  governance artifacts by §8.2 — Phase 4A explicitly deferred these).
- Emit the monitoring cadence from §8.3 into ``ongoing_monitoring.md``.
- Populate a ``model_registry.json`` registry entry that mirrors the
  ``GovernanceManifest.model_registry_entry`` field.
- Emit ``governance/check_governance.py`` (the text of ``_governance_check.py``),
  which the generated CI jobs and pre-commit hook run to check the registry and
  that every file the registry's tier calls for is there.

The module is a pure Python collection of f-string templates — no
template engine, no side effects. ``build_governance_files(...)`` is the
composition entry point; everything else is private.
"""

from __future__ import annotations

import json
from collections.abc import Collection
from dataclasses import dataclass
from importlib.resources import files
from typing import Any, Literal

from model_project_constructor._vocab_guard import assert_vocab_parity
from model_project_constructor.agents.website._file_stems import file_stem, primary_query_stems
from model_project_constructor.agents.website._quarto_markup import (
    neutralise_quarto_markup,
    neutralise_report,
)
from model_project_constructor.agents.website.templates import RUFF_VERSION
from model_project_constructor.schemas.v1.common import CycleTime, RiskTier

CIPlatform = Literal["gitlab", "github"]


@dataclass(frozen=True)
class CIHostConfig:
    """Enterprise-host overrides for a *generated project's* CI/pre-commit config.

    (docs/planning/enterprise-migration.md Phase C3b.) Every field defaults to
    today's public value, so a project generated with no overrides targets
    the same public hosts as before C3b (the install command has changed since:
    ``uv sync --extra dev``) — these are opt-in redirects for
    pipeline-generated projects that need to target enterprise-internal hosts
    instead of Docker Hub, the public GitHub Actions marketplace, public PyPI,
    and the public ``astral-sh/ruff-pre-commit`` mirror. This governs the CI
    baked into *generated* repos, never this repository's own CI.
    """

    base_image: str = "python:3.11"
    index_url: str | None = None
    action_prefix: str = "actions"
    pre_commit_repo: str = "https://github.com/astral-sh/ruff-pre-commit"


# ---------------------------------------------------------------------------
# Tier ordering helpers
# ---------------------------------------------------------------------------
#
# RiskTier literal ordering: tier_1_critical is the MOST severe, tier_4_low
# the LEAST. "tier 3+" in §8.2 means tier 3 or worse — i.e. tier 3, 2, 1.

_TIER_SEVERITY = {
    "tier_1_critical": 1,
    "tier_2_high": 2,
    "tier_3_moderate": 3,
    "tier_4_low": 4,
}


def _tier_at_least(risk_tier: str, threshold: str) -> bool:
    """Return True if ``risk_tier`` is at least as severe as ``threshold``.

    "at least tier 3" means tier 3 moderate or worse (so tier 1 and 2 also
    qualify). Lower severity number = more severe.
    """

    return _TIER_SEVERITY.get(risk_tier, 99) <= _TIER_SEVERITY.get(threshold, -1)


# ---------------------------------------------------------------------------
# What a governance document may cite (BACKLOG point (1), ruled in Session 309)
# ---------------------------------------------------------------------------
#
# The model card and the EU AI Act file name other files of the project. A file a lower risk
# tier does not write, or a datasheet when the data report holds no primary queries, must not be
# cited by path (the model card does name such a document, by title and never by path: see
# ``_documents_the_project_lacks``). ``build_governance_files`` renders both documents once every
# other file it writes is in the set, and these helpers read that set. The template text of a
# document written when no datasheet exists never contains the word "datasheet" (report text and
# the project name pass through and may). ``test_citations_resolve.py`` checks that in the 16
# projects it generates and ``test_scaffold_runs.py`` in the scaffold variants.

_MODEL_CARD = "governance/model_card.md"
_VALIDATION_PLAN = "governance/three_pillar_validation.md"
_MONITORING_PLAN = "governance/ongoing_monitoring.md"
_DEPLOYMENT_GATES = "governance/deployment_gates.md"
_AUDIT_LOG = "governance/audit_log/README.md"
_EU_FILE = "governance/eu_ai_act_compliance.md"


def _has_datasheets(emitted_paths: Collection[str]) -> bool:
    """True when the set holds a datasheet (one is written per primary query)."""

    return any(
        path.startswith("data/datasheet_") and path.endswith(".md") for path in emitted_paths
    )


def _cited_plans(emitted_paths: Collection[str]) -> list[str]:
    """The validation and monitoring plans the set holds, in the order the documents name them."""

    return [path for path in (_VALIDATION_PLAN, _MONITORING_PLAN) if path in emitted_paths]


# ---------------------------------------------------------------------------
# Monitoring cadence (architecture-plan §8.3)
# ---------------------------------------------------------------------------

_CYCLE_CADENCE = {
    "strategic": "Annual review",
    "tactical": "Quarterly review",
    "operational": "Monthly monitoring",
    "continuous": "Automated continuous monitoring with monthly human review",
}


# --- Import-time drift guards (Audit #2) -----------------------------------
# Tie the consumer dicts above to their schema-Literal producers so a new
# RiskTier / CycleTime member fails the build instead of silently degrading
# (an unknown tier would rank least-severe and skip tier-gated artifacts —
# the dicts' .get(..., default) lookups would otherwise swallow the drift).
# The guard is the shared model_project_constructor._vocab_guard; the
# original Audit #2 copy lived in this module until it was consolidated.
_VOCAB_RECONCILE_HINT = "Reconcile the dict with the Literal in schemas/v1/common.py."
assert_vocab_parity(
    set(_TIER_SEVERITY),
    RiskTier,
    name="_TIER_SEVERITY",
    reconcile_hint=_VOCAB_RECONCILE_HINT,
)
assert_vocab_parity(
    set(_CYCLE_CADENCE),
    CycleTime,
    name="_CYCLE_CADENCE",
    reconcile_hint=_VOCAB_RECONCILE_HINT,
)


# ---------------------------------------------------------------------------
# Regulatory framework → artifacts mapping
# ---------------------------------------------------------------------------
#
# Each entry lists the governance artifacts (from §8.2) that directly
# satisfy the framework's documentation requirements. Only artifacts
# actually emitted for this project are retained in the final manifest.

REGULATORY_MAPPING_PATH = "governance/regulatory_mapping.md"

_FRAMEWORK_ARTIFACTS: dict[str, list[str]] = {
    "SR_26_2": [
        "governance/model_card.md",
        "governance/three_pillar_validation.md",
        "governance/ongoing_monitoring.md",
        "governance/change_log.md",
    ],
    "NAIC_AIS": [
        "governance/model_card.md",
        "governance/impact_assessment.md",
        "governance/regulatory_mapping.md",
        "governance/change_log.md",
    ],
    "EU_AI_ACT_ART_9": [
        "governance/eu_ai_act_compliance.md",
        "governance/impact_assessment.md",
        "governance/regulatory_mapping.md",
    ],
    "GDPR_ART_22": [
        # GDPR Art. 22 (automated individual decision-making, incl. profiling):
        # the data subject's right to human intervention + transparency is
        # documented by the same EU consumer-protection artifacts as
        # EU_AI_ACT_ART_9 — the AI Act compliance map (Arts. 13-14: transparency
        # + human oversight) and the pre-deployment impact assessment. The
        # emitted-paths filter in build_regulatory_mapping keeps only the
        # artifacts actually scaffolded for this project's tier/flags.
        "governance/eu_ai_act_compliance.md",
        "governance/impact_assessment.md",
        "governance/regulatory_mapping.md",
    ],
    "ASOP_56": [
        "governance/model_card.md",
        "governance/three_pillar_validation.md",
    ],
}

# The ``# `` heading each governance document prints, for all ten of them and not only the seven
# the map names: an entry added tomorrow may name any. The model card's heading carries the project
# name after its title. ``test_framework_documents.py`` holds every title against the heading the
# generator prints and fails a document that has none.
_DOCUMENT_TITLES: dict[str, str] = {
    "governance/model_card.md": "Model Card",
    "governance/change_log.md": "Change Log",
    "governance/three_pillar_validation.md": "Three-Pillar Validation Plan",
    "governance/ongoing_monitoring.md": "Ongoing Monitoring Plan",
    "governance/deployment_gates.md": "Deployment Gates",
    "governance/impact_assessment.md": "Pre-Deployment Impact Assessment",
    "governance/regulatory_mapping.md": "Regulatory Mapping",
    "governance/lcp_integration.md": "Life Cycle Process Integration",
    "governance/audit_log/README.md": "Audit Log",
    "governance/eu_ai_act_compliance.md": "EU AI Act Compliance Mapping",
}


def _declared_frameworks(governance: dict[str, Any]) -> list[str]:
    """The frameworks the report declares that the map knows, in the order declared (a name
    declared twice is here twice). The EU file did not read this list before Session 313, so a
    value that is not a list, tuple or set (a number, a bare string) is read as none, and an
    entry that is not text cannot be looked up and is skipped: neither raises here."""

    declared = governance.get("regulatory_frameworks")
    if not isinstance(declared, list | tuple | set | frozenset):
        return []
    return [
        framework
        for framework in declared
        if isinstance(framework, str) and framework in _FRAMEWORK_ARTIFACTS
    ]


def _eu_frameworks() -> list[str]:
    """The frameworks whose map entry names the EU AI Act file, read from the map so a later
    entry that names it counts without this function knowing."""

    return sorted(fw for fw, entry in _FRAMEWORK_ARTIFACTS.items() if _EU_FILE in entry)


def _documents_the_project_lacks(
    governance: dict[str, Any], emitted_paths: Collection[str]
) -> dict[str, list[str]]:
    """For each declared framework the map knows, once and in declared order (the dict keeps a
    name's first place), the titles of the documents its entry names that ``emitted_paths`` lacks.
    The model card is never one of them: it is the document being rendered, and a caller with an
    empty set must not see it listed."""

    lacking: dict[str, list[str]] = {}
    for framework in _declared_frameworks(governance):
        titles = [
            _DOCUMENT_TITLES[path]
            for path in _FRAMEWORK_ARTIFACTS[framework]
            if path not in emitted_paths and path != _MODEL_CARD
        ]
        if titles:
            lacking[framework] = titles
    return lacking


def build_regulatory_mapping(
    *,
    frameworks: list[str],
    emitted_paths: set[str],
) -> dict[str, list[str]]:
    """Return ``framework → [artifacts]`` filtered to paths actually emitted.

    Frameworks outside the known set are included with an empty list so
    the manifest makes the gap visible to downstream reviewers.
    """

    mapping: dict[str, list[str]] = {}
    for framework in frameworks:
        candidates = _FRAMEWORK_ARTIFACTS.get(framework, [])
        mapping[framework] = [p for p in candidates if p in emitted_paths]
    return mapping


# ---------------------------------------------------------------------------
# Per-file renderers
# ---------------------------------------------------------------------------


def render_model_registry(
    *,
    intake: dict[str, Any],
    project_name: str,
    project_slug: str,
) -> str:
    """Render ``governance/model_registry.json`` and the matching dict entry.

    Returns the JSON text. The ``build_model_registry_entry`` helper below
    returns the same payload as a Python dict so ``GovernanceManifest``
    can echo it without re-parsing.
    """

    entry = build_model_registry_entry(
        intake=intake,
        project_name=project_name,
        project_slug=project_slug,
    )
    return json.dumps(entry, indent=2, default=str) + "\n"


def build_model_registry_entry(
    *,
    intake: dict[str, Any],
    project_name: str,
    project_slug: str,
) -> dict[str, Any]:
    governance = intake.get("governance") or {}
    model_solution = intake.get("model_solution") or {}
    return {
        "schema_version": "1.0.0",
        "model_id": project_slug,
        "project_name": project_name,
        "owner_stakeholder_id": intake.get("stakeholder_id", "unknown"),
        "intake_session_id": intake.get("session_id", "unknown"),
        "created_at": str(intake.get("created_at", "")),
        "target_variable": model_solution.get("target_variable"),
        "model_type": model_solution.get("model_type", "other"),
        "risk_tier": governance.get("risk_tier", "tier_4_low"),
        "cycle_time": governance.get("cycle_time", "tactical"),
        "regulatory_frameworks": list(governance.get("regulatory_frameworks") or []),
        "affects_consumers": bool(governance.get("affects_consumers", False)),
        "uses_protected_attributes": bool(governance.get("uses_protected_attributes", False)),
    }


def render_model_card(
    *, intake: dict[str, Any], project_name: str, emitted_paths: Collection[str]
) -> str:
    """Render the model card, citing only the files in ``emitted_paths``.

    The validation plan is cited only if the set holds it and the datasheets only if it holds
    one; the text for a set without them says so and never prints the word "datasheet". It
    reads the set only for those two and for the documents a declared framework's map entry
    names (below), never for a query name, so the card is the same for every query name.

    One line names, by title and never by path, the documents a declared framework's map entry
    names that the set lacks (Session 311's ruling (i)). The line says the scaffold's map names
    them, not the regulation, and it is absent when the set holds them all.
    """

    intake = neutralise_report(intake)
    governance = intake.get("governance") or {}
    model_solution = intake.get("model_solution") or {}
    metrics = ", ".join(model_solution.get("evaluation_metrics") or []) or "(none declared)"
    frameworks = ", ".join(governance.get("regulatory_frameworks") or []) or "(none)"
    lacking = _documents_the_project_lacks(governance, emitted_paths)
    framework_documents = (
        "- Documents the scaffold's framework map names that this project does not have "
        "(the map is the scaffold's, not the regulation's): "
        + "; ".join(f"{framework} ({', '.join(titles)})" for framework, titles in lacking.items())
        + "\n"
        if lacking
        else ""
    )
    has_plan = _VALIDATION_PLAN in emitted_paths
    has_sheets = _has_datasheets(emitted_paths)
    if has_plan and has_sheets:
        evaluation_data = (
            "See `governance/three_pillar_validation.md` for the validation\n"
            "plan and `data/datasheet_<query>.md` for dataset documentation.\n"
        )
    elif has_plan:
        evaluation_data = (
            "See `governance/three_pillar_validation.md` for the validation\n"
            "plan. The data report holds no primary queries, so no dataset\n"
            "documentation is scaffolded.\n"
        )
    elif has_sheets:
        evaluation_data = (
            "No validation plan is scaffolded for this risk tier. See\n"
            "`data/datasheet_<query>.md` for dataset documentation.\n"
        )
    else:
        evaluation_data = (
            "No validation plan is scaffolded for this risk tier, and the data\n"
            "report holds no primary queries, so no dataset documentation is\n"
            "scaffolded either.\n"
        )
    training_data = (
        "See `data/` datasheets and the Data Agent report under\n`reports/data_report.json`.\n"
        if has_sheets
        else "See the Data Agent report under `reports/data_report.json`.\n"
    )
    return (
        f"# Model Card — {project_name}\n"
        "\n"
        '> Per Mitchell et al. 2019, "Model Cards for Model Reporting."\n'
        "> This template is seeded from the intake report; the Data Science\n"
        "> team is expected to expand each section before submitting for review.\n"
        "\n"
        "## Model Details\n"
        "\n"
        f"- **Model type:** `{model_solution.get('model_type', 'other')}`\n"
        f"- **Target variable:** `{model_solution.get('target_variable', 'n/a')}`\n"
        f"- **Is supervised:** `{model_solution.get('is_supervised', 'unknown')}`\n"
        f"- **Owner:** `{intake.get('stakeholder_id', 'unknown')}`\n"
        "\n"
        "## Intended Use\n"
        "\n"
        f"{intake.get('proposed_solution', '').strip()}\n"
        "\n"
        "## Factors\n"
        "\n"
        "List the subpopulations, feature groups, or environmental factors\n"
        "that influence model performance. Fill in during EDA.\n"
        "\n"
        "## Metrics\n"
        "\n"
        f"Requested evaluation metrics: {metrics}\n"
        "\n"
        "## Evaluation Data\n"
        "\n"
        f"{evaluation_data}"
        "\n"
        "## Training Data\n"
        "\n"
        f"{training_data}"
        "\n"
        "## Quantitative Analyses\n"
        "\n"
        "To be populated by the Data Science team during model build.\n"
        "\n"
        "## Ethical Considerations\n"
        "\n"
        f"- Affects consumers: `{governance.get('affects_consumers', False)}`\n"
        f"- Uses protected attributes: `{governance.get('uses_protected_attributes', False)}`\n"
        f"- Regulatory frameworks: {frameworks}\n"
        f"{framework_documents}"
        "\n"
        "## Caveats and Recommendations\n"
        "\n"
        "The scaffolded repo is a starting point — all quantitative sections\n"
        "require human completion before the model can be approved.\n"
    )


def render_change_log(*, intake: dict[str, Any]) -> str:
    intake = neutralise_report(intake)
    created = str(intake.get("created_at", "")) or "unknown"
    return (
        "# Change Log\n"
        "\n"
        "All material changes to this model are recorded here. Each entry\n"
        "should be reviewed by the model's second-line governance contact.\n"
        "\n"
        f"## {created} — Initial scaffold\n"
        "\n"
        "- Repository scaffolded by the Model Project Constructor pipeline.\n"
        f"- Intake session: `{intake.get('session_id', 'unknown')}`\n"
        f"- Requesting stakeholder: `{intake.get('stakeholder_id', 'unknown')}`\n"
        "- No production deployments yet.\n"
    )


def render_three_pillar_validation(*, intake: dict[str, Any]) -> str:
    intake = neutralise_report(intake)
    governance = intake.get("governance") or {}
    return (
        "# Three-Pillar Validation Plan\n"
        "\n"
        "> Required for tier 3 and above.\n"
        f"> Risk tier: `{governance.get('risk_tier', 'unknown')}`\n"
        "\n"
        "## Pillar 1 — Conceptual Soundness\n"
        "\n"
        "- Is the model formulation appropriate for the target definition?\n"
        "- Are the candidate features well-motivated and available at scoring time?\n"
        "- Are known alternatives considered and documented?\n"
        "\n"
        "## Pillar 2 — Ongoing Monitoring\n"
        "\n"
        "See `governance/ongoing_monitoring.md` for the cadence and metrics.\n"
        "\n"
        "## Pillar 3 — Outcomes Analysis\n"
        "\n"
        "Cannot be completed at scaffold time — requires production data.\n"
        "Document the outcomes-analysis plan here; execute after launch.\n"
    )


def render_ongoing_monitoring(*, intake: dict[str, Any]) -> str:
    intake = neutralise_report(intake)
    governance = intake.get("governance") or {}
    cycle_time = str(governance.get("cycle_time", "tactical"))
    cadence = _CYCLE_CADENCE.get(cycle_time, "Quarterly review")

    # Thread the intake's value-measurement baseline metric so model-health
    # monitoring and business-value tracking sit side by side (Phase 5 of
    # docs/planning/business-value-capture-plan.md).
    vmp = intake.get("value_measurement_plan") or {}
    baseline_metric = str(vmp.get("baseline_metric_name") or "").strip()
    review_cadence = str(vmp.get("review_cadence") or "").strip()
    if baseline_metric:
        value_metric_line = (
            f"- **Business-value baseline metric:** `{baseline_metric}` — "
            "tracks realised value against the intake estimate (full "
            "methodology in `analysis/06_implementation_plan.qmd`)\n"
        )
    else:
        value_metric_line = (
            "- **Business-value baseline metric:** (none declared at intake "
            "— see `analysis/06_implementation_plan.qmd`)\n"
        )
    if review_cadence:
        value_cadence_note = (
            f"The business-value review runs on a `{review_cadence}` cadence "
            "and is tracked separately from the model-health monitoring "
            "cadence above.\n"
        )
    else:
        value_cadence_note = (
            "A business-value review cadence was not declared at intake; the "
            "Data Science team should set one alongside the model-health "
            "monitoring cadence above.\n"
        )
    return (
        "# Ongoing Monitoring Plan\n"
        "\n"
        f"- **Declared cycle time:** `{cycle_time}`\n"
        f"- **Default cadence:** {cadence}\n"
        "\n"
        "## Metrics to Track\n"
        "\n"
        "- Performance on the primary evaluation metrics (see model card)\n"
        "- Population stability across key features\n"
        "- Score distribution drift\n"
        "- Coverage / volume (how often is the model scored?)\n"
        f"{value_metric_line}"
        "\n"
        f"{value_cadence_note}"
        "\n"
        "## Trigger Conditions\n"
        "\n"
        "Document the thresholds that trigger a re-review. The default is\n"
        "any 10% absolute drop in a primary metric or any breach of a\n"
        "fairness SLA — the Data Science team should tune these before\n"
        "handing the model off to production.\n"
    )


def render_deployment_gates(*, intake: dict[str, Any]) -> str:
    return (
        "# Deployment Gates\n"
        "\n"
        "> Checklist for staged rollout — required for tier 3 and above.\n"
        "\n"
        "## Stage 1 — Shadow\n"
        "\n"
        "- [ ] Production Measurement Plan (`analysis/06_implementation_plan.qmd`)"
        " reviewed by the Data Science team\n"
        "- [ ] Model scores logged without affecting decisions\n"
        "- [ ] Monitoring dashboards live for ≥ 2 weeks\n"
        "- [ ] No SEV-1 alerts in shadow window\n"
        "\n"
        "## Stage 2 — Limited Production\n"
        "\n"
        "- [ ] Scoped to a subset of traffic\n"
        "- [ ] Human-in-the-loop override documented\n"
        "- [ ] Outcomes sampled and reviewed weekly\n"
        "\n"
        "## Stage 3 — Full Production\n"
        "\n"
        "- [ ] Monitoring cadence per `ongoing_monitoring.md`\n"
        "- [ ] Change log updated on every model refresh\n"
    )


def _usd_band(low: Any, high: Any, *, suffix: str = "") -> str:
    """Format a low/high USD pair as ``$L – $H<suffix>``, or ``(not
    estimated)`` when either bound is absent.

    Parallels :func:`templates._format_usd_band`; kept local so this
    governance module stays decoupled from ``templates`` (see the module
    docstring — the 4A/4B split deliberately avoids cross-imports).
    """
    if low is None or high is None:
        return "(not estimated)"
    return f"${low:,.0f} – ${high:,.0f}{suffix}"


def render_impact_assessment(*, intake: dict[str, Any]) -> str:
    intake = neutralise_report(intake)
    governance = intake.get("governance") or {}
    estimated_value = intake.get("estimated_value") or {}
    narrative = str(estimated_value.get("narrative", "")).strip()
    cost_of_inaction_band = _usd_band(
        estimated_value.get("annual_cost_of_inaction_usd_low"),
        estimated_value.get("annual_cost_of_inaction_usd_high"),
        suffix=" per year",
    )
    implementation_band = _usd_band(
        estimated_value.get("implementation_cost_band_usd_low"),
        estimated_value.get("implementation_cost_band_usd_high"),
    )
    return (
        "# Pre-Deployment Impact Assessment\n"
        "\n"
        "> Required for tier 2 and above.\n"
        f"> Regulatory frameworks in scope: "
        f"{', '.join(governance.get('regulatory_frameworks') or []) or '(none)'}\n"
        "\n"
        "## Value Narrative\n"
        "\n"
        f"{narrative or '(fill in from intake report)'}\n"
        "\n"
        f"- **Estimated annual cost of inaction:** {cost_of_inaction_band}\n"
        f"- **Estimated implementation cost:** {implementation_band}\n"
        "\n"
        "## Risks\n"
        "\n"
        "- **Direct harms:** Who can be harmed if the model is wrong?\n"
        "- **Indirect harms:** What second-order effects does deployment create?\n"
        "- **Reversibility:** How quickly can an incorrect decision be unwound?\n"
        "- **Concentration:** Does the model amplify existing inequities?\n"
        "\n"
        "## Mitigations\n"
        "\n"
        "Document the mitigations that will be in place at launch. Link to\n"
        "`governance/deployment_gates.md` for staged rollout controls.\n"
    )


def render_regulatory_mapping(
    *,
    intake: dict[str, Any],
    mapping: dict[str, list[str]],
) -> str:
    intake = neutralise_report(intake)
    governance = intake.get("governance") or {}
    lines = [
        "# Regulatory Mapping\n",
        "\n",
        "> Required for tier 2 and above. Maps\n",
        "> each declared regulatory framework to the governance artifacts\n",
        "> that satisfy its documentation requirements in this repository.\n",
        "\n",
        f"- **Risk tier:** `{governance.get('risk_tier', 'unknown')}`\n",
        f"- **Affects consumers:** `{governance.get('affects_consumers', False)}`\n",
        "\n",
        "## Framework → Artifacts\n",
        "\n",
    ]
    if not mapping:
        lines.append("_(No regulatory frameworks declared in intake.)_\n")
    for framework, artifacts in sorted(mapping.items()):
        # The mapping's keys are the framework names the report gave; ``neutralise_report`` leaves
        # keys alone, and these are shown.
        lines.append(f"### {neutralise_quarto_markup(framework)}\n\n")
        if not artifacts:
            lines.append("_No scaffolded artifacts directly satisfy this framework._\n\n")
            continue
        for artifact in artifacts:
            lines.append(f"- `{artifact}`\n")
        lines.append("\n")
    return "".join(lines)


def render_lcp_integration(*, intake: dict[str, Any]) -> str:
    return (
        "# Life Cycle Process Integration\n"
        "\n"
        "> Required for tier 1 (critical) models.\n"
        "\n"
        "## Pathway\n"
        "\n"
        "Document the LCP review gates for this model:\n"
        "\n"
        "1. **Concept review** — signed off before data pull.\n"
        "2. **Development review** — signed off before validation.\n"
        "3. **Validation review** — signed off before shadow deployment.\n"
        "4. **Deployment review** — signed off before full production.\n"
        "5. **Post-deployment review** — annual or on material change.\n"
        "\n"
        "Each review requires sign-off from the second-line governance\n"
        "function and is recorded in `governance/change_log.md`.\n"
    )


def render_audit_log_readme() -> str:
    return (
        "# Audit Log\n"
        "\n"
        "> Required for tier 1 (critical) models.\n"
        "\n"
        "This directory stores dated audit evidence. One subdirectory per\n"
        "review event, containing:\n"
        "\n"
        "- `review.md` — minutes and decisions\n"
        "- `artifacts/` — supporting documents\n"
        "- `signoffs.yaml` — structured sign-off record\n"
        "\n"
        "The directory is scaffolded empty — populate it as reviews occur.\n"
    )


def render_eu_ai_act_compliance(*, intake: dict[str, Any], emitted_paths: Collection[str]) -> str:
    """Render the EU AI Act file, citing only the files in ``emitted_paths``.

    The plans, the deployment gates, the audit log and the datasheets are written at some risk
    tiers and some reports only. Where the set lacks the plans, the deployment gates or the
    datasheets the file says so, in words that do not contain the word "datasheet"; where it
    lacks the audit log the file does not name it. Article 15 names the plans without a path, so
    it takes the same branch as Article 9.

    The file is written for every consumer-facing project and the intake does not ask where the
    model is used, so the header says it applies only if the model or its output is used in the
    EU, and a yes/no line says whether an EU framework is declared (Session 311's ruling (ii)).
    The answer is derived and no declared name is printed, so no report text reaches the file.
    """

    intake = neutralise_report(intake)
    governance = intake.get("governance") or {}
    eu_names = _eu_frameworks()
    eu_declared = any(name in eu_names for name in _declared_frameworks(governance))
    plans = _cited_plans(emitted_paths)
    no_plans = "No validation or monitoring plan is scaffolded for this risk tier.\n"
    if plans:
        risk_management = "See " + " and\n".join(f"`{path}`" for path in plans) + ".\n"
        accuracy = "Reference validation and monitoring plans.\n"
    else:
        risk_management = accuracy = no_plans
    if _has_datasheets(emitted_paths):
        data_governance = "See the per-query datasheets under `data/datasheet_*.md`.\n"
    else:
        data_governance = (
            "No per-query dataset documentation is scaffolded: the data report holds\n"
            "no primary queries.\n"
        )
    if _AUDIT_LOG in emitted_paths:
        record_keeping = "See `governance/change_log.md` and `governance/audit_log/`.\n"
    else:
        record_keeping = "See `governance/change_log.md`.\n"
    if _DEPLOYMENT_GATES in emitted_paths:
        human_oversight = (
            "Document the human-in-the-loop override. See\n"
            "`governance/deployment_gates.md` for rollout controls.\n"
        )
    else:
        human_oversight = (
            "Document the human-in-the-loop override and the rollout controls. No\n"
            "deployment-gates file is scaffolded for this risk tier.\n"
        )
    return (
        "# EU AI Act Compliance Mapping\n"
        "\n"
        "> Written for every consumer-facing project (`affects_consumers=true` in the\n"
        "> intake governance block). It applies only if the model or its output is used\n"
        "> in the EU. Maps the model to EU AI Act Articles 9–15.\n"
        "\n"
        f"- **Affects consumers:** `{governance.get('affects_consumers', False)}`\n"
        f"- **Uses protected attributes:** `{governance.get('uses_protected_attributes', False)}`\n"
        f"- **EU framework declared ({' or '.join(f'`{name}`' for name in eu_names)}):** "
        f"`{'yes' if eu_declared else 'no'}`\n"
        "\n"
        "## Article 9 — Risk Management System\n"
        "\n"
        f"{risk_management}"
        "\n"
        "## Article 10 — Data and Data Governance\n"
        "\n"
        f"{data_governance}"
        "\n"
        "## Article 11 — Technical Documentation\n"
        "\n"
        "See `governance/model_card.md` and this repository's `analysis/`\n"
        "narratives.\n"
        "\n"
        "## Article 12 — Record-Keeping\n"
        "\n"
        f"{record_keeping}"
        "\n"
        "## Article 13 — Transparency to Users\n"
        "\n"
        "Document the user-facing explanation of the model's role in the\n"
        "decision path. Fill in before launch.\n"
        "\n"
        "## Article 14 — Human Oversight\n"
        "\n"
        f"{human_oversight}"
        "\n"
        "## Article 15 — Accuracy, Robustness, Cybersecurity\n"
        "\n"
        f"{accuracy}"
    )


def render_datasheet(*, query: dict[str, Any], stem: str | None = None) -> str:
    """Render a Gebru-2021 datasheet for a single primary query.

    ``query`` is one element from ``DataReport.primary_queries`` dumped to
    JSON (so the nested ``datasheet`` is a dict). ``stem`` is the file stem the query is
    written under (``primary_query_stems``); the datasheet names its SQL file by it, and the
    query's own name stays the title. Without one, the stem is the one the query would have
    alone in its report.
    """

    stem = file_stem(query.get("name")) if stem is None else stem
    query = neutralise_report(query)
    name = query.get("name", "unnamed")
    datasheet = query.get("datasheet") or {}
    biases = datasheet.get("known_biases") or []
    biases_md = "\n".join(f"- {b}" for b in biases) or "- (none declared)"
    return (
        f"# Datasheet — `{name}`\n"
        "\n"
        '> Per Gebru et al. 2021, "Datasheets for Datasets."\n'
        f"> Source SQL: `queries/primary/{stem}.sql`\n"
        "\n"
        "## Motivation\n\n"
        f"{datasheet.get('motivation', '(not provided)')}\n"
        "\n"
        "## Composition\n\n"
        f"{datasheet.get('composition', '(not provided)')}\n"
        "\n"
        "## Collection Process\n\n"
        f"{datasheet.get('collection_process', '(not provided)')}\n"
        "\n"
        "## Preprocessing\n\n"
        f"{datasheet.get('preprocessing', '(not provided)')}\n"
        "\n"
        "## Uses\n\n"
        f"{datasheet.get('uses', '(not provided)')}\n"
        "\n"
        "## Known Biases\n\n"
        f"{biases_md}\n"
        "\n"
        "## Maintenance\n\n"
        f"{datasheet.get('maintenance', '(not provided)')}\n"
    )


CHECK_GOVERNANCE_PATH = "governance/check_governance.py"


def render_check_governance() -> str:
    """The script the CI jobs and the pre-commit hook run: ``_governance_check.py``, verbatim.

    It is a real module in this package so that this repository's ``ruff`` and ``mypy`` check
    it and its tests import it; the generated project gets the same text, which uses only the
    standard library.
    """

    source = files("model_project_constructor.agents.website").joinpath("_governance_check.py")
    return source.read_text(encoding="utf-8")


def render_gitlab_ci(*, ci_host_config: CIHostConfig | None = None) -> str:
    cfg = ci_host_config or CIHostConfig()
    variables_block = ""
    pip_install = "pip install uv"
    if cfg.index_url:
        variables_block = f'variables:\n  UV_INDEX_URL: "{cfg.index_url}"\n\n'
        pip_install = f"pip install --index-url {cfg.index_url} uv"
    return (
        f"{variables_block}"
        # The governance check shares the cheap first stage with lint. A stage starts only
        # when every earlier one passed, so a third stage after ``test`` hid a failing
        # governance file behind a failing unit test.
        "stages:\n"
        "  - lint\n"
        "  - test\n"
        "\n"
        "default:\n"
        f"  image: {cfg.base_image}\n"
        "  before_script:\n"
        f"    - {pip_install}\n"
        "    - uv sync --extra dev\n"
        "\n"
        "lint:\n"
        "  stage: lint\n"
        "  script:\n"
        "    - uv run ruff check .\n"
        "\n"
        "unit-tests:\n"
        "  stage: test\n"
        "  script:\n"
        "    - uv run pytest -q\n"
        "\n"
        "model-registry-schema:\n"
        "  stage: lint\n"
        "  script:\n"
        f"    - uv run python {CHECK_GOVERNANCE_PATH}\n"
    )


DEFAULT_BRANCH = "main"
"""The branch a generated project's CI is written for when the host has not said which it is."""


def _yaml_double_quoted(text: str) -> str:
    """``text`` as a YAML double-quoted scalar, written in ASCII, that any parser reads back as
    exactly ``text``.

    Printable ASCII stands as it is (the quote and the backslash escaped); everything else is an
    escape: ``\\xNN``, ``\\uNNNN`` or ``\\UNNNNNNNN``. That covers the characters a YAML 1.1
    parser such as libyaml reads as something other than themselves (a line break at U+0085,
    U+2028 or U+2029, the byte order mark at U+FEFF) without listing them, and a name outside the
    BMP (an emoji is a legal branch name). ``json.dumps`` is not used for this: it writes such a
    character as a surrogate PAIR, which YAML refuses. A lone surrogate is not a character YAML can
    hold, in an escape or out of one, so it is written as U+FFFD, the replacement character.
    """
    out = ['"']
    for char in text:
        code = ord(char)
        if char in '"\\':
            out.append("\\" + char)
        elif 0x20 <= code <= 0x7E:
            out.append(char)
        elif 0xD800 <= code <= 0xDFFF:
            out.append("\\ufffd")
        elif code <= 0xFF:
            out.append(f"\\x{code:02x}")
        elif code <= 0xFFFF:
            out.append(f"\\u{code:04x}")
        else:
            out.append(f"\\U{code:08x}")
    out.append('"')
    return "".join(out)


def _branch_filter(branch: str) -> str:
    """``branch`` as the one entry of a workflow's ``branches:`` list.

    The name is the host's: it comes from the creation reply, and an organisation or a person can
    set the default branch name of new repositories, so it is not always ``main``. It is written
    twice over for two readers:

    * as a branch PATTERN. ``+`` (one or more of the character before it) and a leading ``!``
      (negation) are special in a filter, and both may stand in a Git branch name, so each is
      escaped with a backslash; ``*``, ``?``, ``[`` and ``\\`` are special too but Git does not
      allow them in a name. Unescaped, ``release+1`` would match ``releaseee1`` and never itself:
      CI that does not run, and says nothing about it.
    * as a YAML SCALAR (:func:`_yaml_double_quoted`), quoted whatever it holds, so that no name can
      end the list, start a comment or add a key to a file the project then runs, and a branch
      named ``true`` or ``123`` stays a string.

    An empty name is the default branch's name: a filter that matches nothing would leave the
    project with CI that never runs.
    """
    pattern = (branch or DEFAULT_BRANCH).replace("+", "\\+")
    if pattern.startswith("!"):
        pattern = "\\" + pattern
    return _yaml_double_quoted(pattern)


def render_github_actions_ci(
    *,
    ci_host_config: CIHostConfig | None = None,
    default_branch: str = DEFAULT_BRANCH,
) -> str:
    """The GitHub Actions workflow, run on pushes to and pull requests against ``default_branch``.

    Until the readiness audit's finding R3 the branch was written as ``main``, so a repository whose
    default branch had another name got a workflow that never ran, and said nothing about it.
    """
    cfg = ci_host_config or CIHostConfig()
    branch = _branch_filter(default_branch)
    checkout = f"{cfg.action_prefix}/checkout@v4"
    setup_python = f"{cfg.action_prefix}/setup-python@v5"
    pip_install = "pip install uv"
    env_block = ""
    if cfg.index_url:
        pip_install = f"pip install --index-url {cfg.index_url} uv"
        env_block = f'\nenv:\n  UV_INDEX_URL: "{cfg.index_url}"\n'
    steps = (
        f"      - uses: {checkout}\n"
        f"      - uses: {setup_python}\n"
        "        with:\n"
        "          python-version: '3.11'\n"
        f"      - run: {pip_install}\n"
        "      - run: uv sync --extra dev\n"
    )
    return (
        "name: ci\n"
        "\n"
        "on:\n"
        "  push:\n"
        f"    branches: [{branch}]\n"
        "  pull_request:\n"
        f"    branches: [{branch}]\n"
        f"{env_block}"
        "\n"
        "jobs:\n"
        "  lint:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        f"{steps}"
        "      - run: uv run ruff check .\n"
        "\n"
        "  test:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        f"{steps}"
        "      - run: uv run pytest -q\n"
        "\n"
        "  governance:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        f"{steps}"
        f"      - run: uv run python {CHECK_GOVERNANCE_PATH}\n"
    )


def render_pre_commit_config(*, ci_host_config: CIHostConfig | None = None) -> str:
    cfg = ci_host_config or CIHostConfig()
    return (
        "repos:\n"
        f"  - repo: {cfg.pre_commit_repo}\n"
        f"    rev: v{RUFF_VERSION}\n"
        "    hooks:\n"
        "      - id: ruff-check\n"
        "      - id: ruff-format\n"
        "  - repo: local\n"
        "    hooks:\n"
        "      - id: model-registry-schema\n"
        "        name: Check the governance record\n"
        # ``language: python`` gives the hook an environment that has ``python``; the
        # ``system`` hook it replaces ran a bare ``python``, which a machine with only
        # ``python3`` does not have. The script reads the whole record (the registry, the
        # files its tier requires, a datasheet per primary query), so it takes no filenames.
        # ``always_run`` because pre-commit never hands a deleted path to a hook: a ``files``
        # filter would skip a commit that only deletes a governance document, which is the
        # case the check exists for. It reads a few small files and costs milliseconds.
        f"        entry: python {CHECK_GOVERNANCE_PATH}\n"
        "        language: python\n"
        "        pass_filenames: false\n"
        "        always_run: true\n"
    )


# ---------------------------------------------------------------------------
# Fairness / analysis scaffolds (uses_protected_attributes=true)
# ---------------------------------------------------------------------------


def render_fairness_audit_qmd(*, project_slug: str) -> str:
    return (
        "---\n"
        'title: "Fairness Audit"\n'
        "format: html\n"
        "---\n"
        "\n"
        "# Fairness Audit\n"
        "\n"
        "This notebook is scaffolded because the intake report declared\n"
        "`uses_protected_attributes=true`. It should exercise the fairness\n"
        f"module in `src/{project_slug}/fairness/` and document the subgroup\n"
        "performance breakdown.\n"
        "\n"
        "```{python}\n"
        f"# from {project_slug}.fairness.audit import subgroup_metrics\n"
        "# subgroup_metrics(df, protected_attribute='...', metric='...')\n"
        "```\n"
    )


def render_fairness_module() -> str:
    return (
        '"""Fairness audit helpers (scaffolded by governance — fill in).\n'
        "\n"
        "Emitted because the intake report flagged\n"
        "``uses_protected_attributes=true``. Implement subgroup performance\n"
        "metrics and bias diagnostics here; exercise them from\n"
        "``analysis/fairness_audit.qmd`` and unit-test them in\n"
        "``tests/test_fairness.py``.\n"
        '"""\n'
        "\n"
        "from __future__ import annotations\n"
        "\n"
        "\n"
        "def subgroup_metrics(\n"
        "    df: object,\n"
        "    *,\n"
        "    protected_attribute: str,\n"
        "    metric: str,\n"
        ") -> dict[str, float]:\n"
        '    """Return metric values broken down by a protected attribute."""\n'
        '    raise NotImplementedError("Wire up fairness metrics")\n'
    )


def render_fairness_package_init() -> str:
    return (
        '"""Fairness audit package.\n'
        "\n"
        "Scaffolded because the intake declared ``uses_protected_attributes=true``.\n"
        '"""\n'
        "\n"
        "from __future__ import annotations\n"
        "\n"
        '__all__: list[str] = ["subgroup_metrics"]\n'
        "\n"
        "from .audit import subgroup_metrics\n"
    )


def render_fairness_test_stub(*, project_slug: str) -> str:
    """Render ``tests/test_fairness.py``, ``ruff format``-clean like ``render_test_stub``."""

    return (
        '"""Unit tests for the fairness audit module (scaffolded)."""\n'
        "\n"
        "from __future__ import annotations\n"
        "\n"
        "import pytest\n"
        "\n"
        "\n"
        "def test_subgroup_metrics_is_scaffolded() -> None:\n"
        f"    import {project_slug}.fairness.audit as module\n"
        "\n"
        '    assert hasattr(module, "subgroup_metrics")\n'
        "    with pytest.raises(NotImplementedError):\n"
        '        module.subgroup_metrics(None, protected_attribute="x", metric="accuracy")\n'
    )


# ---------------------------------------------------------------------------
# Composition entry points
# ---------------------------------------------------------------------------


def build_governance_files(
    *,
    intake: dict[str, Any],
    data: dict[str, Any],
    project_name: str,
    project_slug: str,
    ci_platform: CIPlatform = "gitlab",
    ci_host_config: CIHostConfig | None = None,
    default_branch: str = DEFAULT_BRANCH,
) -> dict[str, str]:
    """Return every governance file this project emits.

    The caller (``scaffold_governance``) merges this dict into
    ``WebsiteState.files_pending`` so ``INITIAL_COMMITS`` can flush it in
    a single commit. Every key in the returned dict is considered a
    governance artifact and is added to ``WebsiteState.governance_paths``
    for manifest assembly.

    ``ci_host_config`` (Phase C3b) overrides the enterprise-host values baked
    into the emitted CI/pre-commit files; ``None`` (the default) keeps
    today's public values.

    ``default_branch`` is the branch the host created the project with; the GitHub workflow runs
    on it (the GitLab file has no branch filter and does not read it).
    """

    governance = intake.get("governance") or {}
    risk_tier = str(governance.get("risk_tier", "tier_4_low"))
    affects_consumers = bool(governance.get("affects_consumers", False))

    files: dict[str, str] = {}

    # --- Always emitted (§8.2 "Always") ---
    files["governance/model_registry.json"] = render_model_registry(
        intake=intake, project_name=project_name, project_slug=project_slug
    )
    # The model card and the EU AI Act file name other files, so both are rendered once every
    # other file this function writes is in the set (below), and the mapping after them. Each takes
    # its slot here, which keeps the file's place in the order of ``files``.
    files["governance/model_card.md"] = ""
    files["governance/change_log.md"] = render_change_log(intake=intake)
    files[CHECK_GOVERNANCE_PATH] = render_check_governance()
    if ci_platform == "gitlab":
        files[".gitlab-ci.yml"] = render_gitlab_ci(ci_host_config=ci_host_config)
    else:
        files[".github/workflows/ci.yml"] = render_github_actions_ci(
            ci_host_config=ci_host_config, default_branch=default_branch
        )
    files[".pre-commit-config.yaml"] = render_pre_commit_config(ci_host_config=ci_host_config)

    # One datasheet per primary query, per Gebru 2021. The file is named by the same stem the
    # query's SQL file has, so the generated governance check finds one for the other.
    queries = data.get("primary_queries") or []
    for query, stem in zip(queries, primary_query_stems(data), strict=True):
        files[f"data/datasheet_{stem}.md"] = render_datasheet(query=query, stem=stem)

    # --- Tier 3+ (tier 3, 2, 1) ---
    if _tier_at_least(risk_tier, "tier_3_moderate"):
        files["governance/three_pillar_validation.md"] = render_three_pillar_validation(
            intake=intake
        )
        files["governance/ongoing_monitoring.md"] = render_ongoing_monitoring(intake=intake)
        files["governance/deployment_gates.md"] = render_deployment_gates(intake=intake)

    # --- Tier 2+ (tier 2, 1) ---
    if _tier_at_least(risk_tier, "tier_2_high"):
        files["governance/impact_assessment.md"] = render_impact_assessment(intake=intake)
        # The mapping names the files that exist, so it is rendered last, from
        # the whole set (below). Its slot is taken here so the order of the
        # files, and its own path in that set, do not change.
        files[REGULATORY_MAPPING_PATH] = ""

    # --- Tier 1 only ---
    if _tier_at_least(risk_tier, "tier_1_critical"):
        files["governance/lcp_integration.md"] = render_lcp_integration(intake=intake)
        files["governance/audit_log/README.md"] = render_audit_log_readme()

    # --- Consumer-facing ---
    if affects_consumers:
        files["governance/eu_ai_act_compliance.md"] = ""

    # --- The two documents that cite files, now that every file this function writes is added ---
    # They cite only what is in the set (Session 309's ruling on BACKLOG point (1)). Files written
    # afterwards, ``analysis/`` and ``tests/``, are not in it; these two cite only ``analysis/``
    # and ``reports/data_report.json``, which every project has.
    emitted_paths = frozenset(files)
    files["governance/model_card.md"] = render_model_card(
        intake=intake, project_name=project_name, emitted_paths=emitted_paths
    )
    if affects_consumers:
        files["governance/eu_ai_act_compliance.md"] = render_eu_ai_act_compliance(
            intake=intake, emitted_paths=emitted_paths
        )

    # --- The mapping, now that every file this function writes has been added ---
    # It used to be rendered at tier 2+, before the tier 1 files and the EU AI
    # Act file were added. The EU AI Act file was the one actually left out
    # (under EU_AI_ACT_ART_9 and GDPR_ART_22) although the manifest, built from
    # the final set, listed it; no framework names the tier 1 files today.
    # Rendering it from ``set(files)`` means a framework entry that names any
    # file written here is right without this function knowing which are
    # written late. Files written afterwards, by ``build_analysis_files`` and
    # ``build_test_files`` (``analysis/`` and ``tests/``), are not in ``files``:
    # an entry naming one would be dropped from this file while the manifest,
    # built from the committed set, listed it. No entry names one today.
    if REGULATORY_MAPPING_PATH in files:
        files[REGULATORY_MAPPING_PATH] = render_regulatory_mapping(
            intake=intake,
            mapping=build_regulatory_mapping(
                frameworks=list(governance.get("regulatory_frameworks") or []),
                emitted_paths=set(files),
            ),
        )

    return files


def build_analysis_files(
    *,
    intake: dict[str, Any],
    project_slug: str,
) -> dict[str, str]:
    """Governance-driven analysis scaffolds.

    Only emits when ``uses_protected_attributes=true`` — Phase 4A's
    ``build_base_files`` already writes the seven standard ``analysis/*.qmd``
    narratives from §11.
    """

    governance = intake.get("governance") or {}
    if not governance.get("uses_protected_attributes"):
        return {}

    return {
        "analysis/fairness_audit.qmd": render_fairness_audit_qmd(project_slug=project_slug),
        f"src/{project_slug}/fairness/__init__.py": render_fairness_package_init(),
        f"src/{project_slug}/fairness/audit.py": render_fairness_module(),
    }


def build_test_files(
    *,
    intake: dict[str, Any],
    project_slug: str,
) -> dict[str, str]:
    """Governance-driven test scaffolds.

    Only emits when ``uses_protected_attributes=true``. Phase 4A's
    ``build_base_files`` already writes the baseline ``tests/test_*.py``
    stubs from §11.
    """

    governance = intake.get("governance") or {}
    if not governance.get("uses_protected_attributes"):
        return {}

    return {
        "tests/test_fairness.py": render_fairness_test_stub(project_slug=project_slug),
    }


# ---------------------------------------------------------------------------
# Artifact classification (for GovernanceManifest.artifacts_created)
# ---------------------------------------------------------------------------


def is_governance_artifact(path: str) -> bool:
    """Return True if ``path`` is classified as a governance artifact.

    Mirrors §8.2 — anything under ``governance/``, any per-query datasheet,
    the CI and pre-commit config, and the optional fairness scaffolds.
    """

    if path.startswith("governance/"):
        return True
    if path.startswith("data/datasheet_"):
        return True
    if path in {
        ".gitlab-ci.yml",
        ".github/workflows/ci.yml",
        ".pre-commit-config.yaml",
    }:
        return True
    if path == "analysis/fairness_audit.qmd":
        return True
    if "/fairness/" in path:
        return True
    return path == "tests/test_fairness.py"


__all__ = [
    "DEFAULT_BRANCH",
    "CIHostConfig",
    "CIPlatform",
    "build_governance_files",
    "build_analysis_files",
    "build_test_files",
    "build_model_registry_entry",
    "build_regulatory_mapping",
    "is_governance_artifact",
    "render_github_actions_ci",
    "render_gitlab_ci",
]
