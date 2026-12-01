"""Typer CLI for the standalone Data Agent.

Usage::

    model-data-agent run --request request.json --output report.json \\
        --db-url sqlite:///claims.db

``--db-url`` is optional; when omitted, quality checks are still generated
but execution is skipped and every check is marked ``NOT_EXECUTED``. The
resulting DataReport still has ``status="COMPLETE"`` with a data-quality
concern noting the unreachable database (matches the pipeline-mode behavior
described in architecture-plan.md §4.2).

``--model`` overrides the default Claude model
(:data:`anthropic_client.DEFAULT_MODEL`).

``--provider`` selects the LLM backend (default ``anthropic``); it routes
through :func:`factory.make_llm_client`. Only ``anthropic`` exists today, but
the seam means a new backend is one client module plus one factory branch.

``--fake-llm`` substitutes a deterministic fake client. It exists so CI can
exercise the CLI end-to-end without a real API key; analyst users should
leave it off and set ``ANTHROPIC_API_KEY`` in their environment.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import typer

from model_project_constructor_data_agent.agent import DataAgent
from model_project_constructor_data_agent.anthropic_client import DEFAULT_MODEL
from model_project_constructor_data_agent.db import DBConnectionError, ReadOnlyDB, safe_message
from model_project_constructor_data_agent.discovery import (
    RANKING_FAILED_NOTE_PREFIX,
    SKIPPED_NOTE_PREFIX,
    UnwritableRequestContextError,
    probe_information_schema,
    validate_request_context,
)
from model_project_constructor_data_agent.factory import (
    KNOWN_PROVIDERS,
    make_llm_client,
)
from model_project_constructor_data_agent.llm import (
    BaselineQuerySpec,
    LLMClient,
    PrimaryQuerySpec,
    QualityCheckSpec,
    SummaryResult,
    TableRanking,
)
from model_project_constructor_data_agent.schemas import (
    DataRequest,
    Datasheet,
    DataSourceEntry,
    DataSourceInventory,
    QualityCheck,
)

app = typer.Typer(
    name="model-data-agent",
    help="Standalone Data Agent — generate SQL, run QC, produce DataReport.",
    no_args_is_help=True,
    # Typer 0.16-0.22 default to a locals box in every traceback frame, which prints
    # ``db_url`` with its password; tests/test_typer_locals.py holds this.
    pretty_exceptions_show_locals=False,
)

# Single-sourced from the factory's LLMProvider Literal so --help cannot drift
# from the providers make_llm_client actually handles.
_PROVIDER_HELP = f"LLM provider. One of: {', '.join(KNOWN_PROVIDERS)}."


@app.callback()
def _main() -> None:
    """Standalone Data Agent CLI — see ``run --help`` for options."""


def _check_request_context(value: str | None) -> str | None:
    """``--request-context``'s callback: reject text that cannot be written as UTF-8.

    Operator ruling, Session 267: a usage error (exit 2), never a scrub. Click
    runs a callback while it parses the options, so the error lands before
    ``discover``'s body does anything — in particular before it connects. On POSIX
    a command-line byte that is not valid UTF-8 arrives as a lone surrogate; it
    validates as a ``str``, and the file written from it could not be loaded back
    (measured Session 264). The check itself is the library's
    :func:`validate_request_context`, so ``discover`` and
    :func:`probe_information_schema` cannot disagree about what is writable.
    """
    try:
        validate_request_context(value)
    except UnwritableRequestContextError as e:
        raise typer.BadParameter(str(e)) from e
    return value


@app.command()
def run(
    request: Path = typer.Option(
        ...,
        "--request",
        "-r",
        exists=True,
        dir_okay=False,
        readable=True,
        help="Path to a DataRequest JSON file.",
    ),
    output: Path = typer.Option(
        ...,
        "--output",
        "-o",
        dir_okay=False,
        writable=True,
        help="Path to write the DataReport JSON output.",
    ),
    db_url: str | None = typer.Option(
        None,
        "--db-url",
        help=(
            "SQLAlchemy URL for the database the quality checks run against. Use an "
            "account that cannot write; each check must also be one SELECT, WITH or "
            "VALUES statement, and the connection is opened read-only where the "
            "database supports it. If omitted, quality checks are generated but not "
            "executed."
        ),
    ),
    model: str = typer.Option(
        DEFAULT_MODEL,
        "--model",
        help="Claude model name for the Anthropic client.",
    ),
    provider: str = typer.Option(
        "anthropic",
        "--provider",
        help=_PROVIDER_HELP,
    ),
    fake_llm: bool = typer.Option(
        False,
        "--fake-llm",
        help="Use a deterministic fake LLM client (CI / smoke-test only).",
        hidden=False,
    ),
) -> None:
    """Run the Data Agent end-to-end on a request and write a DataReport."""
    request_obj = _load_request(request)
    db = ReadOnlyDB(db_url) if db_url else None
    # The SQL is executed verbatim against this database, so tell the model which
    # dialect to write for. Derived from the URL (no connection needed) rather
    # than configured separately, so prompt and target cannot drift apart. With
    # no --db-url there is no target to name and the dialect stays unstated.
    llm = _build_llm(
        fake_llm=fake_llm,
        provider=provider,
        model=model,
        sql_dialect=db.dialect if db is not None else None,
    )

    try:
        agent = DataAgent(llm=llm, db=db)
        report = agent.run(request_obj)
    finally:
        if db is not None:
            db.close()

    output.write_text(json.dumps(report.model_dump(mode="json"), indent=2), encoding="utf-8")
    typer.echo(f"wrote {output} ({report.status})")


@app.command()
def discover(
    db_url: str = typer.Option(
        ...,
        "--db-url",
        help=(
            "SQLAlchemy URL for the database to probe (read-only role recommended; the "
            "connection is also opened read-only where the database supports it)."
        ),
    ),
    output: Path = typer.Option(
        ...,
        "--output",
        "-o",
        dir_okay=False,
        writable=True,
        help="Path to write the DataSourceInventory JSON.",
    ),
    include_schemas: list[str] = typer.Option(
        [],
        "--include-schemas",
        help=(
            "Repeatable: limit discovery to these schemas. Default: every "
            "accessible schema except information_schema / pg_catalog."
        ),
    ),
    allow_skipped: bool = typer.Option(
        False,
        "--allow-skipped",
        help=(
            "Exit 0 when the only fault is tables or views the database could "
            "not reflect, which were skipped. They are still named in the "
            "file's notes and on stderr. An inventory with nothing reflected, or "
            "whose ranking failed, still exits 1."
        ),
    ),
    rank_with_llm: bool = typer.Option(
        False,
        "--rank-with-llm",
        help=(
            "Ask the LLM to rank each table's relevance to --request-context. "
            "If ranking fails the inventory is still written, unranked, and the "
            "command exits 1."
        ),
    ),
    request_context: str | None = typer.Option(
        None,
        "--request-context",
        callback=_check_request_context,
        help=(
            "Free-text description of the downstream request; fed to the "
            "LLM when --rank-with-llm is set. Stored in the file either way, "
            "so it must be valid UTF-8: anything else is a usage error (exit 2)."
        ),
    ),
    model: str = typer.Option(
        DEFAULT_MODEL,
        "--model",
        help="Claude model for --rank-with-llm.",
    ),
    provider: str = typer.Option(
        "anthropic",
        "--provider",
        help=_PROVIDER_HELP,
    ),
    fake_llm: bool = typer.Option(
        False,
        "--fake-llm",
        help="Use a deterministic fake LLM client (CI / smoke-test only).",
    ),
) -> None:
    """Probe a database's information_schema and write a DataSourceInventory JSON file."""
    db = ReadOnlyDB(db_url)
    try:
        db.connect()
    except DBConnectionError as e:
        # One line, not the traceback Typer prints for an exception that escapes: that
        # prints the chained driver exception as well, which the message had cleaned
        # and redacted and the chain had not (Session 270, measured: 6 ESC and a
        # secret on stderr). ``redact=False``: ``ReadOnlyDB.connect`` redacted this
        # text where it built it, and running the masker over the composed message
        # again eats the ``':`` after a URL that ends in ``password=***`` and the
        # exception type after a path that ends in a key word. What is left to do here
        # is what the terminal needs, and ``DBConnectionError`` is a public type that
        # anything may raise with text of its own: replace the control characters.
        typer.echo(f"error: {safe_message(e, redact=False)}", err=True)
        raise typer.Exit(code=1) from None
    try:
        llm = (
            _build_llm(fake_llm=fake_llm, provider=provider, model=model)
            if rank_with_llm
            else None
        )
        inventory = probe_information_schema(
            db,
            include_schemas=list(include_schemas) if include_schemas else None,
            llm=llm,
            request_context=request_context,
        )
    finally:
        db.close()

    output.write_text(json.dumps(inventory.model_dump(mode="json"), indent=2), encoding="utf-8")
    typer.echo(f"wrote {output} ({len(inventory.entries)} entries)")

    # Operator rulings, Session 261: a DEGRADED inventory is still written —
    # whatever was reflected is kept — and the command exits 1, for a failed
    # ranking and a failed reflection alike. ``probe_information_schema`` no
    # longer raises for either, so without this a missing API key would turn
    # from exit 1 into exit 0, and ``discover ... && next-step`` could not tell
    # an empty or unranked inventory from a good one. The probe sets ``notes``
    # only when it degraded. The note is safe to echo: echoing adds no
    # disclosure beyond the file, and its only free text is ``safe_message``'s
    # output (secrets masked best-effort, control characters replaced by a
    # space — Session 269) and ``repr``-quoted names, so it cannot put a
    # terminal control code on the screen.
    #
    # Session 265 added a PARTIAL inventory: tables or views the database could
    # not reflect were skipped. It also exits 1, unless ``--allow-skipped``
    # accepts it and nothing else went wrong (operator rulings). Its part starts
    # the note and a ranking part can follow it, so that one is found with
    # ``in``. Only when ranking ran, though: a skipped view NAMED with the
    # ranking prefix read as a ranking failure without ``--rank-with-llm``
    # (measured by Session 265's review). With it, the same name still does —
    # which errs to exit 1, never to exit 0.
    degraded = [p.notes for p in inventory.producers if p.notes]
    if degraded:
        note = degraded[0]
        skipped = note.startswith(SKIPPED_NOTE_PREFIX)
        unranked = rank_with_llm and (
            note.startswith(RANKING_FAILED_NOTE_PREFIX)
            or (skipped and RANKING_FAILED_NOTE_PREFIX in note)
        )
        what: list[str] = []
        if skipped:
            what.append(
                "some tables or views could not be reflected and were SKIPPED"
                + ("" if inventory.entries else ", so it is EMPTY")
            )
        elif not unranked:
            what.append("reflection failed, so it is EMPTY")
        if unranked:
            what.append("ranking failed, so its entries are UNRANKED")
        acceptable = skipped and not unranked and bool(inventory.entries)
        if acceptable and allow_skipped:
            typer.echo(
                f"warning: {output} is a partial inventory — {what[0]}, which "
                f"--allow-skipped accepts. {note}",
                err=True,
            )
            return
        hint = (
            " Pass --allow-skipped to accept an inventory whose only fault is "
            "skipped tables or views."
            if acceptable
            else ""
        )
        typer.echo(
            f"error: {output} is a degraded inventory — {' and '.join(what)}. "
            f"{note}{hint}",
            err=True,
        )
        raise typer.Exit(code=1)


def _load_request(path: Path) -> DataRequest:
    data = json.loads(path.read_text(encoding="utf-8"))
    return DataRequest.model_validate(data)


def _build_llm(
    *, fake_llm: bool, provider: str, model: str, sql_dialect: str | None = None
) -> LLMClient:
    if fake_llm:
        return _FakeCLIClient()
    return make_llm_client(provider, model=model, sql_dialect=sql_dialect)


class _FakeCLIClient:
    """Deterministic LLM stand-in for ``--fake-llm`` CLI smoke tests.

    Returns a single primary query with simple SQL against a ``claims``
    table plus two canned quality checks. Designed to work against the
    seeded SQLite fixture used in CI and to produce a structurally valid
    DataReport even when the database is unreachable.
    """

    def generate_primary_queries(
        self,
        request: DataRequest,
        previous_error: str | None = None,
        *,
        data_source_inventory: DataSourceInventory | None = None,
    ) -> list[PrimaryQuerySpec]:
        return [
            PrimaryQuerySpec(
                name="fake_primary",
                sql="SELECT 1 AS placeholder",
                purpose="Placeholder query emitted by --fake-llm mode.",
                expected_row_count_order="tens",
            )
        ]

    def generate_quality_checks(
        self, request: DataRequest, primary_queries: list[PrimaryQuerySpec]
    ) -> list[list[QualityCheckSpec]]:
        return [
            [
                QualityCheckSpec(
                    check_name="fake_nonempty",
                    check_sql="SELECT 1",
                    expectation="Placeholder: query returns at least one row.",
                ),
            ]
            for _ in primary_queries
        ]

    def summarize(
        self,
        request: DataRequest,
        primary_queries: list[PrimaryQuerySpec],
        quality_checks: list[list[QualityCheck]],
        db_executed: bool,
    ) -> SummaryResult:
        return SummaryResult(
            summary=(
                "Fake-LLM mode produced a deterministic placeholder report. "
                f"db_executed={db_executed}. No real analysis performed."
            ),
            confirmed_expectations=["fake placeholder satisfied"],
            unconfirmed_expectations=[],
            data_quality_concerns=[],
        )

    def generate_datasheet(
        self, request: DataRequest, primary_query: PrimaryQuerySpec
    ) -> Datasheet:
        return Datasheet(
            motivation="Smoke-test datasheet — not a real analysis.",
            composition="One placeholder row.",
            collection_process="Fake LLM client.",
            preprocessing="None.",
            uses="Smoke test only.",
            known_biases=["placeholder values are not representative"],
            maintenance="Not applicable.",
        )

    def generate_baseline_query(
        self,
        request: DataRequest,
        metric_name: str,
        metric_definition: str,
        measurement_window: str,
    ) -> BaselineQuerySpec:
        return BaselineQuerySpec(
            metric_name=metric_name,
            sql="SELECT 0.0 AS placeholder_baseline",
            measurement_unit="count",
        )

    def rank_candidate_tables(
        self,
        entries: list[DataSourceEntry],
        request_context: str | None,
    ) -> list[TableRanking]:
        """Deterministic fake ranking: first entry 0.9, each next 0.1 less (floor 0.0)."""
        rankings: list[TableRanking] = []
        for i, entry in enumerate(entries):
            score = max(0.0, 0.9 - 0.1 * i)
            rankings.append(
                TableRanking(
                    fully_qualified_name=entry.fully_qualified_name,
                    relevance_score=score,
                    relevance_reason=f"fake-llm deterministic rank #{i + 1}",
                )
            )
        return rankings


def main() -> Any:
    return app()


if __name__ == "__main__":
    main()
