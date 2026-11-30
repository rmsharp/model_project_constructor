# model-project-constructor-data-agent

A standalone Data Agent that turns a structured data request into executed SQL
queries, quality-check results, and a narrative `DataReport`. Distributed as a
separate Python package so analyst teams can use it outside the full
`model-project-constructor` pipeline.

The Data Agent has exactly one public entry point:

```python
DataAgent(llm, db).run(request) -> DataReport
```

It has three supported usage modes: the `model-data-agent` CLI, Python in a
script, and Python in a notebook. All three construct a `DataRequest`, hand
it to `DataAgent.run`, and receive a `DataReport`. See architecture-plan.md §7
for the design rationale.

## Installation

```bash
# From the monorepo checkout:
uv pip install -e packages/data-agent

# As a standalone distribution (once published):
pip install model-project-constructor-data-agent
```

Set `ANTHROPIC_API_KEY` in your environment before using the default
`AnthropicLLMClient`:

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
```

## Example 1 — CLI

Write a `request.json` matching the `DataRequest` schema:

```json
{
  "schema_version": "1.0.0",
  "target_description": "subrogation recovery amount on TX auto claims",
  "target_granularity": {"unit": "claim", "time_grain": "event"},
  "required_features": ["paid_amount", "state", "loss_date"],
  "population_filter": "TX auto claims with loss in 2024",
  "time_range": "2024-01-01 to 2024-12-31",
  "database_hint": "claims",
  "source": "standalone",
  "source_ref": "analyst-request-2026-04-14"
}
```

Then run:

```bash
model-data-agent run \
    --request request.json \
    --output report.json \
    --db-url "postgresql+psycopg://readonly_user@db.internal/claims"
```

Options:
- `--db-url` is optional; if omitted, quality checks are generated but not
  executed, and each is marked `NOT_EXECUTED` in the report. When given, the
  database is read through `ReadOnlyDB` (see *Read-only access* below); use an
  account that cannot write.
- `--model` overrides the default Claude model (default is a fast/economical
  Sonnet build).
- `--fake-llm` substitutes a deterministic stub and is intended for smoke
  tests only — it does not produce real analysis.

The CLI exits 0 on success and writes the `DataReport` as indented JSON to the
path given by `--output`. The terminal prints a single confirmation line with
the report's `status`. **It exits 0 whatever that status is**, `EXECUTION_FAILED`
included (a crash of the graph and, since Session 280, a failure to build the
report both write a report and exit 0; the second used to end in a traceback and
exit 1), so a script that chains on the CLI's exit code must read `status` from the
file. Whether `run` should exit non-zero for a failed report is the open question in
`BACKLOG.md`'s item on a bad `--db-url`.

### Writing a password in the address

`--db-url` is a URL, so a password with a special character must be
percent-encoded: `@` is `%40`, `:` is `%3A`, `/` is `%2F`, `?` is `%3F`, `#` is
`%23`, `%` is `%25` and a space is `%20`. Python does it for you:
`urllib.parse.quote(password, safe="")`. Pass the address with the flag name:
an address typed without `--db-url` is not recognised as one and the argument
parser prints it back.

Left unencoded, an `@` ends the password early: SQLAlchemy reads what follows it as
the host, so the connection fails on a host that does not exist. The tool does not
print the password to tell you so. It masks everything from the user's colon to
the last `@` (`postgresql://bob:***@db.internal/claims`) and removes the password's
pieces from the driver's own message, which is why a driver's *failed to resolve
host* can read `'***@db.internal'`: a host never holds an `@`, so that is the
sign. This is best-effort, and the limits are in the docstrings of `db.py`
(a password under four alphanumeric characters is not covered, and a password made
of ordinary words, such as `Server@123`, removes those words from the message).

**Reports from earlier versions.** Before Session 271 an address with an unencoded
`@`, or a mistyped `://`, could put the password, or most of it, in the error
line, in the report's `data_quality_concerns`, in the `--checkpoint-dir` envelope
and in a generated project's `reports/data_report.json` and `.md`. Treat any
such file as exposing it, and rotate the password.

### Read-only access

`ReadOnlyDB` runs SQL a language model wrote, so it is read-only in two layers.

- **The statement gate.** `execute` accepts exactly one `SELECT`, `WITH` or `VALUES`
  statement (one trailing `;` is fine) and refuses anything else, and any write
  keyword, `INTO`, row lock, assignment or function on a short side-effect list, before
  the database is touched. A refused quality check is reported as `ERROR` and a refused
  baseline as `FAILED`; the run goes on. The gate over-refuses on purpose: `EXPLAIN`,
  `SHOW`, `TABLE t`, a `--` comment with no space after it, and a column, table or alias
  spelled like a write keyword (`set`, `do`, `use`, `load`, `call`, `refresh`, `copy` and
  about forty more) are refused unless quoted. `read_only_gate.py`'s docstring lists
  what and why.
- **The connection.** `connect` opens it read-only on SQLite (`PRAGMA query_only`),
  PostgreSQL (read-only transactions and a read-only session default) and MySQL and
  MariaDB (`SET SESSION TRANSACTION READ ONLY`). If the database refuses or ignores
  that, `connect` fails with `DBConnectionError` rather than carry on writable. On any
  other dialect it logs a WARNING that names the dialect, and only the gate applies.

**Neither replaces an account that cannot write, and you should still use one.** The
gate cannot stop an expensive `SELECT` (no row cap, no timeout) or a function with a
side effect that is not on its list. The connection-level behaviour was measured on
throwaway PostgreSQL 17 and MySQL 8.4 servers in Session 288; MariaDB was never run (it
is sent the MySQL statement, which its documentation accepts), and this repository's tests
exercise none of the three against a real server, only against a stand-in driver.

## Example 2 — Python in a script

```python
from model_project_constructor_data_agent import (
    DataAgent,
    DataGranularity,
    DataRequest,
    ReadOnlyDB,
)
from model_project_constructor_data_agent.anthropic_client import AnthropicLLMClient

request = DataRequest(
    target_description="subrogation recovery amount on TX auto claims",
    target_granularity=DataGranularity(unit="claim", time_grain="event"),
    required_features=["paid_amount", "state", "loss_date"],
    population_filter="TX auto claims with loss in 2024",
    time_range="2024-01-01 to 2024-12-31",
    database_hint="claims",
    source="standalone",
    source_ref="analyst-script-2026-04-14",
)

llm = AnthropicLLMClient()  # reads ANTHROPIC_API_KEY
db = ReadOnlyDB("postgresql+psycopg://readonly_user@db.internal/claims")

agent = DataAgent(llm=llm, db=db)
report = agent.run(request)

print(report.status)
print(report.summary)
for pq in report.primary_queries:
    print(f"  {pq.name}: {pq.expected_row_count_order} rows expected")
    for qc in pq.quality_checks:
        print(f"    [{qc.execution_status}] {qc.check_name}")
```

Handle the three possible statuses explicitly:

```python
if report.status == "COMPLETE":
    save_to_results_table(report)
elif report.status == "INCOMPLETE_REQUEST":
    raise ValueError(f"request was vacuous: {report.data_quality_concerns}")
elif report.status == "EXECUTION_FAILED":
    log.error(f"data agent failed: {report.summary}")
```

The agent **never raises** for expected failure modes — every failure is
returned as a valid `DataReport` with `status` ∈
{`COMPLETE`, `INCOMPLETE_REQUEST`, `EXECUTION_FAILED`}. Callers can treat
`run()` as total for these three outcomes.

## Example 3 — Python in a notebook

Same API, with the typical notebook ergonomics. Persist the report to disk so
you can reload it without re-running the LLM.

```python
from pathlib import Path
import json

from model_project_constructor_data_agent import (
    DataAgent,
    DataGranularity,
    DataReport,
    DataRequest,
    ReadOnlyDB,
)
from model_project_constructor_data_agent.anthropic_client import AnthropicLLMClient

# Cell 1 — build and run
request = DataRequest(
    target_description="subrogation recovery amount on TX auto claims",
    target_granularity=DataGranularity(unit="claim", time_grain="event"),
    required_features=["paid_amount", "state", "loss_date"],
    population_filter="TX auto claims with loss in 2024",
    time_range="2024-01-01 to 2024-12-31",
    database_hint="claims",
    source="standalone",
    source_ref="analyst-notebook-2026-04-14",
)

agent = DataAgent(
    llm=AnthropicLLMClient(),
    db=ReadOnlyDB("sqlite:///claims.db"),
)
report = agent.run(request)

# Cell 2 — persist so you can reload without paying LLM tokens again
Path("report.json").write_text(json.dumps(report.model_dump(mode="json"), indent=2))

# Cell 3 — reload on a subsequent run of the notebook
report = DataReport.model_validate(json.loads(Path("report.json").read_text()))

# Cell 4 — explore
import pandas as pd
rows = [
    {
        "query": pq.name,
        "check": qc.check_name,
        "status": qc.execution_status,
        "summary": qc.result_summary,
    }
    for pq in report.primary_queries
    for qc in pq.quality_checks
]
pd.DataFrame(rows)
```

## Example 4 — Data-source discovery (`discover` CLI)

The package ships a reference producer for the data-source-inventory contract
that probes a live database's `information_schema` and emits a valid
`DataSourceInventory` JSON file. Useful as a standalone analyst tool (Phase 2
of the inventory plan) and as a building block for automated pipeline flows.

```bash
# Discover every accessible schema except information_schema / pg_catalog:
model-data-agent discover \
    --db-url "postgresql+psycopg://readonly_user@db.internal/claims" \
    --output inventory.json

# Limit to specific schemas (repeatable flag):
model-data-agent discover \
    --db-url "postgresql+psycopg://readonly_user@db.internal/claims" \
    --output inventory.json \
    --include-schemas public \
    --include-schemas claims_domain

# Ask the LLM to rank each discovered table's relevance to a request context:
model-data-agent discover \
    --db-url "postgresql+psycopg://readonly_user@db.internal/claims" \
    --output inventory.json \
    --rank-with-llm \
    --request-context "subrogation recovery classifier"
```

The command writes a JSON file conforming to `DataSourceInventory` and
exits 0 with a one-line confirmation (`wrote inventory.json (N entries)`).
(When the database cannot be connected to it prints one line on stderr,
`error: cannot connect to '<url, password masked>': <cause>`, with no traceback,
exits 1 and writes nothing; the cause is on one line, with any secret in it masked
(best-effort), a password SQLAlchemy read wrongly removed by value (see *Writing a
password in the address*) and every control character replaced by a space. It exits non-zero
and writes nothing when the LLM client cannot be constructed. It exits 2 and writes
nothing, without
connecting, when `--request-context` cannot be written as UTF-8 — on POSIX that is
a stray byte that is not valid UTF-8 in the shell, which arrives as a surrogate
code point; rejected, never scrubbed.)

Three outcomes are **degraded**: the file is still written — it conforms to the
contract and keeps whatever was reflected — and the command **exits 1**, with
one `error:` line on stderr, so `discover ... && next-step` can tell a degraded
inventory from a good one. The one exception is `--allow-skipped`, described
below. The single `ProducerMetadata.notes` field says which;
it is `null` on a healthy run.

- **Some tables or views cannot be reflected** — typically a view whose base
  table was dropped, which SQLite and MySQL allow and PostgreSQL refuses, or a
  table dropped while the command ran. Each one is **skipped** and the rest are
  kept. `notes` begins `information_schema probe skipped N of M tables and
  views, which could not be reflected:` and names up to ten of them with each
  one's error type, for example `view 'main.v_stale' (OperationalError)`. It
  counts the rest. Each cause is logged on stderr and never written to the
  file. If nothing at all could be reflected, `entries` is empty. A lost
  connection is **not** a skip: a dropped connection is retried once, and a
  database that stops answering fails the whole probe (next bullet), so an
  outage can never pass for a warehouse full of broken views.
- **Reflection fails in any other way** (permission denied listing the tables,
  the connection lost during the walk, unsupported dialect, an error that is
  not the database's while reflecting,
  or reflected text — a name, a column type — that cannot be written as
  UTF-8): `entries` is empty and `notes` begins
  `information_schema probe failed:` followed by the error's type and message,
  on one line, with any URL password masked (best-effort) and every control
  character (ESC, BEL, NUL, DEL and the C1 controls) replaced by a space, so the
  message cannot carry a terminal control code to whatever prints the note.
- **`--rank-with-llm` was requested and ranking fails** (no credentials, a
  malformed or truncated reply, a reply that names none of the discovered
  tables exactly, a score that is not a finite number from 0.0 to 1.0 on a
  table it names, or a reason that cannot be written as UTF-8): the reflected
  tables are **kept, all unranked**, and the note's ranking part begins `LLM relevance ranking
  failed` and names the error's **type only** — the message is never written
  to the file, which travels downstream. The type says which: for the three
  replies above it is `RankingMatchedNoEntryError`,
  `InvalidRelevanceScoreError` or `UnwritableEntryError`. A score is rejected,
  never clamped — a reply on a 0–10 scale would clamp to all 1.0 and lose its
  order. A reply that ranks only some of the tables is **not** a failure: the
  rest stay unranked.

Ranking runs on whatever was reflected, so a skip and a ranking failure can
both happen. `notes` then holds both, the skip part first.

A read-only role can neither repair nor drop a stale view, and
`--include-schemas` cannot leave out one view, so a warehouse with one would
exit 1 on every run. **`--allow-skipped`** accepts that case: when skipped
tables or views are the **only** fault, the command exits 0 and the `error:`
line becomes a `warning:` line. The file and the note are the same either way.
It does not excuse an inventory with nothing reflected, a failed ranking or a
failed probe; those still exit 1.

```bash
model-data-agent discover \
    --db-url "mysql+pymysql://readonly_user@db.internal/claims" \
    --output inventory.json \
    --allow-skipped
```

Each failed stage logs one WARNING carrying the cause, and each skipped table
or view logs one of its own, on the
`model_project_constructor_data_agent.discovery` logger. With no logging
configured, that is a line on stderr.

Exit 1 for a degraded inventory is an operator ruling of Session 261. Before it,
a reflection error of a type the probe anticipated exited **0** with the empty
inventory; any other reflection error, and every ranking failure, was a
traceback and **no file**. Skipping, and `--allow-skipped`, are operator rulings
of Session 265. Before them, one table or view that could not be reflected
emptied the whole inventory, and only the first such one was named.

The same behavior is available in Python via `probe_information_schema`:

```python
from model_project_constructor_data_agent import (
    ReadOnlyDB,
    probe_information_schema,
)

db = ReadOnlyDB("postgresql+psycopg://readonly_user@db.internal/claims")
db.connect()
try:
    inventory = probe_information_schema(
        db,
        include_schemas=["public"],
        request_context="subrogation recovery model",
    )
finally:
    db.close()

print(f"{len(inventory.entries)} tables/views discovered")
```

## Example 5 — Inventory-aware run (consumer integration)

A `DataRequest` accepts an optional `data_source_inventory: DataSourceInventory`
field. When set, the agent renders a summarized inventory block into the
query-generation prompt so the LLM prefers inventory-named tables over
inventing ones, and records which entries were referenced per query under
`PrimaryQuery.inventory_entries_used`.

```python
import json
from pathlib import Path

from model_project_constructor_data_agent import (
    DataAgent,
    DataGranularity,
    DataRequest,
    DataSourceInventory,
    ReadOnlyDB,
)
from model_project_constructor_data_agent.anthropic_client import AnthropicLLMClient

inventory = DataSourceInventory.model_validate(
    json.loads(Path("curated_inventory.json").read_text())
)

request = DataRequest(
    target_description="subrogation recovery amount on TX auto claims",
    target_granularity=DataGranularity(unit="claim", time_grain="event"),
    required_features=["paid_amount", "state", "loss_date"],
    population_filter="TX auto claims with loss in 2024",
    time_range="2024-01-01 to 2024-12-31",
    source="standalone",
    source_ref="analyst-2026-04-19",
    data_source_inventory=inventory,
)

db = ReadOnlyDB("postgresql+psycopg://readonly_user@db.internal/claims")

report = DataAgent(
    # Tell the model which dialect it is writing for — see "SQL dialect" below.
    llm=AnthropicLLMClient(sql_dialect=db.dialect),
    db=db,
).run(request)

for pq in report.primary_queries:
    print(f"{pq.name} referenced: {pq.inventory_entries_used}")
```

### SQL dialect

`AnthropicLLMClient(sql_dialect=...)` (and `make_llm_client(..., sql_dialect=...)`)
names the dialect the generated SQL must execute on. **Pass it whenever you pass
a `db`.** Without it the model is left to infer the dialect and infers a
*warehouse*: a live A/B on the eval corpus (Session 217, one model, one session)
had the dialect-blind prompt produce 2 of 5 executable queries against SQLite —
the failures being `DATEDIFF`, `PERCENTILE_CONT … WITHIN GROUP` and `ILIKE` —
against 4 of 4 with the dialect named. The SQL still *parses* either way, so an
unstated dialect fails late, at execution.

Derive it rather than hardcoding it:

```python
from model_project_constructor_data_agent.db import ReadOnlyDB, sql_dialect_from_url

db = ReadOnlyDB(url)
client = AnthropicLLMClient(sql_dialect=db.dialect)      # from the DB object
client = AnthropicLLMClient(sql_dialect=sql_dialect_from_url(url))  # or the URL
```

Both parse the URL string only — no connection and no installed driver is
required, so the dialect is available before the first query is generated (the
DB is not connected until the QC-execution stage). An unparseable URL yields
`None`, and `None` reproduces the dialect-silent prompt exactly. It also logs a
WARNING on the `model_project_constructor_data_agent.db` logger naming the parse
failure, so a URL that does not PARSE is distinguishable from one that parses
and cannot be connected to — the second is reported in the `DataReport` instead. The `model-data-agent`
CLI and `scripts/run_pipeline.py` derive it from `--db-url` automatically; only
direct library callers need to pass it themselves.

Precedence rules when both `database_hint` and `data_source_inventory` are
set: the inventory wins (richer signal subsumes the hint); the hint is still
passed as context. An inventory with `entries=[]` is treated identically to
`data_source_inventory=None`. See
`docs/architecture-history/data-source-inventory-contract-plan.md` §6.3 for the full
table.

Large inventories are truncated in the prompt: entries are sorted by
`relevance_score` (unset → 0.0) and the top 20 are emitted; a trailing
`... and M more sources truncated` note accounts for the remainder. Per-field
content (`description`, `relevance_reason`) has control characters stripped
and is bounded to 2000 characters.

## Public API

All names below are importable from the top-level package:

```python
from model_project_constructor_data_agent import (
    DataAgent,           # the agent class
    DataGranularity,     # schema: unit + time_grain
    DataReport,          # schema: complete output
    DataRequest,         # schema: input (optional data_source_inventory field)
    Datasheet,           # schema: Gebru 2021 datasheet
    PrimaryQuery,        # schema: generated SQL + QC + datasheet + inventory_entries_used
    QualityCheck,        # schema: single QC result
    # Data-source-inventory contract (see "Data source inventory" below)
    ColumnMetadata,      # schema: per-column metadata
    DataSourceEntry,     # schema: one table/view/dataset entry
    DataSourceInventory, # schema: collection of entries + producer metadata
    ProducerMetadata,    # schema: which tool produced which entries
    probe_information_schema,  # automated producer (information_schema probe)
    ReadOnlyDB,          # SQLAlchemy wrapper (.get_information_schema() for discovery)
    ReadOnlyViolation,   # ValueError raised by ReadOnlyDB.execute for SQL it refuses (.code)
    LLMClient,           # Protocol — implement this for alternate LLM vendors
    PrimaryQuerySpec,    # intermediate dataclass returned by LLMClient
    QualityCheckSpec,    # intermediate dataclass returned by LLMClient
    SummaryResult,       # intermediate dataclass returned by LLMClient
    TableRanking,        # intermediate dataclass for LLM-ranked discovery results
    DBConnectionError,   # exception
)
from model_project_constructor_data_agent.anthropic_client import (
    AnthropicLLMClient,
    LLMParseError,
)
```

## Data source inventory

The data agent accepts an optional `DataSourceInventory` describing which
tables / views / datasets are relevant to a `DataRequest`. The inventory is a
plug-in contract: discovery (identifying sources) is a separate activity,
and multiple producer classes populate the same consumer shape:

- **Curated** — hand-maintained JSON/YAML files from teams that already know
  their canonical tables and factors. No code required.
- **Automated** — probes like `information_schema` against a live DB
  (reference implementation shipped; see Example 4).
- **Interview** — converter from stakeholder-named systems captured by the
  intake agent (Guidewire, Duck Creek, etc.) into inventory entries with
  `producer_type="interview"`. Shipped Phase 4 as
  `intake_qa_pairs_to_inventory` in `orchestrator/adapters.py`; lives in the
  orchestrator package, not data-agent (see the Decoupling guarantee below) —
  the wiki Pipeline-Overview describes how the orchestrator wires it in.
- **External catalog** — DataHub, Amundsen, Collibra, and similar metadata
  catalogs (future).

Phase 1 shipped the schema. Phase 2 shipped the `information_schema` reference
producer (Example 4): `probe_information_schema` + `model-data-agent discover`
+ `ReadOnlyDB.get_information_schema`. Phase 3 (shipped) plumbs
`DataRequest.data_source_inventory` through to the query-generation prompt —
see Example 5. Phase 4 (shipped) wires the orchestrator's
`--inventory-from-intake` flag in `scripts/run_pipeline.py` to the
`intake_qa_pairs_to_inventory` converter, deriving an interview-producer
inventory from `IntakeReport.qa_pairs` (orchestrator-side; see the wiki
Pipeline-Overview for the pipeline-mode flow). Callers who do not set the
field continue to work unchanged. See
`docs/architecture-history/data-source-inventory-contract-plan.md` for the full plan
and `tests/fixtures/sample_curated_inventory.json` for a valid
curated-producer example.

## Error contract

- `DataAgent.run()` never raises for expected failure modes.
- Unexpected exceptions inside the graph, or while the report is built from the
  graph's result, are caught at the outer boundary and surfaced as
  `DataReport(status="EXECUTION_FAILED")`. (Before Session 280 only the graph was
  inside the handler, so a model reply the report could not be built from raised
  out of `run`.)
- `AnthropicLLMClient` raises `LLMParseError` on unparseable Claude output, and
  (since Session 321) on JSON of the wrong shape: a key left out, a null or a
  number where a list or a text belongs, an element that is not an object. The
  message names the part, the field and the type found, never the value. Since
  Session 325 it also raises it for a text no writer of the report can write: a
  lone surrogate (JSON can escape half an emoji, and `str()` keeps it), which used
  to end the run `COMPLETE` with a report that could not be saved. That message
  names the part, the field, the position and the code point, never the text.
  Only the five builders whose texts go into the report check it:
  `rank_candidate_tables` does not (`discover` decides for itself), and a custom
  `LLMClient` is not covered. This
  propagates through the outer boundary and becomes `EXECUTION_FAILED`. The
  Bedrock and OpenCode clients inherit it.
- **The report names such an exception's class and never what it said.**
  `summary` reads `Data Agent run failed: graph crashed: <ExceptionClass>` and
  that is the only `data_quality_concerns` entry; a reply the report could not be
  built from reads `Data Agent run failed: report assembly failed:
  <ExceptionClass>` the same way (with the shipped clients, `ValidationError` for an
  `expected_row_count_order` outside `tens`, `hundreds`, `thousands` and `millions`
  and `ValueError` for a number of quality-check groups different from the number of
  queries; a custom `LLMClient` can also give a `ValidationError` for a field of the
  wrong type, a `TypeError` or a `KeyError`). A pydantic message quotes the model's
  reply, which is why none is carried; a baseline query the LLM
  client fails to generate is the baseline's `caveats` entry
  `LLM baseline-query generation failed: <ExceptionClass>` (the report stays
  `COMPLETE`). An exception raised by the LLM client carries a gateway's reply or
  an upstream error event, and a gateway that quotes the request headers puts
  the API key in it; the report is saved and written into a committed project.
  `db.safe_class_name` is the rule: the class name, or `<unprintable>` when it is
  not a short ASCII identifier. The report and this package's code record the
  message nowhere (LangSmith tracing, if the environment turns it on, exports
  it to its own endpoint). A library caller who needs it, and the node that
  raised, runs `build_graph(llm, db).invoke({"request": request,
  "sql_retry_count": 0, "db_executed": False})` without `DataAgent.run`'s
  handler: the exception reaches them with its traceback. For a `report assembly
  failed:` the graph itself succeeds: call the private
  `agent._assemble_complete_report(request, final_state)` on its result, and the
  exception reaches them there (a `ValidationError` names the field; a `ValueError`
  names the `zip` that found the counts different). That invokes the graph again, so
  the model is called again and may answer differently, and a call that returns a
  report did not reproduce the failure; assign the result, because a bare call in a
  REPL echoes the state, which holds the model's reply.
- `ReadOnlyDB.execute()` raises `ReadOnlyViolation` (a `ValueError`; its `code` names
  the rule and its message never quotes the SQL) for SQL that is not one read-only
  query, before the database is touched, and the driver's own error for one the
  database rejects. `DataAgent` catches both for a quality check and the baseline
  query. A library caller who calls `execute` itself catches `ReadOnlyViolation`; it is
  exported from this package.
- `ReadOnlyDB.connect()` raises `DBConnectionError` on connect failure, and also when
  the database refuses or ignores the command that makes the connection read-only;
  `DataAgent` catches it, routes the QC stage to `NOT_EXECUTED`, and appends the
  error text — with any URL password masked (best-effort), on one line and with
  every control character replaced by a space — to
  `DataReport.data_quality_concerns`, so the operator can tell a malformed URL
  from a database that is down. The report status stays `COMPLETE`. The same
  treatment is applied to the driver error a quality check or the baseline query
  raises (`QualityCheck.result_summary`, `BaselineSnapshot.caveats`). A library
  caller who lets `DBConnectionError` escape still prints its chained `__cause__`,
  the raw driver exception, in a traceback.
- `probe_information_schema()` lets no `Exception` raised by the `db` or the
  `llm` escape: a table or view the database cannot reflect is skipped and the
  rest are returned, any other reflection failure returns an empty inventory, a
  ranking failure returns the reflected entries unranked, and `notes` labels
  each (Example 4). A bad `request_context` still raises instead: a `str` holding a
  surrogate code point raises `UnwritableRequestContextError` (a `ValueError`;
  `from model_project_constructor_data_agent.discovery import
  UnwritableRequestContextError`) before the database or the ranker is touched,
  and an `int`, or `bytes` that are not valid UTF-8, raise `ValidationError` after
  the probe has run (`bytes` that are valid UTF-8 are coerced to `str`). `notes` being `null`
  does not mean every entry is ranked — a ranker that simply returns no ranking
  for a table raises nothing — but when a ranker ran, it does mean at least one
  entry is ranked and every score applied is a finite number from 0.0 to 1.0.
  The library never exits; turning a degraded inventory into exit 1 is the
  `discover` command's job, and `--allow-skipped` is its one opt-out, for
  skipped tables and views only. Turning an unwritable `request_context` into
  exit 2 is the command's job too, and it uses the library's own
  `validate_request_context`, so the two cannot disagree.
- `ReadOnlyDB.get_information_schema()` raises on the first table or view it
  cannot reflect, as it always has. Pass `skipped=[]` to have each database
  error from reflecting one entity collected there as a `SkippedEntity` instead;
  any other error still raises.

## Decoupling guarantee

This package has zero runtime dependency on the main
`model_project_constructor` package. It cannot import `IntakeReport` or any
intake-side code. A CI test (`tests/test_data_agent_decoupling.py`) AST-walks
every module here and fails the build on any `import` that references the
intake schema. See architecture-plan.md §7 for details.
