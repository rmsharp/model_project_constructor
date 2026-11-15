"""Website Agent facade.

Thin wrapper around :func:`build_website_graph` that validates Pydantic
inputs, constructs the state dict, drives the graph to completion, and
returns a validated :class:`RepoProjectResult`.
"""

from __future__ import annotations

import dataclasses
from typing import Any, Literal

from pydantic import ValidationError

from model_project_constructor.agents.website._host_text import scrub_host_text
from model_project_constructor.agents.website.governance_templates import CIHostConfig
from model_project_constructor.agents.website.graph import build_website_graph
from model_project_constructor.agents.website.nodes import build_repo_project_result
from model_project_constructor.agents.website.protocol import RepoClient
from model_project_constructor.agents.website.state import initial_state
from model_project_constructor.schemas.v1.data import DataReport
from model_project_constructor.schemas.v1.intake import IntakeReport
from model_project_constructor.schemas.v1.repo import (
    RepoProjectResult,
    RepoTarget,
)


class WebsiteAgent:
    """High-level runner for the website graph.

    Usage::

        agent = WebsiteAgent(client)
        result = agent.run(intake_report, data_report, repo_target)
        assert result.status == "COMPLETE"
    """

    def __init__(
        self,
        client: RepoClient,
        *,
        ci_platform: Literal["gitlab", "github"] = "gitlab",
        ci_host_config: CIHostConfig | None = None,
    ):
        self.client = client
        self.ci_platform: Literal["gitlab", "github"] = ci_platform
        self.ci_host_config: CIHostConfig = ci_host_config or CIHostConfig()
        self.graph = build_website_graph(client)

    def run(
        self,
        intake_report: IntakeReport,
        data_report: DataReport,
        repo_target: RepoTarget,
    ) -> RepoProjectResult:
        """Drive the graph end-to-end and return a validated result.

        Expects both reports to have ``status == "COMPLETE"``. If either
        predecessor is incomplete, the website agent still runs — it's
        the orchestrator's job per §12 to halt the pipeline on upstream
        failures. We surface the precondition as a ``PARTIAL`` result
        with a clear ``failure_reason`` instead of raising.

        The intake report is checked once more after those two status checks and before the host
        is asked anything (``BACKLOG.md``, *What the scaffold still gets wrong after Larkspur
        point (2)*, ruling (iii)). Every shipped entry point validates a report where it reads
        one, but ``model_copy(update=...)`` and ``model_construct`` do not, and
        ``build_governance_files`` reads an unknown ``risk_tier`` as tier 4, so a report altered
        after it was validated used to create a project and commit it as tier 4. The check is not
        strict: a value pydantic coerces (``"false"`` for a ``bool``) passes, and the state is
        built from the dump that was checked, as it always was.
        """

        if intake_report.status != "COMPLETE":
            return _precondition_result(
                target=repo_target,
                reason=f"intake_status={intake_report.status}",
            )
        if data_report.status != "COMPLETE":
            return _precondition_result(
                target=repo_target,
                reason=f"data_status={data_report.status}",
            )
        intake_dump = intake_report.model_dump(mode="json")
        try:
            IntakeReport.model_validate(intake_dump)
        except ValidationError as error:
            return _precondition_result(
                target=repo_target,
                reason=f"intake_report_invalid={_invalid_paths(error)}",
            )

        thread_id = f"website::{intake_report.session_id}"
        config: dict[str, Any] = {"configurable": {"thread_id": thread_id}}
        state = initial_state(
            intake_report=intake_dump,
            data_report=data_report.model_dump(mode="json"),
            repo_target=repo_target.model_dump(mode="json"),
            ci_platform=self.ci_platform,
            ci_host_config=dataclasses.asdict(self.ci_host_config),
        )

        self.graph.invoke(state, config=config)
        final = self.graph.get_state(config).values
        return build_repo_project_result(final)


def _invalid_paths(error: ValidationError) -> str:
    """The fields ``error`` names, as dotted paths, each once, in the order it found them.

    Paths only: ``error.errors()`` also carries the rejected input and a message that quotes it,
    and neither is read, so no value of the report is in the text. A segment is a field name or a
    list position today and would be an input key if the schema ever held a dict, so the text goes
    through :func:`scrub_host_text`: one line, no control character, bounded in length.
    """
    paths: dict[str, None] = {}
    for detail in error.errors():
        # An error on the report as a whole has an empty ``loc``.
        paths[".".join(str(part) for part in detail["loc"]) or "<report>"] = None
    return scrub_host_text(", ".join(paths))


def _precondition_result(
    *,
    target: RepoTarget,
    reason: str,
) -> RepoProjectResult:
    from model_project_constructor.schemas.v1.repo import GovernanceManifest

    manifest = GovernanceManifest(
        model_registry_entry={},
        artifacts_created=[],
        risk_tier="tier_4_low",
        cycle_time="tactical",
        regulatory_mapping={},
    )
    return RepoProjectResult(
        status="FAILED",
        project_url="",
        project_id="",
        initial_commit_sha="",
        files_created=[],
        governance_manifest=manifest,
        failure_reason=f"precondition_failed: {reason}",
    )
