"""End-to-end tests for WebsiteAgent.run()."""

from __future__ import annotations

from typing import Any
from unittest.mock import create_autospec

import pytest
from pydantic import ValidationError

from model_project_constructor.agents.website._host_text import MAX_HOST_TEXT, NOTICE_ROOM
from model_project_constructor.agents.website.agent import WebsiteAgent
from model_project_constructor.agents.website.fake_client import FakeRepoClient
from model_project_constructor.agents.website.protocol import RepoClient
from model_project_constructor.schemas.v1.intake import IntakeReport, ValueMeasurementPlan
from model_project_constructor.schemas.v1.repo import RepoTarget


class TestWebsiteAgentRun:
    def test_happy_path_produces_complete_result(
        self,
        fake_client: FakeRepoClient,
        intake_report: Any,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        agent = WebsiteAgent(fake_client)
        result = agent.run(intake_report, data_report, repo_target)

        assert result.status == "COMPLETE"
        assert result.failure_reason is None
        assert result.project_url.endswith("/subrogation-recovery-model")
        assert result.project_id == "1000"
        assert len(result.initial_commit_sha) == 40

    def test_all_section_11_base_files_scaffolded(
        self,
        fake_client: FakeRepoClient,
        intake_report: Any,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        agent = WebsiteAgent(fake_client)
        result = agent.run(intake_report, data_report, repo_target)

        files = set(result.files_created)

        # Root files
        assert ".gitignore" in files
        assert "README.md" in files
        assert "pyproject.toml" in files

        # src/ module
        for name in ("__init__", "data_loading", "features", "models", "evaluation"):
            assert f"src/subrogation_recovery_model/{name}.py" in files

        # analysis qmd narratives — all seven from §11
        for qmd in (
            "01_business_understanding",
            "02_data",
            "03_eda",
            "04_feature_engineering",
            "05_initial_models",
            "06_implementation_plan",
            "99_extensions",
        ):
            assert f"analysis/{qmd}.qmd" in files

        # tests/ scaffolds
        assert "tests/__init__.py" in files
        for stub in ("data_loading", "features", "models", "evaluation"):
            assert f"tests/test_{stub}.py" in files

        # Reports
        assert "reports/intake_report.json" in files
        assert "reports/intake_report.md" in files
        assert "reports/data_report.json" in files
        assert "reports/data_report.md" in files

        # Queries from the data report
        assert "queries/primary/subrogation_training_set.sql" in files
        assert (
            "queries/quality/subrogation_training_set/row_count_sanity.sql" in files
        )

        # Data dictionary
        assert "data/README.md" in files

    def test_tier3_governance_artifacts_present(
        self,
        fake_client: FakeRepoClient,
        intake_report: Any,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        """4B: tier 3 moderate + affects_consumers=true should emit the
        tier-3-and-always artifacts plus the consumer-gated eu_ai_act file.
        Tier 2-only (impact_assessment, regulatory_mapping) and tier 1-only
        (lcp_integration, audit_log) artifacts MUST NOT appear at tier 3.
        """

        agent = WebsiteAgent(fake_client)
        result = agent.run(intake_report, data_report, repo_target)
        files = set(result.files_created)

        # Always (every tier)
        assert "governance/model_registry.json" in files
        assert "governance/model_card.md" in files
        assert "governance/change_log.md" in files
        assert ".gitlab-ci.yml" in files
        assert ".pre-commit-config.yaml" in files
        assert "data/datasheet_subrogation_training_set.md" in files

        # Tier 3+
        assert "governance/three_pillar_validation.md" in files
        assert "governance/ongoing_monitoring.md" in files
        assert "governance/deployment_gates.md" in files

        # affects_consumers=true in the subrogation fixture
        assert "governance/eu_ai_act_compliance.md" in files

        # Tier-2-only artifacts MUST NOT appear at tier 3
        assert "governance/impact_assessment.md" not in files
        assert "governance/regulatory_mapping.md" not in files

        # Tier-1-only artifacts MUST NOT appear at tier 3
        assert "governance/lcp_integration.md" not in files
        assert "governance/audit_log/README.md" not in files

        # uses_protected_attributes=false → no fairness scaffolds
        assert "analysis/fairness_audit.qmd" not in files
        assert not any("/fairness/" in f for f in files)

        # Manifest reflects artifact set
        assert result.governance_manifest.artifacts_created
        assert "governance/model_card.md" in result.governance_manifest.artifacts_created
        # Regulatory mapping exposes declared frameworks
        mapping = result.governance_manifest.regulatory_mapping
        assert "SR_26_2" in mapping
        assert "NAIC_AIS" in mapping
        # SR_26_2 should bind to model_card + three_pillar + ongoing_monitoring
        assert "governance/model_card.md" in mapping["SR_26_2"]

    def test_files_persisted_in_fake_client(
        self,
        fake_client: FakeRepoClient,
        intake_report: Any,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        agent = WebsiteAgent(fake_client)
        result = agent.run(intake_report, data_report, repo_target)

        stored = fake_client.get_files(result.project_id)
        # README mentions the project and the business problem
        assert "subrogation-recovery-model" in stored["README.md"]
        assert "Subrogation recovery dropped" in stored["README.md"]
        # Primary SQL is committed verbatim from the data report
        assert "FROM claims_dw.public.claims" in stored[
            "queries/primary/subrogation_training_set.sql"
        ]

    def test_name_conflict_appends_suffix_end_to_end(
        self,
        intake_report: Any,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        client = FakeRepoClient(
            existing_names={"data-science/model-drafts/subrogation-recovery-model"}
        )
        agent = WebsiteAgent(client)
        result = agent.run(intake_report, data_report, repo_target)

        assert result.status == "COMPLETE"
        assert result.project_url.endswith("subrogation-recovery-model-v2")

    def test_incomplete_intake_report_halts(
        self,
        fake_client: FakeRepoClient,
        intake_report: Any,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        incomplete = intake_report.model_copy(
            update={"status": "DRAFT_INCOMPLETE", "missing_fields": ["x"]}
        )
        agent = WebsiteAgent(fake_client)
        result = agent.run(incomplete, data_report, repo_target)

        assert result.status == "FAILED"
        assert "intake_status" in (result.failure_reason or "")
        # Nothing was created on the host
        assert fake_client.projects == {}

    def test_incomplete_data_report_halts(
        self,
        fake_client: FakeRepoClient,
        intake_report: Any,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        incomplete = data_report.model_copy(update={"status": "EXECUTION_FAILED"})
        agent = WebsiteAgent(fake_client)
        result = agent.run(intake_report, incomplete, repo_target)

        assert result.status == "FAILED"
        assert "data_status" in (result.failure_reason or "")
        assert fake_client.projects == {}

    def test_governance_manifest_reflects_intake_tier(
        self,
        fake_client: FakeRepoClient,
        intake_report: Any,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        agent = WebsiteAgent(fake_client)
        result = agent.run(intake_report, data_report, repo_target)

        # Manifest is empty in 4A but the tier/cycle time must mirror intake
        assert result.governance_manifest.risk_tier == "tier_3_moderate"
        assert result.governance_manifest.cycle_time == "tactical"


#: Eight values a ``risk_tier`` must never hold. ``model_copy(update=...)`` does not validate, so
#: a report altered after it was validated can carry any of them; without the revalidation
#: ``build_governance_files`` treated each as tier 4 and the run built a project from it.
ODD_TIERS: list[Any] = [
    "Tier_1_Critical",
    "tier1",
    "",
    None,
    "tier_5",
    "tier_4_low ",
    "TIER_4_LOW",
    4,
]

#: The reason's first words: the agent's own, as for the two status checks.
INVALID = "precondition_failed: intake_report_invalid="


def _with_governance(report: IntakeReport, **fields: Any) -> IntakeReport:
    """``report`` with governance fields replaced and NOT validated, as ``model_copy`` does."""
    return report.model_copy(
        update={"governance": report.governance.model_copy(update=fields)}
    )


def _oversized(report: IntakeReport, **fields: Any) -> IntakeReport:
    """``report`` with top-level fields replaced and NOT validated, as ``model_copy`` does."""
    return report.model_copy(update=fields)


#: Each of the report's four integers, set to a value no 64-bit serializer carries, by the same
#: unvalidated ``model_copy`` a caller that altered a report after parsing it would use.
OVERSIZED_INTEGERS: dict[str, Any] = {
    "estimated_value.payback_months": lambda r: _oversized(
        r,
        estimated_value=r.estimated_value.model_copy(update={"payback_months": 10**30}),
    ),
    "value_measurement_plan.evaluation_horizon_months": lambda r: _oversized(
        r,
        value_measurement_plan=(r.value_measurement_plan or ValueMeasurementPlan()).model_copy(
            update={"evaluation_horizon_months": 10**30}
        ),
    ),
    "questions_asked": lambda r: _oversized(r, questions_asked=10**30),
    "revision_cycles": lambda r: _oversized(r, revision_cycles=10**30),
}


class TestTheIntakeReportIsRevalidated:
    """``WebsiteAgent.run`` checks the report it is handed (Session 311's ruling (iii)).

    Every shipped entry point validates a report before it reaches the agent, so the cases here
    are reports altered afterwards: ``model_copy(update=...)``, ``model_construct``, a caller that
    skips the parse. The check fails the run before the host is asked anything.
    """

    @pytest.mark.parametrize("tier", ODD_TIERS, ids=repr)
    def test_a_risk_tier_outside_the_four_fails_the_run_and_creates_nothing(
        self,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
        tier: Any,
    ) -> None:
        altered = _with_governance(intake_report, risk_tier=tier)
        result = WebsiteAgent(fake_client).run(altered, data_report, repo_target)

        assert result.status == "FAILED"
        assert result.failure_reason == f"{INVALID}governance.risk_tier"
        assert result.project_url == ""
        assert result.project_id == ""
        assert result.initial_commit_sha == ""
        assert result.files_created == []
        assert result.governance_manifest.artifacts_created == []
        assert fake_client.projects == {}

    @pytest.mark.parametrize("path", sorted(OVERSIZED_INTEGERS))
    def test_an_integer_the_checkpoint_cannot_carry_fails_the_run_before_any_project_exists(
        self,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
        path: str,
    ) -> None:
        """Session 312's finding: ``payback_months = 10**30`` created the project, then the graph's
        checkpoint serializer raised ``TypeError: Integer exceeds 64-bit range`` out of ``run``."""
        altered = OVERSIZED_INTEGERS[path](intake_report)
        result = WebsiteAgent(fake_client).run(altered, data_report, repo_target)

        assert result.status == "FAILED"
        assert result.failure_reason == f"{INVALID}{path}"
        assert result.project_url == ""
        assert fake_client.projects == {}

    def test_the_host_is_not_asked_anything(
        self, intake_report: IntakeReport, data_report: Any, repo_target: RepoTarget
    ) -> None:
        client = create_autospec(RepoClient, instance=True)
        altered = _with_governance(intake_report, risk_tier="tier1")
        result = WebsiteAgent(client).run(altered, data_report, repo_target)

        assert result.status == "FAILED"
        assert client.method_calls == []

    def test_the_reason_holds_paths_and_never_a_value(
        self,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        altered = _with_governance(intake_report, risk_tier="tier-SECRET-9f3kQ7xZ")
        result = WebsiteAgent(fake_client).run(altered, data_report, repo_target)

        assert result.failure_reason is not None
        assert "SECRET" not in result.failure_reason
        assert "tier-" not in result.failure_reason

    @pytest.mark.filterwarnings("ignore:Pydantic serializer warnings")
    def test_every_invalid_field_is_named_once_in_the_schemas_order_with_list_positions(
        self,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        altered = _with_governance(intake_report, risk_tier="tier1").model_copy(
            update={"questions_asked": "many", "qa_pairs": [{"question": "q"}]}
        )
        result = WebsiteAgent(fake_client).run(altered, data_report, repo_target)

        assert result.failure_reason == (
            f"{INVALID}governance.risk_tier, questions_asked, qa_pairs.0.answer"
        )

    def test_a_missing_field_is_named(
        self,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        # ``model_construct`` skips validation and leaves a required field out.
        governance = type(intake_report.governance).model_construct(
            cycle_time="tactical",
            cycle_time_rationale="r",
            risk_tier_rationale="r",
            regulatory_frameworks=[],
            affects_consumers=True,
            uses_protected_attributes=False,
        )
        altered = intake_report.model_copy(update={"governance": governance})
        result = WebsiteAgent(fake_client).run(altered, data_report, repo_target)

        assert result.failure_reason == f"{INVALID}governance.risk_tier"
        assert fake_client.projects == {}

    def test_an_incomplete_report_keeps_the_reason_the_status_check_gives(
        self,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        """The check runs after the two status checks, so a report that is both says which."""
        altered = _with_governance(intake_report, risk_tier="tier1").model_copy(
            update={"status": "DRAFT_INCOMPLETE", "missing_fields": ["x"]}
        )
        result = WebsiteAgent(fake_client).run(altered, data_report, repo_target)

        assert result.failure_reason == "precondition_failed: intake_status=DRAFT_INCOMPLETE"

    def test_an_incomplete_data_report_keeps_the_reason_the_status_check_gives(
        self,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        altered = _with_governance(intake_report, risk_tier="tier1")
        incomplete = data_report.model_copy(update={"status": "EXECUTION_FAILED"})
        result = WebsiteAgent(fake_client).run(altered, incomplete, repo_target)

        assert result.failure_reason == "precondition_failed: data_status=EXECUTION_FAILED"

    def test_a_valid_report_is_not_refused_and_is_not_changed(
        self,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        before = intake_report.model_dump_json()
        result = WebsiteAgent(fake_client).run(intake_report, data_report, repo_target)

        assert result.status == "COMPLETE"
        assert intake_report.model_dump_json() == before

    def test_a_path_the_schema_did_not_choose_is_scrubbed(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        """A ``loc`` segment is a field name today, but an input key if the schema ever holds a
        dict, so the reason goes through ``scrub_host_text``: one line, no control character,
        bounded. The error is built by hand because the schema has nothing to make it with. The
        agent holds no token, so the scrub removes no secret by value here: that is the
        adapters' job, and this test does not claim it."""
        hostile = (
            "glpat-SECRET9f3kQ7xZ2mW \x1b[2J\x07\x7f\x85 sent to https://host.example/x"
            "\nsecond line"
        )
        error = ValidationError.from_exception_data(
            "IntakeReport",
            [
                {"type": "missing", "loc": ("governance", f"{hostile}{n}" * 20), "input": {}}
                for n in range(400)
            ],
        )

        def refuse(*_args: Any, **_kwargs: Any) -> IntakeReport:
            raise error

        monkeypatch.setattr(IntakeReport, "model_validate", refuse)
        result = WebsiteAgent(fake_client).run(intake_report, data_report, repo_target)

        reason = result.failure_reason
        assert reason is not None
        assert reason.startswith(INVALID)
        assert len(reason.splitlines()) == 1
        assert not any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in reason)
        assert len(reason) <= len(INVALID) + MAX_HOST_TEXT + NOTICE_ROOM
        assert "more characters not shown" in reason
        assert fake_client.projects == {}

    def test_a_path_is_named_once_and_an_error_on_the_whole_report_is_named_too(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        """Neither can happen with today's schema (it has no validator and no union that reports
        one field twice), so the error is built by hand: two errors at one path and one on the
        report as a whole, whose ``loc`` is empty."""
        error = ValidationError.from_exception_data(
            "IntakeReport",
            [
                {"type": "missing", "loc": ("governance", "risk_tier"), "input": {}},
                {"type": "missing", "loc": ("governance", "risk_tier"), "input": {}},
                {"type": "missing", "loc": (), "input": {}},
            ],
        )

        def refuse(*_args: Any, **_kwargs: Any) -> IntakeReport:
            raise error

        monkeypatch.setattr(IntakeReport, "model_validate", refuse)
        result = WebsiteAgent(fake_client).run(intake_report, data_report, repo_target)

        assert result.failure_reason == f"{INVALID}governance.risk_tier, <report>"

    def test_an_error_that_is_not_a_validation_error_is_not_turned_into_a_reason(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        """Only ``ValidationError`` is the ruling's refusal; a bug in the check must not read as
        a report that failed it."""

        def broken(*_args: Any, **_kwargs: Any) -> IntakeReport:
            raise TypeError("a bug, not a verdict on the report")

        monkeypatch.setattr(IntakeReport, "model_validate", broken)
        with pytest.raises(TypeError, match="a bug"):
            WebsiteAgent(fake_client).run(intake_report, data_report, repo_target)
        assert fake_client.projects == {}

    @pytest.mark.filterwarnings("ignore:Pydantic serializer warnings")
    def test_a_coercible_wrong_value_passes_and_the_state_is_built_from_the_checked_dump(
        self,
        fake_client: FakeRepoClient,
        intake_report: IntakeReport,
        data_report: Any,
        repo_target: RepoTarget,
    ) -> None:
        """Records a cost the operator accepted in Session 311, not a behaviour to want: the check
        is not strict, so ``affects_consumers="false"`` (what ``model_copy(update=...)`` lets
        through) is coerced by the check and passes, and the project is built from the dump that
        was checked, where the value is still the string, which the builders read as true.
        Making the check strict, or building from the validated copy, is a decision to make
        deliberately: this test then changes with it."""
        altered = _with_governance(intake_report, affects_consumers="false")
        result = WebsiteAgent(fake_client).run(altered, data_report, repo_target)

        assert result.status == "COMPLETE"
        assert "governance/eu_ai_act_compliance.md" in result.files_created
