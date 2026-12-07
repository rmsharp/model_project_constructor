#!/usr/bin/env python3
"""First end-to-end pipeline run.

Drives the full Intake -> Data -> Website sequence using:
  - Pre-built fixture data for the Intake and Data stages (no LLM needed)
  - A FakeRepoClient that captures files in memory (no live host needed)

This is the recommended smoke test before graduating to live LLM calls
and a real GitLab/GitHub host.  See docs/tutorial.md for the full
walkthrough.

Usage
-----
    uv run python scripts/run_pipeline.py [OPTIONS]

Options:
    --run-id ID        Unique run identifier (default: auto-generated)
    --host HOST        "gitlab" or "github" (default: MPC_HOST if set, else
                       gitlab). A --live run refuses a --host that differs
                       from MPC_HOST.
    --checkpoint-dir   Where to write checkpoint envelopes
                       (default: .orchestrator/checkpoints)
    --live             Use a real repo host instead of FakeRepoClient.
                       Requires GITLAB_TOKEN or GITHUB_TOKEN in the
                       environment (see .env.example), and for github
                       MPC_NAMESPACE: an organization, or your own username.
    --llm {none,data,both}
                       Which stages use real Anthropic LLM calls.
                       "none" (default): fixture data for intake AND data
                                         (fastest, no API cost).
                       "data": intake fixture + real Anthropic data agent
                               (requires ANTHROPIC_API_KEY; ~$0.10-0.50/run
                               depending on --model).
                       "both": real Anthropic intake (scripted answers from
                               --intake-fixture) + real Anthropic data
                               agent (requires ANTHROPIC_API_KEY and
                               --intake-fixture; ~$0.15-0.75/run).
    --intake-fixture PATH
                       YAML fixture supplying scripted answers for the
                       intake interview. Required when --llm=both. See
                       tests/fixtures/subrogation.yaml for the schema.
    --model ID         Claude model used by BOTH the intake and data
                       stages when --llm is "data" or "both" (default:
                       claude-opus-4-7). Ignored when --llm=none.
    --provider NAME    LLM provider for BOTH stages when --llm is "data" or
                       "both" (default: anthropic). Routes through each
                       agent's make_llm_client factory. Ignored when
                       --llm=none.
    --db-url URL       SQLAlchemy URL for the data agent's database; use an
                       account that cannot write (the data agent also refuses
                       anything but a single read-only query). When omitted,
                       data quality checks are generated but not executed.
                       Ignored when --llm=none.
    --resume RUN_ID    Resume a previously checkpointed run from the first
                       missing envelope on disk. Overrides --run-id with
                       the resumed run's id. Reads
                       <checkpoint_dir>/<RUN_ID>/ to determine where to
                       pick up; rejects if the directory is missing or if
                       the run is already complete. See
                       docs/planning/resume-from-checkpoint-plan.md §7.3.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from collections.abc import Mapping
from pathlib import Path

# ---------------------------------------------------------------------------
# Ensure the project root is on sys.path so this script works whether
# invoked via `uv run python scripts/run_pipeline.py` or directly.
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "packages" / "data-agent" / "src"))

from model_project_constructor.agents.website._host_text import (  # noqa: E402
    MAX_HOST_TEXT,
    NOTICE_ROOM,
    scrub_host_text,
)
from model_project_constructor.agents.website.agent import WebsiteAgent  # noqa: E402
from model_project_constructor.agents.website.fake_client import FakeRepoClient  # noqa: E402
from model_project_constructor.agents.website.governance_templates import (  # noqa: E402
    CIHostConfig,
)
from model_project_constructor.orchestrator import (  # noqa: E402
    CheckpointStore,
    MetricsRegistry,
    OrchestratorSettings,
    PipelineConfig,
    ResumeInconsistent,
    ResumePoint,
    determine_resume_point,
    make_logged_runner,
    make_measured_runner,
    run_pipeline,
    skipped_stages,
)
from model_project_constructor.orchestrator.config import (  # noqa: E402
    DEFAULT_CHECKPOINT_DIR,
    DEFAULT_HOST,
    REPO_PLATFORMS,
    ConfigError,
    validate_namespace,
)
from model_project_constructor.orchestrator.logging import _class_name  # noqa: E402
from model_project_constructor.orchestrator.run_choices import checked_host_url  # noqa: E402
from model_project_constructor.schemas.v1.data import DataReport  # noqa: E402
from model_project_constructor.schemas.v1.intake import IntakeReport  # noqa: E402
from model_project_constructor.schemas.v1.repo import RepoTarget  # noqa: E402

FIXTURE_DIR = PROJECT_ROOT / "tests" / "fixtures"

# The pilot entrypoint deliberately defaults to the highest-quality model for
# first-impression runs, so "was it the model?" is never a confounding variable
# when judging output (PROJECT_LEARNINGS.md #20, Session 24 — the operator
# overrode a sonnet recommendation here). This is an *intentional* two-tier
# default: this pilot script uses Opus, while the library/CLI clients default to
# the cheaper Sonnet (their ``DEFAULT_MODEL``) for iteration. Single-sourced as a
# named constant so the value is written exactly once and is not mistaken for an
# accidental drift from the client defaults (multi-provider-llm-plan.md Trap 4).
PILOT_DEFAULT_MODEL = "claude-opus-4-7"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_intake_fixture() -> IntakeReport:
    """Load the subrogation intake report fixture."""
    path = FIXTURE_DIR / "subrogation_intake.json"
    return IntakeReport.model_validate_json(path.read_text(encoding="utf-8"))


def load_data_fixture() -> DataReport:
    """Load the sample data report fixture."""
    path = FIXTURE_DIR / "sample_datareport.json"
    return DataReport.model_validate_json(path.read_text(encoding="utf-8"))


#: The GitHub owner a DRY run previews when ``MPC_NAMESPACE`` is unset. It is a made-up name, and a
#: LIVE run never falls back to it (:func:`require_namespace_for_live_run`): on GitHub a name that
#: belongs to a person and not an organisation used to create the project in the token owner's
#: personal account and report success (readiness audit of 2026-12-04, finding R2).
GITHUB_PREVIEW_NAMESPACE = "my-org"

#: The GitLab group a run creates its project in when ``MPC_NAMESPACE`` is unset. The per-host
#: default namespace is deployment policy, not host wiring (O3 plan §11), so it is not in
#: ``REPO_PLATFORMS``; on GitLab a group that does not exist is a 404, and nothing is created.
GITLAB_DEFAULT_NAMESPACE = "data-science/model-drafts"


def default_checkpoint_dir(env: Mapping[str, str] | None = None) -> Path:
    """Where runs are saved when ``--checkpoint-dir`` is not given: ``MPC_CHECKPOINT_DIR``, else
    ``.orchestrator/checkpoints``.

    The variable was documented (``OPERATIONS.md`` §1, ``.env.example``) and read by
    ``OrchestratorSettings``, but until Session 330 this script ignored it, so a run and its
    ``--resume`` looked in different places from what the documents said (readiness audit of
    2026-12-04, finding F5). A blank value counts as unset, where ``OrchestratorSettings`` would
    read it as the current folder.
    """
    source = os.environ if env is None else env
    raw = source.get("MPC_CHECKPOINT_DIR", "").strip()
    return Path(raw).expanduser() if raw else DEFAULT_CHECKPOINT_DIR


def require_namespace_for_live_run(
    host: str, *, live: bool, env: Mapping[str, str] | None = None
) -> None:
    """Refuse a ``--live`` GitHub run that was not told where to create its project.

    A live run sends a credential and creates a repository, so "where?" is a question only the
    operator can answer: the preview name :data:`GITHUB_PREVIEW_NAMESPACE` could belong to anyone.
    The check is made before anything is built, a checkpoint written or a model called, like
    :func:`resolve_host`'s. A dry run sends nothing and keeps the preview name. GitLab keeps its
    default group: a group that does not exist is a 404 there, and nothing is created anywhere
    else (the audit's R2 is the GitHub failure; this does not change GitLab's behaviour).

    A blank ``MPC_NAMESPACE`` counts as unset, as it does in ``OrchestratorSettings``.

    Raises :class:`ConfigError` (the caller turns it into a usage error).
    """
    if not live or host != "github":
        return
    source = os.environ if env is None else env
    if source.get("MPC_NAMESPACE", "").strip():
        return
    raise ConfigError(
        "A --live GitHub run needs MPC_NAMESPACE: the organisation to create the project in, "
        "or your own GitHub username to create it in your personal account. There is no "
        f"default ({GITHUB_PREVIEW_NAMESPACE!r} is only what a dry run shows), because a name "
        "that is not yours would otherwise create the project somewhere you did not choose."
    )


def resolve_host_url(host: str, env: Mapping[str, str] | None = None) -> str:
    """The address of ``host``'s API this run calls: ``MPC_HOST_URL``, else the host's public one.

    Read once in ``main()`` and handed to both :func:`build_repo_target` (what is shown and saved)
    and :func:`build_website_runner` (what the adapter calls). Until Session 330 each read the
    environment for itself, so nothing held the two to one value. A blank value counts as unset,
    and an address carrying a user name, password, query or fragment is refused
    (:func:`~model_project_constructor.orchestrator.run_choices.checked_host_url`): a token there
    would be printed and saved. Raises :class:`ConfigError`.
    """
    source = os.environ if env is None else env
    raw = source.get("MPC_HOST_URL", "")
    return checked_host_url(raw) if raw.strip() else REPO_PLATFORMS[host].default_api_url


def resolve_namespace(host: str, env: Mapping[str, str] | None = None) -> str:
    """The group or organisation this run's project is created in: ``MPC_NAMESPACE``, else the
    host's default (:data:`GITLAB_DEFAULT_NAMESPACE`, or GitHub's preview name, which a live run
    never reaches: :func:`require_namespace_for_live_run`).

    A blank value counts as unset, as it does in ``OrchestratorSettings`` and in the GitHub check;
    until Session 330 this one place used it as the name. Raises :class:`ConfigError` for a URL.
    """
    source = os.environ if env is None else env
    raw = source.get("MPC_NAMESPACE", "").strip()
    if raw:
        return validate_namespace(raw)
    return GITHUB_PREVIEW_NAMESPACE if host == "github" else GITLAB_DEFAULT_NAMESPACE


def build_repo_target(host: str, *, host_url: str, namespace: str) -> RepoTarget:
    """Build a RepoTarget for ``host`` from the address and owner resolved for this run."""
    return RepoTarget(
        host_url=host_url,
        namespace=namespace,
        project_name_hint="subrogation_pilot",
        visibility="private",
    )


def build_data_runner(*, llm_mode: str, db_url: str | None, model: str, provider: str):
    """Return a DataRunner callable.

    In "none" mode, returns a closure that serves the fixture DataReport
    regardless of the request — preserves Scope A behavior.
    In "data" or "both" mode, binds a real
    ``DataAgent(make_llm_client(provider, model=model), db)`` to its ``.run``
    method, which already matches the ``DataRunner`` shape.

    The client is told which SQL dialect to write for, derived from ``db_url``
    so the prompt cannot drift from the database the SQL is executed against.
    With no ``--db-url`` there is no target to name and the dialect stays
    unstated (the pre-dialect prompt).
    """
    if llm_mode == "none":
        data = load_data_fixture()
        return lambda _req: data

    from model_project_constructor_data_agent.agent import DataAgent
    from model_project_constructor_data_agent.db import ReadOnlyDB, sql_dialect_from_url
    from model_project_constructor_data_agent.factory import make_llm_client

    llm = make_llm_client(
        provider,
        model=model,
        sql_dialect=sql_dialect_from_url(db_url) if db_url else None,
    )
    db = ReadOnlyDB(db_url) if db_url else None
    return DataAgent(llm=llm, db=db).run


def _draft_incomplete_from_exception(
    *,
    exc: BaseException,
    stakeholder_id: str,
    session_id: str,
) -> IntakeReport:
    """Build a minimal DRAFT_INCOMPLETE IntakeReport from a failed run.

    Used by ``build_intake_runner`` to convert an exception raised during
    ``IntakeAgent.run_scripted`` (exhausted script, max-turn overflow,
    Anthropic SDK error, pydantic validation failure) into a typed report
    that the orchestrator can halt on with FAILED_AT_INTAKE instead of
    crashing the script. Reason code is the exception's class name and
    nothing the exception said: a model client or a gateway can quote the
    request headers, and so the API key, in its message, and this string is
    copied into ``failure_reason``, printed as ``Failure: ...`` and saved in
    ``IntakeReport.json``. ``_class_name`` is the run log's fail-closed rule: a
    name that is not a short ASCII identifier is replaced, and reading it cannot
    raise, which matters here because this runs inside an ``except`` block. (The
    website stage keeps a looser copy that reads the name unguarded; the
    ``BACKLOG.md`` item on ``_website_failure`` files it.)
    """
    from datetime import UTC, datetime

    from model_project_constructor.schemas.v1.intake import (
        EstimatedValue,
        GovernanceMetadata,
        ModelSolution,
    )

    reason = _class_name(exc)
    return IntakeReport(
        status="DRAFT_INCOMPLETE",
        missing_fields=[f"interview_aborted: {reason}"],
        business_problem="(unavailable — interview aborted before draft)",
        proposed_solution="(unavailable — interview aborted before draft)",
        model_solution=ModelSolution(
            target_variable=None,
            target_definition="(unavailable)",
            candidate_features=[],
            model_type="other",
            evaluation_metrics=[],
            is_supervised=False,
        ),
        estimated_value=EstimatedValue(
            narrative="(unavailable — interview aborted before draft)",
            annual_impact_usd_low=None,
            annual_impact_usd_high=None,
            confidence="low",
            assumptions=[],
        ),
        governance=GovernanceMetadata(
            cycle_time="tactical",
            cycle_time_rationale="(unavailable — interview aborted)",
            risk_tier="tier_3_moderate",
            risk_tier_rationale="(unavailable — interview aborted)",
            regulatory_frameworks=[],
            affects_consumers=False,
            uses_protected_attributes=False,
        ),
        stakeholder_id=stakeholder_id,
        session_id=session_id,
        created_at=datetime.now(UTC),
        questions_asked=0,
        revision_cycles=0,
    )


def build_intake_runner(
    *, llm_mode: str, fixture_path: str | None, model: str, provider: str
):
    """Return an IntakeRunner callable.

    In "none" or "data" mode, serves the fixture IntakeReport — intake
    stays deterministic.
    In "both" mode, drives ``IntakeAgent.run_scripted`` with real
    Anthropic-generated questions and fixture-supplied answers. Exceptions
    (exhausted script, rate limits, parse errors) are converted to a
    DRAFT_INCOMPLETE report so the orchestrator halts with
    FAILED_AT_INTAKE cleanly.
    """
    if llm_mode in ("none", "data"):
        intake = load_intake_fixture()
        return lambda: intake

    if fixture_path is None:
        raise SystemExit("--llm both requires --intake-fixture")

    from model_project_constructor.agents.intake.agent import IntakeAgent
    from model_project_constructor.agents.intake.factory import make_llm_client
    from model_project_constructor.agents.intake.fixture import (
        answers_from_fixture,
        load_fixture,
        review_sequence_from_fixture,
    )

    fixture = load_fixture(fixture_path)
    llm = make_llm_client(provider, model=model)
    agent = IntakeAgent(llm=llm)
    stakeholder_id = fixture["stakeholder_id"]
    session_id = fixture["session_id"]

    def runner() -> IntakeReport:
        try:
            return agent.run_scripted(
                stakeholder_id=stakeholder_id,
                session_id=session_id,
                domain=fixture.get("domain", "pc_claims"),
                initial_problem=fixture.get("initial_problem"),
                interview_answers=answers_from_fixture(fixture),
                review_responses=review_sequence_from_fixture(fixture),
            )
        except Exception as exc:
            return _draft_incomplete_from_exception(
                exc=exc,
                stakeholder_id=stakeholder_id,
                session_id=session_id,
            )

    return runner


def build_ci_host_config() -> CIHostConfig:
    """Build a :class:`CIHostConfig` from the ``MPC_CI_*`` env vars (Phase C3b).

    These override the enterprise-host values baked into generated projects'
    CI/pre-commit config — unset vars keep today's public defaults. Read
    directly here (matching the ``MPC_HOST_URL``/``MPC_NAMESPACE`` pattern
    above), not via ``OrchestratorSettings``, since this is generated-project
    config, not orchestrator/host wiring.
    """
    overrides: dict[str, str] = {}
    for env_var, field in (
        ("MPC_CI_BASE_IMAGE", "base_image"),
        ("MPC_CI_INDEX_URL", "index_url"),
        ("MPC_CI_ACTION_PREFIX", "action_prefix"),
        ("MPC_CI_PRE_COMMIT_REPO", "pre_commit_repo"),
    ):
        value = os.environ.get(env_var)
        if value:
            overrides[field] = value
    return CIHostConfig(**overrides)


def resolve_host(
    flag: str | None, *, live: bool, env: Mapping[str, str] | None = None
) -> str:
    """Return the one host this run is for, from ``--host`` and ``MPC_HOST``.

    Until Larkspur point (3) the two were read separately: ``--host`` (default
    ``gitlab``) chose the adapter and ``MPC_HOST`` (default ``gitlab``) chose which
    token ``OrchestratorSettings`` returned, so ``--host github --live`` with
    ``GITLAB_TOKEN`` set sent the GitLab token to ``api.github.com``, and
    ``MPC_HOST=github --live`` with no flag sent the GitHub token to ``gitlab.com``.

    The rule (operator ruling, Session 292): whichever of the two is given is used; a
    LIVE run whose two disagree is refused, because it sends a credential and the
    only safe answer to "which host?" is one the operator stated twice the same way.
    A dry run reads no token, so there the flag simply wins and a stale ``MPC_HOST``
    is not an error. Neither given means ``gitlab``.

    ``MPC_HOST`` is "given" when it is set at all, blank included, and must then name a
    host: a live run always had to, and a dry run with no ``--host`` now has to as well
    (it never read the variable before Session 292), to know which host to preview.

    Raises :class:`ConfigError` (the caller turns it into a usage error).
    """
    source = os.environ if env is None else env
    if flag is not None and not live:
        return flag
    raw = source.get("MPC_HOST")
    # ``OrchestratorSettings`` is the one parser of ``MPC_HOST`` (strip, lower-case,
    # one sentence for a name that is not a host), so ask it instead of repeating it.
    from_env = None if raw is None else OrchestratorSettings.from_env({"MPC_HOST": raw}).host
    if flag is None:
        return from_env or DEFAULT_HOST
    if from_env is not None and from_env != flag:
        raise ConfigError(
            f"--host {flag} disagrees with MPC_HOST={from_env}. A live run needs one host "
            f"to choose both the token it reads and the address it calls; set them to "
            f"the same host, or unset MPC_HOST to follow --host."
        )
    return flag


def build_website_runner(*, host: str, live: bool, host_url: str | None = None):
    """Return a WebsiteRunner callable.

    In fake mode, uses FakeRepoClient (in-memory, no credentials).
    In live mode, constructs the real adapter for ``host`` with ``host``'s token, calling
    ``host_url`` (``main()`` passes the one it resolved; ``None`` reads it as
    :func:`resolve_host_url` does).
    """
    ci_platform = host
    ci_host_config = build_ci_host_config()

    if not live:
        client = FakeRepoClient()
        agent = WebsiteAgent(
            client, ci_platform=ci_platform, ci_host_config=ci_host_config
        )
        return agent.run, client  # return client so we can inspect files

    # Live mode: build the real adapter. The settings are read FOR ``host``, not for
    # whatever ``MPC_HOST`` says: the token is chosen by ``settings.host`` and the adapter
    # by ``host``, and two different hosts there send one host's token to the other.
    if host_url is None:
        host_url = resolve_host_url(host)
    settings = OrchestratorSettings.from_env(
        {**os.environ, "MPC_HOST": host, "MPC_HOST_URL": host_url}
    )
    token = settings.require_host_token()

    # The registry decides which adapter to build (its factory lazy-imports the
    # SDK). ``host`` came from argparse ``choices=sorted(REPO_PLATFORMS)``, so the
    # lookup cannot miss; an unknown host fails loud (KeyError) rather than
    # silently falling through to GitLab as the old ``else`` branch did.
    client = REPO_PLATFORMS[host].adapter_factory(
        host_url=host_url, private_token=token
    )

    agent = WebsiteAgent(
        client, ci_platform=ci_platform, ci_host_config=ci_host_config
    )
    return agent.run, None  # no fake client to inspect


def instrument(runner, *, name: str, config: PipelineConfig, metrics: MetricsRegistry):
    """Wrap a runner with logging + metrics."""
    return make_logged_runner(
        make_measured_runner(runner, agent_name=name, registry=metrics),
        agent_name=name,
        run_id=config.run_id,
        correlation_id=config.correlation_id,
    )


# ---------------------------------------------------------------------------
# Resume helpers (Phase 3 of resume-from-checkpoint-plan.md §7.3)
# ---------------------------------------------------------------------------


def _resume_preflight(checkpoint_dir: Path, run_id: str) -> None:
    """Reject ``--resume <run_id>`` when no checkpoint directory exists.

    Plan §6.6 + §8.1: the pipeline-level ``determine_resume_point`` returns
    ``"intake"`` for an empty checkpoint dir (i.e. it would silently start
    fresh), but the CLI rejects this case because from an operator's
    perspective ``--resume`` on a bare run_id is almost certainly a typo.
    """
    run_dir = checkpoint_dir / run_id
    if not run_dir.exists():
        print(
            f"Run {run_id!r} has no checkpoints at {run_dir}. "
            f"Start a new run without --resume.",
            file=sys.stderr,
        )
        sys.exit(2)


def _handle_already_complete(store: CheckpointStore, run_id: str) -> None:
    """Translate the ``already_complete`` resume point into operator output.

    Plan §6.4 + §8.2: the result file may be ``COMPLETE`` (idempotent
    no-op, exit 0) OR ``FAILED`` (operator must opt in to retry by
    deleting the result file, exit 2). We read the saved result JSON
    rather than re-loading the envelope because the terminal artifact is
    a plain ``RepoProjectResult`` model dump (not envelope-wrapped per
    ``CheckpointStore.save_result``).
    """
    result_path = store._result_path(run_id, "RepoProjectResult")  # noqa: SLF001
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    status = payload.get("status", "UNKNOWN")
    # The address is the host's words (BACKLOG route 8). The adapters scrub what a host says NOW;
    # this one was read back from a file that may predate them, and ``json.loads`` has turned the
    # file's escapes into real control characters again. The room for the notice leaves an address
    # the adapter already cut as it was saved, instead of cutting it again with a false count.
    project_url = (
        scrub_host_text(payload.get("project_url") or "", limit=MAX_HOST_TEXT + NOTICE_ROOM)
        or "(no project URL recorded)"
    )

    if status == "COMPLETE":
        print(
            f"Run {run_id!r} is already complete. Nothing to resume. "
            f"Result: {project_url}"
        )
        sys.exit(0)
    print(
        f"Run {run_id!r} ended with status={status!r} at the website stage. "
        f"Delete {result_path} to retry the website stage, or start a new run.",
        file=sys.stderr,
    )
    sys.exit(2)


def _resolve_resume(
    checkpoint_dir: Path, run_id: str
) -> ResumePoint:
    """Run pre-flight + ``determine_resume_point`` + terminal-state branching.

    Returns the :class:`ResumePoint` to feed into ``PipelineConfig.resume_from``
    when execution should proceed. Exits the process directly for the
    rejection paths (S0 missing dir, ``already_complete``, inconsistent
    envelopes) so ``main()`` can stay linear.
    """
    _resume_preflight(checkpoint_dir, run_id)
    store = CheckpointStore(checkpoint_dir)
    try:
        point = determine_resume_point(store, run_id)
    except ResumeInconsistent as exc:
        print(
            f"Checkpoint directory for run {run_id!r} has inconsistent envelopes: "
            f"{exc}. Manual intervention required.",
            file=sys.stderr,
        )
        sys.exit(2)
    if point == "already_complete":
        _handle_already_complete(store, run_id)
    return point


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the Model Project Constructor pipeline end-to-end.",
    )
    parser.add_argument(
        "--run-id",
        default=f"run_{uuid.uuid4().hex[:8]}",
        help="Unique run identifier (default: auto-generated)",
    )
    parser.add_argument(
        "--host",
        choices=sorted(REPO_PLATFORMS),
        default=None,
        help=(
            "Target repo host (default: MPC_HOST if set, else gitlab). A --live run "
            "refuses --host and MPC_HOST that name different hosts, because the token "
            "is chosen by one and the address by the other."
        ),
    )
    parser.add_argument(
        "--checkpoint-dir",
        type=Path,
        default=None,
        help=(
            "Checkpoint directory (default: MPC_CHECKPOINT_DIR if set, else "
            ".orchestrator/checkpoints)"
        ),
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help=(
            "Use a real repo host (requires host token in env, and for github "
            "MPC_NAMESPACE: an organization, or your own username)"
        ),
    )
    parser.add_argument(
        "--demo",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "Run the demonstration: the built-in example interview and example data "
            "(tests/fixtures/) instead of a real interview"
        ),
    )
    parser.add_argument(
        "--llm",
        choices=["none", "data", "both"],
        default="none",
        help=(
            "Which stages use real Anthropic LLM calls "
            "(default: none = fixture data)"
        ),
    )
    parser.add_argument(
        "--intake-fixture",
        default=None,
        help=(
            "YAML fixture supplying scripted intake answers "
            "(required when --llm=both; ignored otherwise)"
        ),
    )
    parser.add_argument(
        "--model",
        default=PILOT_DEFAULT_MODEL,
        help=(
            "Claude model for the intake AND data agents when --llm is "
            "'data' or 'both' (default: claude-opus-4-7, the pilot-quality "
            "default; ignored when --llm=none)"
        ),
    )
    parser.add_argument(
        "--provider",
        default="anthropic",
        help=(
            "LLM provider for the intake AND data agents when --llm is "
            "'data' or 'both' (default: anthropic; ignored when --llm=none). "
            "Routes through each agent's make_llm_client factory."
        ),
    )
    parser.add_argument(
        "--db-url",
        default=None,
        help=(
            "SQLAlchemy URL for the data agent's database; use an account that "
            "cannot write (the data agent also refuses anything but a single "
            "read-only query) "
            "(default: None = quality checks generated but not executed; "
            "ignored when --llm=none)"
        ),
    )
    parser.add_argument(
        "--resume",
        default=None,
        metavar="RUN_ID",
        help=(
            "Resume the previously-checkpointed run RUN_ID from the first "
            "missing envelope on disk. Overrides --run-id. Rejects if the "
            "checkpoint directory is missing or the run is already complete."
        ),
    )
    parser.add_argument(
        "--inventory-from-intake",
        action="store_true",
        help=(
            "Derive a DataSourceInventory from the intake interview "
            "transcript (IntakeReport.qa_pairs) and pass it to the data "
            "agent. Default off preserves pre-Phase-4 behavior."
        ),
    )
    parser.add_argument(
        "--curated-inventory",
        type=Path,
        default=None,
        metavar="PATH",
        help=(
            "Load a curated DataSourceInventory JSON file (single file; "
            "format matches the data-agent `discover` subcommand output) "
            "and pass it to the data agent. When combined with "
            "--inventory-from-intake, curated entries win on duplicate "
            "fully_qualified_name; interview entries enrich (do not "
            "override) per data-source-inventory-contract-plan.md "
            "§9 Phase 4 bullet 3."
        ),
    )
    args = parser.parse_args()
    if args.checkpoint_dir is None:
        args.checkpoint_dir = default_checkpoint_dir()

    # Fail fast: --llm both requires --intake-fixture.
    if args.llm == "both" and not args.intake_fixture:
        parser.error("--llm both requires --intake-fixture")

    # One host for the whole run (banner, repo target, CI manifest, token, adapter):
    # settled here, before anything is built or any checkpoint is written.
    try:
        args.host = resolve_host(args.host, live=args.live)
        require_namespace_for_live_run(args.host, live=args.live)
        host_url = resolve_host_url(args.host)
        namespace = resolve_namespace(args.host)
    except ConfigError as exc:
        parser.error(str(exc))

    # --- Resume resolution (Phase 3 of resume-from-checkpoint-plan.md) ---
    # When --resume is set, override the auto-generated run_id with the
    # resumed run's id (plan §11 risk #3) BEFORE the banner prints. The
    # helper exits the process for S0/already_complete/inconsistent paths.
    resume_point: ResumePoint | None = None
    if args.resume:
        args.run_id = args.resume
        resume_point = _resolve_resume(args.checkpoint_dir, args.resume)

    # --- Banner ---
    mode = "LIVE" if args.live else "FAKE (dry run)"
    if args.llm == "none":
        llm_label = "fixture"
    elif args.llm == "data":
        llm_label = f"data={args.model}"
    else:
        llm_label = f"intake+data={args.model}"
    print(f"\n{'=' * 60}")
    print("  Model Project Constructor — End-to-End Pipeline Run")
    print(f"  Mode: {mode}  |  Host: {args.host}  |  LLM: {llm_label}")
    if resume_point is not None:
        print(f"  Run ID: {args.run_id}  (RESUMED from: {resume_point})")
        skipped = skipped_stages(resume_point)
        if skipped:
            print(f"  Skipping: {', '.join(skipped)}")
    else:
        print(f"  Run ID: {args.run_id}")
    print(f"{'=' * 60}\n")

    # --- Load fixture data ---
    print("[1/5] Loading fixture data...")
    if args.llm == "both":
        print(f"      Intake: real Anthropic (model={args.model}, "
              f"scripted answers from {args.intake_fixture})")
    else:
        intake_preview = load_intake_fixture()
        print(f"      Intake: {intake_preview.model_solution.target_variable} "
              f"({intake_preview.model_solution.model_type}) [fixture]")
    if args.llm == "none":
        data_preview = load_data_fixture()
        print(f"      Data:   {len(data_preview.primary_queries)} queries "
              f"(fixture), "
              f"{len(data_preview.confirmed_expectations)} confirmed expectations")
    else:
        print(f"      Data:   real Anthropic "
              f"(model={args.model}, "
              f"db={'connected' if args.db_url else 'disconnected'})")

    # --- Build config ---
    print("[2/5] Building pipeline config...")
    repo_target = build_repo_target(args.host, host_url=host_url, namespace=namespace)
    config = PipelineConfig(
        run_id=args.run_id,
        repo_target=repo_target,
        checkpoint_dir=args.checkpoint_dir,
        resume_from=resume_point,
        inventory_from_intake=args.inventory_from_intake,
        curated_inventory_path=args.curated_inventory,
    )
    print(f"      Target: {repo_target.namespace} on {repo_target.host_url}")
    print(f"      Checkpoints: {config.checkpoint_dir}")

    # --- Build runners ---
    print("[3/5] Wiring runners...")
    website_runner, fake_client = build_website_runner(
        host=args.host,
        live=args.live,
        host_url=host_url,
    )
    metrics = MetricsRegistry()

    intake_runner = instrument(
        build_intake_runner(
            llm_mode=args.llm,
            fixture_path=args.intake_fixture,
            model=args.model,
            provider=args.provider,
        ),
        name="intake", config=config, metrics=metrics,
    )
    data_runner = instrument(
        build_data_runner(
            llm_mode=args.llm,
            db_url=args.db_url,
            model=args.model,
            provider=args.provider,
        ),
        name="data", config=config, metrics=metrics,
    )
    website_runner_instrumented = instrument(
        website_runner, name="website", config=config, metrics=metrics,
    )
    print("      Runners ready.")

    # --- Run pipeline ---
    print("[4/5] Running pipeline...")
    result = run_pipeline(
        config,
        intake_runner=intake_runner,
        data_runner=data_runner,
        website_runner=website_runner_instrumented,
    )
    metrics.record_run(result.status)

    # --- Report ---
    print("\n[5/5] Pipeline complete.")
    print(f"\n{'=' * 60}")
    print("  RESULT")
    print(f"{'=' * 60}")
    print(f"  Status:  {result.status}")
    if result.project_url:
        print(f"  Project: {result.project_url}")
    if result.failure_reason:
        print(f"  Failure: {result.failure_reason}")

    # Show metrics
    snap = metrics.snapshot()
    print("\n  Metrics:")
    print(f"    Total runs:  {snap.run_count}")
    print(f"    Status dist: {snap.status_counts}")
    for agent_name, latency in snap.agent_latency.items():
        print(f"    {agent_name}: {latency.mean_ms:.0f}ms avg "
              f"({latency.count} call(s))")

    # Show checkpoint files
    checkpoint_dir = config.checkpoint_dir / args.run_id
    if checkpoint_dir.exists():
        files = sorted(checkpoint_dir.iterdir())
        print(f"\n  Checkpoints ({checkpoint_dir}):")
        for f in files:
            size = f.stat().st_size
            print(f"    {f.name} ({size:,} bytes)")

    # Show generated files (fake mode only)
    if fake_client and fake_client.projects:
        project = next(iter(fake_client.projects.values()))
        print(f"\n  Generated project: {project.url}")
        print(f"  Files ({len(project.files)}):")
        for path in sorted(project.files):
            print(f"    {path}")

    print(f"\n{'=' * 60}\n")

    # Exit with appropriate code
    sys.exit(0 if result.status == "COMPLETE" else 1)


if __name__ == "__main__":
    main()
