# Model Project Constructor

**Version:** 0.3.0

Multi-agent pipeline that turns a business model idea into a governance-scaffolded GitLab or GitHub project. Given a stakeholder interview, it produces (1) a structured intake report, (2) a data collection plan with validated SQL and a datasheet, and (3) a draft model-build repository with proportional governance artifacts for the claims domain of a property-and-casualty insurer.

The repository, the source tree (`src/model_project_constructor/`) and the import package all use `model_project_constructor`. Only the PyPI distribution names keep hyphens (`model-project-constructor`, `model-project-constructor-data-agent`) — under PEP 503 normalization that is the same name, not a different one.

**Tutorial (published):** https://rmsharp.github.io/model_project_constructor/tutorial/

**Worked example (a made-up company, no API key needed):** [`examples/larkspur_mutual/`](examples/larkspur_mutual/README.md) runs the whole pipeline on a fictitious insurer and lists what it found wrong.

## Status

Early implementation. Phases and session boundaries are tracked in `SESSION_NOTES.md`; the authoritative design document is `docs/architecture-history/architecture-plan.md` (archived concept-era plan — see `docs/methodology/PROJECT_CONVENTIONS.md` §3).

| Phase | Scope | State |
|------:|-------|-------|
| 1 | Repo skeleton + v1 Pydantic schemas + envelope + registry | Complete |
| 2A | Data Agent core + LangGraph flow + AST decoupling test | Complete |
| 2B | Data Agent standalone package + CLI + Python API | Complete |
| 3A | Intake Agent core + LangGraph + CLI | Complete |
| 3B | Intake Agent Web UI (FastAPI + SSE + HTMX + SQLite) | Complete |
| 4A | Website Agent core + GitLab scaffolding (non-governance) | Complete |
| 4B | Website Agent governance scaffolding + retry-backoff + repo-host adapter (GitHub/GitLab abstraction) | Complete |
| 5 | Orchestrator + adapters + end-to-end | Complete |
| 6 | Production hardening (structured logging, metrics, env-var config, CI, runbooks) | Complete |

## Architecture in one screen

```
Stakeholder ──▶ Intake Agent ──▶ IntakeReport ──▶ adapter ──▶ DataRequest
                                                                   │
                                                                   ▼
                                                              Data Agent
                                                                   │
                                                                   ▼
                                                              DataReport
                                                                   │
                                                  IntakeReport + DataReport
                                                                   │
                                                                   ▼
                                                            Website Agent
                                                                   │
                                                                   ▼
                                                  GitLab/GitHub project (draft)
```

Each agent internally uses LangGraph for state management while the top-level orchestrator is a sequential script. The Data Agent is structurally decoupled from `IntakeReport` (constraint C4) so it can be reused standalone by analysts for ad-hoc query generation; it is distributed as a separate installable package `model-project-constructor-data-agent` under `packages/data-agent/` with its own `pyproject.toml`, CLI (`model-data-agent run`), and `USAGE.md`. An AST-based test in `tests/test_data_agent_decoupling.py` enforces the decoupling at CI time.

## Repository layout

```
src/model_project_constructor/          # main "orchestrator" package
  schemas/v1/                           # IntakeReport, RepoTarget / RepoProjectResult, governance types
  schemas/v1/data.py                    # re-exports data schemas from the standalone
  schemas/envelope.py                   # HandoffEnvelope
  schemas/registry.py                   # payload registry for versioned hand-offs
  agents/data/                          # thin re-export shims onto the standalone package
  agents/intake/                        # Intake Agent: LangGraph flow + CLI (Phase 3A)
    state.py, protocol.py, nodes.py, graph.py
    agent.py                            # IntakeAgent facade (fixture + scripted modes)
    fixture.py                          # FixtureLLMClient + YAML loader
    anthropic_client.py                 # concrete IntakeLLMClient using Claude
    cli.py, __main__.py                 # typer CLI (model-intake-agent / python -m)
  ui/intake/                            # Intake Agent Web UI (Phase 3B)
    app.py                              # FastAPI app + routes + SSE endpoint
    runner.py                           # IntakeSessionStore: InertSqliteSaver + per-session graph
    saver.py                            # InertSqliteSaver: reads stored JSON as data, never a call
    templates.py                        # minimal HTMX pages (question/review/complete)
  agents/website/                       # Website Agent (Phase 4A base + 4B governance + GitHub/GitLab abstraction)
    state.py, protocol.py, nodes.py, graph.py
    agent.py                            # WebsiteAgent facade (run(intake, data, target))
    templates.py                        # pure-python base file content generators
    governance_templates.py             # 4B governance artifact generators (§8.2 tier fan-out)
    fake_client.py                      # in-memory repo-host stand-in for tests + CLI
    gitlab_adapter.py                   # production adapter via direct httpx calls
    github_adapter.py                   # production adapter via direct httpx calls
    cli.py, __main__.py                 # typer CLI (--host gitlab|github, --fake or --private-token)
  orchestrator/                         # Phase 5/6: sequential pipeline driver (Intake → Data → Website) + observability
    pipeline.py                         # run_pipeline(config, *, intake_runner, data_runner, website_runner)
    adapters.py                         # intake_report_to_data_request() — the only IntakeReport↔DataRequest site
    checkpoints.py                      # CheckpointStore: envelopes + terminal RepoProjectResult on disk
    config.py                           # OrchestratorSettings.from_env() — env-var driven config, no hardcoded secrets
    logging.py                          # make_logged_runner() — structured start/end/error events with run_id/correlation_id
    metrics.py                          # MetricsRegistry + make_measured_runner() — in-memory counts + per-agent latency
packages/data-agent/                    # standalone: model-project-constructor-data-agent
  pyproject.toml                        # independent distribution
  USAGE.md                              # CLI + Python API documentation
  src/model_project_constructor_data_agent/
    agent.py, graph.py, nodes.py, state.py   # LangGraph flow
    schemas.py                                # DataRequest, DataReport, PrimaryQuery, QC, Datasheet
    db.py, sql_validation.py, llm.py          # Protocol + SQLAlchemy wrapper + sqlparse
    anthropic_client.py                       # concrete LLMClient using Claude
    cli.py, __main__.py                       # typer CLI (model-data-agent run)
tests/
  schemas/                              # 99 schema tests
  agents/data/                          # 23 end-to-end Data Agent tests
  agents/intake/                        # 155 intake tests (graph, nodes, CLI, Anthropic, Bedrock, OpenCode)
  agents/website/                       # 199 website agent tests (templates, fake client, nodes, agent, CLI, governance, retry, gitlab + github adapters)
  orchestrator/                         # 250 orchestrator tests (pipeline halt paths, adapters, checkpoints, config, logging, metrics)
  ui/intake/                            # 32 web UI tests (FastAPI, runner, SQLite resume, SSE)
  data_agent_package/                   # 445 CLI + Anthropic/Bedrock/OpenCode client tests
  eval/                                 # 157 eval/parity harness tests (corpus, scoring, cutover gate, interview sweep, stakeholder sim, live)
  scripts/                              # 109 run_pipeline.py adapter/resume, site-asset + published-site guards, wiki publisher + hook
  fixtures/sample_request.json          # canonical DataRequest fixture
  fixtures/subrogation.yaml             # canonical intake fixture (§4.1 worked example)
  fixtures/pricing_optimization.yaml    # strategic/tier-2 governance scenario
  fixtures/fraud_triage.yaml            # continuous/tier-1 governance scenario
  fixtures/intake_question_cap.yaml     # MAX_QUESTIONS cap exhaustion scenario
  fixtures/intake_revision_cap.yaml     # 3-revision cap exhaustion scenario
  fixtures/subrogation_intake.json      # serialized IntakeReport (tier 3 moderate, affects_consumers)
  fixtures/tier1_intake.json            # tier 1 critical + protected attrs + EU AI Act (Phase 4B)
  fixtures/tier2_intake.json            # tier 2 high + strategic cycle (Phase 4B)
  fixtures/sample_datareport.json       # serialized DataReport for website agent input
  test_data_agent_decoupling.py         # structural decoupling guarantee (2 tests)
  test_llm_json_parity.py               # intake/data-agent JSON-parser behavioral parity (34 tests)
  test_vocab_guard.py                   # Literal-derived vocabulary/enum guard (6 tests)
  test_wiki_no_line_citations.py        # wiki fragile-citation guard (3 tests)
  test_session_notes_census.py          # shard-census guard: the four prose files and the ledger's front matter vs the shards on disk (35 tests)
  test_read_budget.py                   # read-budget guard: what one default Read delivers of the two mandated-read files (44 tests)
docs/planning/                          # active (not-yet-archived) plans
docs/archive/                           # frozen HANDOFFS.md receipts, each file beside its own .verify.sh (grep them; do not Read them)
docs/architecture-history/              # archived plans (concept-era + delivered): architecture-plan.md + 19 others + initial_purpose.txt
  SESSION_NOTES-through-S216.md         # frozen SESSION_NOTES records, Sessions 216->1 (grep it; do not Read it)
  SESSION_NOTES-through-S216.md.verify.sh  # re-runnable proof that the first trim was byte-for-byte lossless
  SESSION_NOTES-S220-through-S217.md    # frozen SESSION_NOTES records, Sessions 220->217 (grep it; do not Read it)
  SESSION_NOTES-S220-through-S217.md.verify.sh  # same, for the second trim; adds an L4 pinning the cut point
  SESSION_NOTES-S224-through-S221.md    # frozen SESSION_NOTES records, Sessions 224->221 (grep it; do not Read it)
  SESSION_NOTES-S224-through-S221.md.verify.sh  # same, for the third trim; adds an L5 pinning the routing tables
  SESSION_NOTES-S227-through-S225.md    # frozen SESSION_NOTES records, Sessions 227->225 (grep it; do not Read it)
  SESSION_NOTES-S227-through-S225.md.verify.sh  # same, for the fourth trim; adds L8 (the copies outside every earlier proof) and L9 (write-once for all four shards)
  SESSION_NOTES-S231-through-S228.md    # frozen SESSION_NOTES records, Sessions 231->228 (grep it; do not Read it)
  SESSION_NOTES-S231-through-S228.md.verify.sh  # same, for the fifth trim; adds L10 (write-once for the ancestor PROOFS) and L11 (the retention rule itself)
  SESSION_NOTES-S235-through-S232.md    # frozen SESSION_NOTES records, Sessions 235->232 (grep it; do not Read it)
  SESSION_NOTES-S235-through-S232.md.verify.sh  # same, for the sixth trim; adds L12 (every size figure the trim states, held against a measurement)
  SESSION_NOTES-S238-through-S236.md    # frozen SESSION_NOTES records, Sessions 238->236 (grep it; do not Read it)
  SESSION_NOTES-S238-through-S236.md.verify.sh  # same, for the seventh trim; adds L13 (the shard's own filename and every declared span sentence, held against the record ids)
  SESSION_NOTES-S241-through-S239.md    # frozen SESSION_NOTES records, Sessions 241->239 (grep it; do not Read it)
  SESSION_NOTES-S241-through-S239.md.verify.sh  # same, for the eighth trim; adds L14 (every ANCESTOR shard's span and size figure, in the four files no earlier proof reached)
  SESSION_NOTES-S248-through-S242.md    # frozen SESSION_NOTES records, Sessions 248->242 (grep it; do not Read it)
  SESSION_NOTES-S248-through-S242.md.verify.sh  # same, for the ninth trim; adds no assertion (ruling F) -- L11 rewritten to the byte rule, and every operand that read the retired pointer block re-targeted
  SESSION_NOTES-S257-through-S249.md    # frozen SESSION_NOTES records, Sessions 257->249 (grep it; do not Read it)
  SESSION_NOTES-S257-through-S249.md.verify.sh  # same, for the tenth trim; adds no assertion (ruling F) -- L0-L14 carried forward from the ninth proof
  SESSION_NOTES-S269-through-S258.md    # frozen SESSION_NOTES records, Sessions 269->258 (grep it; do not Read it)
  SESSION_NOTES-S269-through-S258.md.verify.sh  # same, for the eleventh trim; adds no assertion (ruling F) -- L0-L14 carried forward from the tenth proof
  SESSION_NOTES-S279-through-S270.md    # frozen SESSION_NOTES records, Sessions 279->270 (grep it; do not Read it)
  SESSION_NOTES-S279-through-S270.md.verify.sh  # same, for the twelfth trim; adds no assertion (ruling F) -- L0-L14 carried forward from the eleventh proof
  SESSION_NOTES-S289-through-S280.md    # frozen SESSION_NOTES records, Sessions 289->280 (grep it; do not Read it)
  SESSION_NOTES-S289-through-S280.md.verify.sh  # same, for the thirteenth trim; adds no assertion (ruling F) -- L0-L14 carried forward from the twelfth proof
  SESSION_NOTES-S298-through-S290.md    # frozen SESSION_NOTES records, Sessions 298->290 (grep it; do not Read it)
  SESSION_NOTES-S298-through-S290.md.verify.sh  # same, for the fourteenth trim; adds no assertion (ruling F) -- L0-L14 carried forward from the thirteenth proof
  SESSION_NOTES-S306-through-S299.md    # frozen SESSION_NOTES records, Sessions 306->299 (grep it; do not Read it)
  SESSION_NOTES-S306-through-S299.md.verify.sh  # same, for the fifteenth trim; adds no assertion (ruling F) -- L0-L14 carried forward from the fourteenth proof
  SESSION_NOTES-S317-through-S307.md    # frozen SESSION_NOTES records, Sessions 317->307 (grep it; do not Read it)
  SESSION_NOTES-S317-through-S307.md.verify.sh  # same, for the sixteenth trim; adds no assertion (ruling F) -- L0-L14 carried forward from the fifteenth proof
  SESSION_NOTES-pointer-collapse.verify.sh  # NOT a shard proof: C0-C7 for Session 246's collapse of the five oldest pointer blocks into one table; C6 reads the WORKING TREE
  SESSION_NOTES-pointer-collapse-S254.verify.sh  # NOT a shard proof: R0-R8 for Session 254's RETROACTIVE collapse of the three blocks still standing, and for the collapse-on-write rule that replaces them; R6/R7/R8 read the WORKING TREE, and R8 goes red if a later trim writes a prose block instead of a table row
SESSION_RUNNER.md                       # per-session operating procedure
SAFEGUARDS.md                           # commit discipline and blast-radius rules
SESSION_NOTES.md                        # session-by-session continuity log (the records the last trim kept, plus every record since; older in the sixteen shards above)
```

## Getting started

Prerequisites: `uv` and Python ≥ 3.11.

```bash
uv sync --extra agents --extra ui --extra dev
uv run pytest
```

All 1587 tests should pass (9 more skip without live LLM credentials) with coverage above 95% (currently ≈98.07%). `uv sync` uses a workspace to build and install both `model-project-constructor` and `model-project-constructor-data-agent` editable in one step.

Production deployments read every secret and every deployment-variable parameter from the environment (or from a `.env` file loaded by the caller). See `.env.example` for the full matrix and `OPERATIONS.md` for the runbook. Common failure modes live in `TROUBLESHOOTING.md`; resume a halted run with `scripts/run_pipeline.py --resume <run_id>` (see `OPERATIONS.md` §5).

To skip the web UI extra (and its 32 tests), sync without `ui` and ignore that test directory — the coverage gate needs the full sync, so also drop coverage enforcement:

```bash
uv sync --extra agents --extra dev
uv run pytest --ignore=tests/ui --no-cov
```

To use the standalone Data Agent CLI (requires `ANTHROPIC_API_KEY` in the environment):

```bash
uv run model-data-agent run --request request.json --output report.json \
    --db-url "sqlite:///claims.db"
```

Add `--fake-llm` for smoke tests that don't hit the real API. Full usage is in `packages/data-agent/USAGE.md`.

To run the Intake Agent against a fixture (headless / CLI mode):

```bash
uv run python -m model_project_constructor.agents.intake \
    --fixture tests/fixtures/subrogation.yaml --output intake.json
```

This drives a synthetic interview via the real LangGraph interrupt/resume loop and writes a validated `IntakeReport` JSON document.

To start the Intake Agent **web UI** (Phase 3B, requires credentials for the selected LLM provider to drive a real interview — `ANTHROPIC_API_KEY` for the default `anthropic`, AWS credentials for `bedrock`, or the `opencode` binary plus its own configuration for `opencode`):

```bash
uv sync --extra agents --extra ui --extra dev
uv run uvicorn model_project_constructor.ui.intake:app --reload
```

Then open `http://localhost:8000/`. The UI is a minimal HTMX frontend over the same LangGraph flow used by the CLI; session state is checkpointed to a SQLite file (`intake_sessions.db` by default, override via `INTAKE_DB_PATH`) so interviews survive server restart. The LLM provider/model default to `anthropic` and the provider's own default model; select another backend (any factory provider, e.g. AWS Bedrock-hosted Claude) by exporting `INTAKE_LLM_PROVIDER=bedrock` (and optionally `INTAKE_LLM_MODEL=anthropic.claude-…`) before launch — an unknown provider is rejected at startup. Resume via `GET /sessions/{session_id}`. A server-sent-events endpoint at `/sessions/{session_id}/events` emits the current phase snapshot for scripting/monitoring.

To run the Website Agent against seeded intake + data reports:

```bash
# Fake repo host — no credentials required, writes nothing external.
# Default --host gitlab; emits .gitlab-ci.yml.
uv run python -m model_project_constructor.agents.website \
    --intake tests/fixtures/subrogation_intake.json \
    --data tests/fixtures/sample_datareport.json \
    --fake

# Same fake path, but emit a GitHub Actions CI file instead.
uv run python -m model_project_constructor.agents.website \
    --intake tests/fixtures/subrogation_intake.json \
    --data tests/fixtures/sample_datareport.json \
    --host github \
    --fake

# Real GitLab — creates an actual project via direct httpx calls.
uv run python -m model_project_constructor.agents.website \
    --intake tests/fixtures/subrogation_intake.json \
    --data tests/fixtures/sample_datareport.json \
    --host gitlab \
    --host-url https://gitlab.example.com \
    --namespace data-science/model-drafts \
    --private-token "$GITLAB_TOKEN"

# Real GitHub — creates an actual repo via direct httpx calls. --host-url
# defaults to https://api.github.com; pass an enterprise API URL for GHE.
# Note that GitHub does not support nested namespaces — pass a single
# owner/org.
uv run python -m model_project_constructor.agents.website \
    --intake tests/fixtures/subrogation_intake.json \
    --data tests/fixtures/sample_datareport.json \
    --host github \
    --namespace acme \
    --private-token "$GITHUB_TOKEN"
```

The `--fake` mode prints the full file tree that would be committed and dumps a `RepoProjectResult` JSON payload. `--host` selects the repo-host adapter (`gitlab` or `github`); the chosen host also drives the emitted CI manifest (`.gitlab-ci.yml` for `--host gitlab`, `.github/workflows/ci.yml` for `--host github`). Pass `--ci-platform {gitlab,github}` to override the CI manifest independently of the repo host (useful for fake-path testing). Phase 4B scaffolds everything in §11 of `docs/architecture-history/architecture-plan.md`, including governance artifacts proportional to `risk_tier` / `cycle_time` per §8.2. Try the tier-1 fixture (`tests/fixtures/tier1_intake.json`) to see the full fan-out including `governance/audit_log/`, `governance/eu_ai_act_compliance.md`, `governance/lcp_integration.md`, and the fairness-audit scaffolds.

## Documents worth reading

- `docs/architecture-history/architecture-plan.md` — the authoritative design document (archived). Sections §4 (agent boundaries), §7 (Data Agent decoupling), §10 (per-agent LangGraph flows), and §14 (implementation phases) are load-bearing.
- `docs/architecture-history/architecture-approaches.md` — alternatives considered for each architectural decision, with pros/cons.
- `OPERATIONS.md` — the production runbook: env-var matrix, checkpoint layout, resume procedure, observability integration points.
- `TROUBLESHOOTING.md` — diagnostic walkthroughs for each `FAILED_AT_*` halt path, keyed to the checkpoint files an operator should inspect.
- `SESSION_RUNNER.md` — the session protocol. Read before starting any session.
- `SAFEGUARDS.md` — commit discipline and the two-mode engineer/architect rules.

## License

MIT License. See [LICENSE](LICENSE).
