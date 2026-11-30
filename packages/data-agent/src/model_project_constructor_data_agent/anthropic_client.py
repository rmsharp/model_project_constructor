"""Concrete :class:`LLMClient` backed by Anthropic's Claude API.

This is the production LLM integration for the Data Agent. Tests inject a
deterministic fake; real runs use this class.

Design notes:

- Each protocol method builds a prompt, calls Claude, parses JSON, and
  returns the typed intermediate dataclass or schema object. Prompts ask
  Claude to emit a strict JSON shape so downstream code can be schema-bound
  without fuzzy string parsing.

- The Anthropic client is injected via the ``client`` constructor argument
  so tests can pass a mock. Production code calls ``AnthropicLLMClient()``
  which constructs a real :class:`anthropic.Anthropic` using ``ANTHROPIC_API_KEY``.

- The default model is ``claude-sonnet-4-6`` (fast, cost-effective for SQL
  authoring). Callers can override via the ``model`` argument.

- The optional ``sql_dialect`` argument names the dialect the generated SQL
  must run on. It is injected into the system string of every SQL-emitting
  method by :func:`_dialect_note`. Without it the model is left to guess, and
  it guesses *warehouse* SQL — the Session 216 eval found every execution
  failure on every provider was an unsupported-function error (``DATEDIFF``,
  ``PERCENTILE_CONT … WITHIN GROUP``, ``MEDIAN``) against the SQLite target,
  not a modelling mistake. Callers derive it from their own database URL via
  :func:`model_project_constructor_data_agent.db.sql_dialect_from_url`;
  ``None`` (the default) reproduces the pre-dialect prompt byte for byte.

- Parsing is defensive: Claude sometimes wraps JSON in ``` ```json ... ``` ```
  code fences, sometimes with surrounding prose. :func:`_extract_json` tries
  a bare parse first (fast path for clean JSON) and falls back to a
  fence-search on failure, so prose before or after the fence does not break
  parsing. Unparseable responses raise :class:`LLMParseError` so the Data
  Agent's outer try/except surfaces them as ``status="EXECUTION_FAILED"``
  instead of crashing.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any, TypeVar, get_args

from anthropic.types import TextBlock

from model_project_constructor_data_agent.llm import (
    BaselineQuerySpec,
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
    RowCountOrder,
)

DEFAULT_MODEL = "claude-sonnet-4-6"
# Output-token cap for every Claude round-trip. Raised from 4096 to 16384 in
# Session 167 (gap #3): the quality-check arrays for large requests (and the
# intake agent's draft JSON) exceeded 4096, so the response stopped with
# ``stop_reason='max_tokens'`` mid-output → unparseable → ``LLMParseError``.
# 16384 sits just under the Anthropic SDK's non-streaming guard (it refuses a
# non-streaming ``messages.create`` it estimates will exceed ~10 minutes, the
# documented ~16K ceiling). ``claude-sonnet-4-6`` tops out at 64K output tokens,
# but reaching that requires streaming; if a future payload still truncates at
# 16384 the ``_call_claude`` guard raises an actionable error (it does not
# silently parse partial output). Override per-client via ``max_tokens=``.
DEFAULT_MAX_TOKENS = 16384

MAX_INVENTORY_ENTRIES_IN_PROMPT = 20
MAX_INVENTORY_FIELD_CHARS = 2000


def _dialect_note(dialect: str | None) -> str:
    """Render the target-SQL-dialect instruction, or ``""`` when unknown.

    Appended to the *system* string of every SQL-emitting method. Returning the
    empty string for ``None`` is load-bearing: a caller that never configured a
    database gets a prompt byte-identical to the pre-dialect one, so this is
    strictly additive (pinned by ``test_dialect_absent_leaves_prompt_unchanged``).
    """
    if not dialect:
        return ""
    return (
        f"\n\nTarget SQL dialect: {dialect}. The SQL you return is executed "
        f"verbatim against a {dialect} database, so use only functions, "
        f"operators and syntax that {dialect} supports. Do not use constructs "
        "borrowed from other dialects."
    )

# The expected_row_count_order enumeration offered in generate_primary_queries'
# prompt is single-sourced from its schema Literal (schemas.RowCountOrder), so the
# producer prose cannot drift from the validator. Derived in-wheel: the standalone
# package must NOT import the main package's join_members helper (decoupling
# boundary §1.4 — the decoupling test would not even catch such an import). The
# members are double-quoted to match the surrounding JSON-shape instructions
# byte-for-byte.
_ROW_COUNT_ORDER_CHOICES = '"' + '", "'.join(get_args(RowCountOrder)) + '"'

# Curated subset of docs/style/statistical_terms.md injected into the
# summarize() and generate_datasheet() system strings so prose-generating
# data-agent surfaces use precise statistical terminology natively instead
# of relying on review-time correction. NOT injected into
# generate_primary_queries(), generate_quality_checks(), or
# rank_candidate_tables() — those methods produce SQL or 0.0-1.0 relevance
# scores, where statistical-terminology conflations are rare.
_STATISTICAL_TERMS_NOTE = (
    "\n\n"
    "Use precise statistical terminology in prose. See "
    "`docs/style/statistical_terms.md` for the authoritative glossary. "
    "Distinctions relevant to data-agent reports:\n"
    "- class imbalance is a property of the data, not the model; it "
    "reshapes which metrics inform (prefer PR AUC + recall over "
    "accuracy on imbalanced classes).\n"
    "- data leakage = information from outside the training set "
    "influences the model (future features, target leakage, "
    "test-set statistics). Time-series and grouped data are "
    "especially prone; call it out when you see it in the query "
    "design.\n"
    "- calibration (predicted probabilities match observed "
    "frequencies) is distinct from discrimination (ability to rank "
    "positives above negatives). AUC measures discrimination, not "
    "calibration.\n"
    "- bias has two technical meanings: statistical (estimator "
    "error, E[θ̂] − θ) and algorithmic/fairness (disparity across "
    "protected groups). A datasheet 'known_biases' entry usually "
    "means the fairness sense — say so explicitly.\n"
    "- P&C accounting: frequency = claims per exposure-unit-period; "
    "severity = expected cost per claim; pure premium = frequency × "
    "severity."
)


class LLMParseError(ValueError):
    """Raised when Claude's response cannot be parsed into the expected shape."""


_T = TypeVar("_T")

#: What the coercion of one field of a reply raises for a shape it cannot take: ``float()`` and
#: iteration raise ``TypeError`` for a value of the wrong kind, and ``float()`` raises
#: ``ValueError`` for a text that is no number; ``str()`` of a JSON value raises nothing but
#: ``RecursionError``, for a value nested past what it can print (Python 3.14 and later, where
#: ``json.loads`` reads more levels than ``str()`` prints: 3.14.8 reads about 116,000 and prints
#: about 70,000); ``OverflowError`` is ``float()`` of an integer past the range of a float, which
#: JSON can write (``relevance_score`` as a 400-digit integer). The intake twin
#: (``agents/intake/protocol.py``, ``coerce_field``) translates the first three: none of its
#: coercions can overflow.
_COERCION_ERRORS = (TypeError, ValueError, RecursionError, OverflowError)

#: Text no writer of a report takes: a lone surrogate, any code point of U+D800 to U+DFFF. JSON can
#: say one with an escape of half a character, ``json.loads`` reads it, ``str()`` keeps it, and
#: then pydantic's JSON writer (so the orchestrator's ``CheckpointStore``) and LangGraph's msgpack
#: serializer refuse it, an older ``ormsgpack`` (1.9.1 to 1.11.0, measured at Session 325) drops it
#: without a word, and the CLI's ``json.dumps`` writes it as an escape that no reader loads. A scan
#: of the block and not ``str.encode``: ``encode`` raises an ``UnicodeEncodeError`` that holds the
#: whole text, and a ``str`` subclass can lie about its own ``encode``. It matches exactly what
#: ``encode`` refuses, for every code point
#: (``tests/data_agent_package/test_unwritable_text_replies.py`` holds both that and its agreement
#: with the two installed writers).
_LONE_SURROGATE = re.compile(r"[\ud800-\udfff]")


def _coerce_field(
    where: str,
    field_name: str,
    make: Callable[[Any], _T],
    value: Any,
    *,
    writable: bool = True,
) -> _T:
    """``make(value)``, the coercion of one field of a model's reply, or :class:`LLMParseError`.

    A reply is JSON a model wrote, so a field can have any shape: ``"known_biases": null``, a
    number where a list belongs, a list where a text belongs. The builders coerce each field to the
    type the report wants (``str(...)``, ``float(...)``, ``[str(x) for x in ...]``) and that raises
    for a shape it cannot take, and nothing in the graph catches it. A bare ``TypeError`` or
    ``KeyError`` ended the run as itself: ``DataAgent.run`` wrote ``graph crashed: KeyError`` and
    the SQL sweep, which scores :class:`LLMParseError` a miss after a retry, retries and then
    excludes transport errors and lets anything else abort the run (a run that may be hours in),
    did not take it for a bad reply (Session 321, from ``BACKLOG.md``; the intake agent's twin was
    closed by Session 320). What this changes is that class and nothing else.

    Only the four classes in ``_COERCION_ERRORS`` are translated, and only from this one call: a
    ``KeyError`` for a key the reply lacks is the builder's own (it reads the key before it calls
    this) and anything else is a defect that should surface. The coercion is whatever the caller
    passes, so a shape a builder accepted before is accepted now, as the same value. The message
    names the part of the reply (``where``), the field and the Python type of the value (``str``,
    ``int``, ``NoneType``) and the class the coercion raised, never the value or the exception's
    text, because a reply can quote a token. The exception is chained as ``__cause__``, and the
    cause's own text names a type, or says nothing about the value, for every coercion the
    builders pass (``_score`` exists because ``float()`` of a text is the one that quotes it). The
    message is the intake helper's, word for word
    (``tests/data_agent_package/test_wrong_shape_replies.py`` holds the two together).

    **Text that cannot be written (Session 325, ``BACKLOG.md``, Larkspur (vii)).** After the
    coercion, a text it produced (the ``str`` it returned, or each ``str`` entry of a list it
    returned) that holds a lone surrogate is refused too, naming the part, the field, the entry,
    the position and the code point, never the text. No writer of a report takes one (pydantic's
    JSON dump and the msgpack serializer refuse it, the CLI writes a file that will not reload),
    so a run that ended ``COMPLETE`` with one could not be saved. The operator's rulings on the
    sibling channels are "rejected, never clamped" (Session 264, a bad score in a ranking reply)
    and "reject, never scrub" (Session 267, ``--request-context``); applying them to this channel
    is by analogy, and no ruling for it is on record. The check is of what the coercion COPIES: a
    surrogate in a key of the reply's own objects, in an extra key, or in a value ``str()`` prints
    inside a list or an object (as an escape) is not refused, as it was not; the keys of an object
    given where a list belongs ARE copied (they become its entries) and so are checked. The
    refusal is per reply and comes before anything else the graph does with it: a first reply with
    invalid SQL and such a text fails the run, where the SQL check alone would have discarded it
    and asked again (a wrong shape in the same reply always did the same). It runs after the
    ``try``, so the refusal chains nothing (a chained ``UnicodeEncodeError`` would keep the whole
    text of the field). ``writable=False`` leaves a field alone whose consumer decides for itself
    (``rank_candidate_tables``, whose sink is ``discovery._ranked``) and a coercion whose result is
    not text (a group of checks).
    """
    try:
        result = make(value)
    except _COERCION_ERRORS as exc:
        raise LLMParseError(
            f"{where}: {field_name!r} has the wrong shape: got {type(value).__name__} "
            f"({type(exc).__name__})"
        ) from exc
    if writable:
        _require_writable(where, field_name, result)
    return result


def _require_writable(where: str, field_name: str, result: object) -> None:
    """:class:`LLMParseError` if ``result`` is a text, or a list holding one, that has a lone
    surrogate. Anything else (a number, a list of objects) is not text and is left alone."""
    if isinstance(result, str):
        found = _LONE_SURROGATE.search(result)
        if found is not None:
            raise _unwritable(where, repr(field_name), found)
    elif isinstance(result, list):
        for j, entry in enumerate(result):
            if isinstance(entry, str):
                found = _LONE_SURROGATE.search(entry)
                if found is not None:
                    raise _unwritable(where, f"{field_name!r} entry {j}", found)


def _unwritable(where: str, label: str, found: re.Match[str]) -> LLMParseError:
    """The refusal: where it is, never what it quotes (the position and the code point only)."""
    return LLMParseError(
        f"{where}: {label} cannot be written as UTF-8: the character at index "
        f"{found.start()} (U+{ord(found.group()):04X}) is a lone surrogate"
    )


def _score(value: Any) -> float:
    """``float(value)``, with one change: a text that is no number says so without quoting itself.
    ``float("abc")`` raises ``ValueError("could not convert string to float: 'abc'")``, which holds
    the reply's text, and that text would ride in the chained cause into any traceback or log that
    prints the chain (a reply can quote a token). The new error is raised after the ``except``
    block, not inside it, so it carries no ``__context__`` either: ``from None`` would hide the
    original from ``traceback`` and leave it reachable for a formatter that walks the chain
    itself. Every other coercion of a field here raises a message that names a type or says
    nothing about the value. What is accepted and what is refused is ``float()``'s."""
    try:
        return float(value)
    except ValueError:
        pass
    raise ValueError("not a number")


def _texts(value: Any) -> list[str]:
    """A list field as a list of text: each entry through ``str()``. ``None`` is not a list (it
    was not before: ``null`` for ``known_biases`` is a refusal), and a text or an object is
    iterated as it always was (the letters, the keys)."""
    return [str(x) for x in value]


def _object(where: str, value: Any) -> dict[str, Any]:
    """An element of a reply that must be a JSON object, or :class:`LLMParseError`. JSON has no
    other value that takes a text key, so nothing the builders accepted is refused."""
    if not isinstance(value, dict):
        raise LLMParseError(f"{where}: expected JSON object, got {type(value).__name__}")
    return value


def _primary_query(where: str, element: Any) -> PrimaryQuerySpec:
    """One element of ``generate_primary_queries``' reply. A key the element lacks is a
    :class:`LLMParseError` naming it; ``inventory_entries_used`` is the one key it may lack."""
    item = _object(where, element)
    try:
        return PrimaryQuerySpec(
            name=_coerce_field(where, "name", str, item["name"]),
            sql=_coerce_field(where, "sql", str, item["sql"]),
            purpose=_coerce_field(where, "purpose", str, item["purpose"]),
            expected_row_count_order=_coerce_field(
                where, "expected_row_count_order", str, item["expected_row_count_order"]
            ),
            inventory_entries_used=_coerce_field(
                where, "inventory_entries_used", _texts, item.get("inventory_entries_used", [])
            ),
        )
    except KeyError as exc:
        raise LLMParseError(f"{where}: missing key {exc}") from exc


def _quality_checks(where: str, group: Any) -> list[QualityCheckSpec]:
    """One inner array of ``generate_quality_checks``' reply: the checks of one primary query.
    The group is iterated as it always was (``list(...)``), so an empty object or text is an empty
    group. A non-empty object or text is refused here, as it was (its first entry was no object),
    with a message that says what the reply holds: a model that writes the check objects one level
    too shallow (a flat array) is the likeliest mistake of this builder, and iterating that object
    would name a position the reply does not have."""
    if isinstance(group, (dict, str)) and group:
        raise LLMParseError(f"{where}: expected JSON array, got {type(group).__name__}")
    entries = _coerce_field(where, "group", list, group, writable=False)
    return [_quality_check(f"{where}[{j}]", qc) for j, qc in enumerate(entries)]


def _quality_check(where: str, element: Any) -> QualityCheckSpec:
    """One check of a group: an object with the three keys, each coerced to text."""
    qc = _object(where, element)
    try:
        return QualityCheckSpec(
            check_name=_coerce_field(where, "check_name", str, qc["check_name"]),
            check_sql=_coerce_field(where, "check_sql", str, qc["check_sql"]),
            expectation=_coerce_field(where, "expectation", str, qc["expectation"]),
        )
    except KeyError as exc:
        raise LLMParseError(f"{where}: missing key {exc}") from exc


def _table_ranking(where: str, element: Any) -> TableRanking:
    """One element of ``rank_candidate_tables``' reply; the score goes through ``_score``."""
    item = _object(where, element)
    try:
        return TableRanking(
            fully_qualified_name=_coerce_field(
                where, "fully_qualified_name", str, item["fully_qualified_name"], writable=False
            ),
            relevance_score=_coerce_field(
                where, "relevance_score", _score, item["relevance_score"]
            ),
            relevance_reason=_coerce_field(
                where, "relevance_reason", str, item["relevance_reason"], writable=False
            ),
        )
    except KeyError as exc:
        raise LLMParseError(f"{where}: missing key {exc}") from exc


class AnthropicLLMClient:
    """Production LLM client for the Data Agent."""

    def __init__(
        self,
        client: Any | None = None,
        model: str = DEFAULT_MODEL,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        *,
        sql_dialect: str | None = None,
    ) -> None:
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self._client = client
        self._model = model
        self._max_tokens = max_tokens
        self._sql_dialect = sql_dialect

    def generate_primary_queries(
        self,
        request: DataRequest,
        previous_error: str | None = None,
        *,
        data_source_inventory: DataSourceInventory | None = None,
    ) -> list[PrimaryQuerySpec]:
        retry_hint = ""
        if previous_error:
            retry_hint = (
                f"\n\nYour previous response produced invalid SQL. Error: "
                f"{previous_error}\nReturn corrected SQL this time."
            )

        inventory_block = _build_inventory_block(data_source_inventory)
        inventory_hint = f"\n\n{inventory_block}" if inventory_block else ""

        system = (
            "You are a senior P&C insurance data analyst. Given a data "
            "collection request, return one or more primary SQL queries that "
            "extract the target population. Always return valid SELECT SQL."
            + _dialect_note(self._sql_dialect)
        )
        user = (
            f"DataRequest:\n{_dump_request(request)}{retry_hint}{inventory_hint}\n\n"
            'Return a JSON array. Each element is an object with keys: '
            '"name" (snake_case identifier), "sql" (a SELECT statement), '
            '"purpose" (one sentence on why), "expected_row_count_order" '
            f"(one of {_ROW_COUNT_ORDER_CHOICES}), and "
            '"inventory_entries_used" (list of fully_qualified_name strings '
            "from the Available data sources block that your SQL references; "
            "empty list if no inventory was provided or none were used). "
            "Return ONLY the JSON array, no prose."
        )
        raw = self._call_claude(system, user)
        parsed = _extract_json(raw)
        if not isinstance(parsed, list):
            raise LLMParseError(
                f"generate_primary_queries: expected JSON array, got {type(parsed).__name__}"
            )
        return [
            _primary_query(f"generate_primary_queries[{i}]", item)
            for i, item in enumerate(parsed)
        ]

    def generate_quality_checks(
        self, request: DataRequest, primary_queries: list[PrimaryQuerySpec]
    ) -> list[list[QualityCheckSpec]]:
        system = (
            "You are a senior P&C insurance data analyst. For each primary "
            "query, write quality-check SQL that verifies assumptions about "
            "row counts, non-null keys, and value ranges."
            + _dialect_note(self._sql_dialect)
        )
        queries_block = "\n".join(
            f"[{i}] name={q.name} purpose={q.purpose}\nSQL:\n{q.sql}"
            for i, q in enumerate(primary_queries)
        )
        user = (
            f"DataRequest:\n{_dump_request(request)}\n\n"
            f"Primary queries:\n{queries_block}\n\n"
            'Return a JSON array-of-arrays. The outer array has exactly '
            f"{len(primary_queries)} elements, one per primary query (in order). "
            'Each inner array contains objects with keys: "check_name", '
            '"check_sql", "expectation". Return ONLY the JSON, no prose.'
        )
        raw = self._call_claude(system, user)
        parsed = _extract_json(raw)
        if not isinstance(parsed, list):
            raise LLMParseError(
                f"generate_quality_checks: expected JSON array, got {type(parsed).__name__}"
            )
        return [
            _quality_checks(f"generate_quality_checks[{i}]", group)
            for i, group in enumerate(parsed)
        ]

    def summarize(
        self,
        request: DataRequest,
        primary_queries: list[PrimaryQuerySpec],
        quality_checks: list[list[QualityCheck]],
        db_executed: bool,
    ) -> SummaryResult:
        system = (
            "You are a senior P&C insurance data scientist writing a concise "
            "summary of a data collection run for the model team."
            + _STATISTICAL_TERMS_NOTE
        )
        qc_block = _dump_qc_status(quality_checks, db_executed)
        user = (
            f"DataRequest:\n{_dump_request(request)}\n\n"
            f"Quality check results:\n{qc_block}\n\n"
            'Return a JSON object with keys: "summary" (2-4 sentences), '
            '"confirmed_expectations" (list of strings), '
            '"unconfirmed_expectations" (list of strings), '
            '"data_quality_concerns" (list of strings). '
            "Return ONLY the JSON object, no prose."
        )
        raw = self._call_claude(system, user)
        parsed = _extract_json(raw)
        if not isinstance(parsed, dict):
            raise LLMParseError(
                f"summarize: expected JSON object, got {type(parsed).__name__}"
            )
        where = "summarize"
        try:
            return SummaryResult(
                summary=_coerce_field(where, "summary", str, parsed["summary"]),
                confirmed_expectations=_coerce_field(
                    where, "confirmed_expectations", _texts, parsed["confirmed_expectations"]
                ),
                unconfirmed_expectations=_coerce_field(
                    where, "unconfirmed_expectations", _texts, parsed["unconfirmed_expectations"]
                ),
                data_quality_concerns=_coerce_field(
                    where, "data_quality_concerns", _texts, parsed["data_quality_concerns"]
                ),
            )
        except KeyError as exc:
            raise LLMParseError(f"{where}: missing key {exc}") from exc

    def generate_datasheet(
        self, request: DataRequest, primary_query: PrimaryQuerySpec
    ) -> Datasheet:
        system = (
            "You are writing a datasheet per Gebru et al. 2021 ('Datasheets "
            "for Datasets') for an insurance claims extract."
            + _STATISTICAL_TERMS_NOTE
        )
        user = (
            f"DataRequest:\n{_dump_request(request)}\n\n"
            f"Primary query: {primary_query.name}\n"
            f"Purpose: {primary_query.purpose}\n"
            f"SQL:\n{primary_query.sql}\n\n"
            'Return a JSON object with keys: "motivation", "composition", '
            '"collection_process", "preprocessing", "uses", "known_biases" '
            '(list of strings), "maintenance". Return ONLY the JSON object.'
        )
        raw = self._call_claude(system, user)
        parsed = _extract_json(raw)
        if not isinstance(parsed, dict):
            raise LLMParseError(
                f"generate_datasheet: expected JSON object, got {type(parsed).__name__}"
            )
        where = "generate_datasheet"
        try:
            return Datasheet(
                motivation=_coerce_field(where, "motivation", str, parsed["motivation"]),
                composition=_coerce_field(where, "composition", str, parsed["composition"]),
                collection_process=_coerce_field(
                    where, "collection_process", str, parsed["collection_process"]
                ),
                preprocessing=_coerce_field(where, "preprocessing", str, parsed["preprocessing"]),
                uses=_coerce_field(where, "uses", str, parsed["uses"]),
                known_biases=_coerce_field(where, "known_biases", _texts, parsed["known_biases"]),
                maintenance=_coerce_field(where, "maintenance", str, parsed["maintenance"]),
            )
        except KeyError as exc:
            raise LLMParseError(f"{where}: missing key {exc}") from exc

    def generate_baseline_query(
        self,
        request: DataRequest,
        metric_name: str,
        metric_definition: str,
        measurement_window: str,
    ) -> BaselineQuerySpec:
        system = (
            "You are a senior P&C insurance data analyst. Given a baseline "
            "metric definition and a measurement window, write a single "
            "SELECT query that computes the scalar baseline value for the "
            "current state of the business. Return ONE row whose FIRST "
            "column is the scalar value."
            + _dialect_note(self._sql_dialect)
        )
        user = (
            f"DataRequest:\n{_dump_request(request)}\n\n"
            f"Baseline metric name: {metric_name}\n"
            f"Baseline metric definition: {metric_definition}\n"
            f"Measurement window: {measurement_window}\n\n"
            'Return a JSON object with keys: "metric_name" (echo back), '
            '"sql" (a SELECT statement whose first column of the first row '
            'is the scalar baseline value), "measurement_unit" (a short '
            'free-form unit string, e.g. "percent", "USD", "count", "ratio", '
            'or "days"). Return ONLY the JSON object, no prose.'
        )
        raw = self._call_claude(system, user)
        parsed = _extract_json(raw)
        if not isinstance(parsed, dict):
            raise LLMParseError(
                f"generate_baseline_query: expected JSON object, got {type(parsed).__name__}"
            )
        where = "generate_baseline_query"
        try:
            return BaselineQuerySpec(
                metric_name=_coerce_field(where, "metric_name", str, parsed["metric_name"]),
                sql=_coerce_field(where, "sql", str, parsed["sql"]),
                measurement_unit=_coerce_field(
                    where, "measurement_unit", str, parsed["measurement_unit"]
                ),
            )
        except KeyError as exc:
            raise LLMParseError(f"{where}: missing key {exc}") from exc

    def rank_candidate_tables(
        self,
        entries: list[DataSourceEntry],
        request_context: str | None,
    ) -> list[TableRanking]:
        """Rank candidate tables against a request context.

        Called by ``discovery.probe_information_schema`` when
        ``--rank-with-llm`` is set. Returns one :class:`TableRanking` per
        input entry (in any order). Entries not returned by Claude are
        assigned no ranking by the caller — ``relevance_score`` stays
        ``None`` on the corresponding :class:`DataSourceEntry`.
        """
        system = (
            "You are a senior P&C insurance data analyst. Given a candidate "
            "list of database tables and a request context, rank each table "
            "by its relevance to the request on a 0.0-1.0 scale."
        )
        table_summaries = "\n".join(
            f"- {e.fully_qualified_name} "
            f"({e.entity_kind}, {len(e.columns)} cols): "
            f"{', '.join(c.name for c in e.columns[:8])}"
            for e in entries
        )
        context = request_context or "(no explicit request context; rank by generality)"
        user = (
            f"Request context: {context}\n\n"
            f"Candidate tables:\n{table_summaries}\n\n"
            "Return a JSON array. Each element is an object with keys: "
            '"fully_qualified_name" (verbatim from the input), '
            '"relevance_score" (float 0.0-1.0), "relevance_reason" (one '
            "sentence). Return ONLY the JSON array, no prose."
        )
        raw = self._call_claude(system, user)
        parsed = _extract_json(raw)
        if not isinstance(parsed, list):
            raise LLMParseError(
                f"rank_candidate_tables: expected JSON array, got {type(parsed).__name__}"
            )
        return [
            _table_ranking(f"rank_candidate_tables[{i}]", item) for i, item in enumerate(parsed)
        ]

    def _call_claude(self, system: str, user: str) -> str:
        response = self._client.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        # A response that stopped because it hit ``max_tokens`` is truncated
        # mid-output: the caller's ``_extract_json`` would fail with a generic
        # "non-JSON" error that hides the real cause. Detect the truncation
        # explicitly and raise an actionable error naming the cap (Session 167 /
        # gap #3). ``getattr`` tolerates fakes whose response object omits
        # ``stop_reason``. No retry — the seam has no continuation path (Trap 5;
        # and ``claude-sonnet-4-6`` rejects the assistant-prefill continuation
        # pattern with a 400). The message is kept byte-identical to the intake
        # client's twin guard (pinned by ``tests/test_llm_json_parity.py``).
        if getattr(response, "stop_reason", None) == "max_tokens":
            raise LLMParseError(
                f"Claude response truncated at max_tokens={self._max_tokens} "
                "(stop_reason='max_tokens'); the response is incomplete. "
                "Raise max_tokens for this client."
            )
        if not response.content:
            raise LLMParseError("Claude returned an empty content list")
        block = response.content[0]
        if not isinstance(block, TextBlock):
            raise LLMParseError(
                f"expected TextBlock from Claude, got {type(block).__name__}"
            )
        return block.text


def _dump_request(request: DataRequest) -> str:
    """Serialize a request for prompt insertion, hiding the inventory.

    The inventory is rendered by :func:`_build_inventory_block` in a more
    prompt-friendly shape; duplicating it in the raw JSON dump would waste
    tokens and risk the LLM parsing two inconsistent copies on large
    inventories.
    """
    payload = request.model_dump(mode="json")
    payload.pop("data_source_inventory", None)
    return json.dumps(payload, indent=2)


def _sanitize_prompt_field(
    value: str | None, max_chars: int = MAX_INVENTORY_FIELD_CHARS
) -> str:
    """Strip control characters (keeping newline/tab) and bound length.

    Producer-supplied content (``description``, ``relevance_reason``) is fed
    to Claude. Adversarial or malformed content could distort the prompt or
    blow the token budget; this helper removes control characters below
    ASCII 32 (except ``\\n`` and ``\\t``) and truncates at ``max_chars`` with
    an ellipsis. Plan §9 Phase 3 gotcha #2 + §12 Q5 (default 2000).
    """
    if value is None:
        return ""
    cleaned = "".join(
        ch for ch in value if ch in ("\n", "\t") or ord(ch) >= 32
    )
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars] + "..."
    return cleaned


def _build_inventory_block(
    inventory: DataSourceInventory | None,
) -> str:
    """Render a :class:`DataSourceInventory` as a prompt-ready summary block.

    ``None`` or empty-entries inventories yield an empty string (pre-Phase-3
    behaviour preserved). Non-empty inventories are sorted by
    ``relevance_score`` descending (None → 0.0) and truncated to
    :data:`MAX_INVENTORY_ENTRIES_IN_PROMPT`; a trailing note reports the
    truncation count when applicable.
    """
    if inventory is None or not inventory.entries:
        return ""
    ranked = sorted(
        inventory.entries,
        key=lambda e: e.relevance_score if e.relevance_score is not None else 0.0,
        reverse=True,
    )
    top = ranked[:MAX_INVENTORY_ENTRIES_IN_PROMPT]
    remainder = len(ranked) - len(top)
    lines: list[str] = [
        "Available data sources (prefer these tables when writing SQL):"
    ]
    for entry in top:
        col_preview = ", ".join(c.name for c in entry.columns[:8])
        if len(entry.columns) > 8:
            col_preview += f", ... (+{len(entry.columns) - 8} more)"
        parts = [f"- {entry.fully_qualified_name} ({entry.entity_kind})"]
        if col_preview:
            parts.append(f"  columns: {col_preview}")
        desc = _sanitize_prompt_field(entry.description)
        if desc:
            parts.append(f"  description: {desc}")
        reason = _sanitize_prompt_field(entry.relevance_reason)
        if reason:
            parts.append(f"  relevance: {reason}")
        lines.append("\n".join(parts))
    if remainder > 0:
        lines.append(f"... and {remainder} more sources truncated.")
    return "\n".join(lines)


def _dump_qc_status(
    quality_checks: list[list[QualityCheck]], db_executed: bool
) -> str:
    header = f"db_executed={db_executed}\n"
    lines: list[str] = []
    for i, group in enumerate(quality_checks):
        for qc in group:
            lines.append(
                f"[{i}] {qc.check_name}: {qc.execution_status} — {qc.result_summary}"
            )
    return header + ("\n".join(lines) if lines else "(no checks)")


#: A fenced block, searched for in a reply that is not JSON where it starts. The pattern says
#: nothing about the whitespace around the block, on purpose: ``_extract_json`` strips what the
#: group captured. A ``\s*`` before the lazy ``(.*?)`` made the search take time proportional to
#: the *square* of a whitespace run that was followed by text and by no closing fence (the reply
#: is stripped first, so a run at its very end never mattered; 8,000 characters: 0.38 s; 100,000:
#: 59 s; Session 324); the ``\n?`` after the group did nothing either. Keep the group the only
#: thing that can consume the text between the fences. The intake agent's twin has the same pattern,
#: and ``tests/test_code_fence_is_linear.py`` holds both to the time and to the old answers.
_CODE_FENCE = re.compile(r"```(?:json)?(.*?)```", re.DOTALL)

#: What a reply that is JSON the stdlib parser refuses to read starts with, up to the cause (the
#: class and message of the error ``json.loads`` raised). Both ``_extract_json`` copies use this
#: text, which ``tests/test_llm_json_parity.py`` holds identical.
_UNREADABLE_JSON = "Claude returned JSON the parser cannot read ("


def _extract_json(raw: str) -> Any:
    """Parse JSON from an LLM response, defensively stripping markdown fences.

    Models sometimes return clean JSON and sometimes wrap it in a ``` ```json
    … ``` ``` (or ``` ``` … ``` ```) fence, occasionally with prose before or
    after the fence. We try the bare response first (fast path: already valid
    JSON); on :class:`json.JSONDecodeError` we search for a fenced block
    anywhere in the response and retry with its contents. Only if both attempts
    fail do we raise :class:`LLMParseError`, surfacing the bare-parse error
    since that's what the caller sees on a truly malformed response.

    Well-formed JSON the parser still refuses to read is an attempt that failed too (Session
    318): ``json.loads`` raises a plain :class:`ValueError`, not a ``JSONDecodeError``, for an
    integer of more than ``sys.get_int_max_str_digits()`` digits (4,300 by default), and a
    :class:`RecursionError` for nesting past its own limit; a reply holding either used to leave
    this function as that bare error, which the SQL sweep does not treat as a parse failure (it
    scores :class:`LLMParseError` a miss after a retry, retries and then excludes transport
    errors, and aborts on anything else). Such a reply is not searched for a fence (it is not
    prose around one, and a string inside it could hold a fence-shaped snippet); a fenced block
    that is such JSON names its own cause, as the bare reply's does. The message shows the reply's
    first 200 characters, as it does for any reply that is not JSON.

    Tracked bug: Session 51 live-LLM run `run_id=run_b1_resume_live_1776570556`
    crashed here because the previous regex required the entire stripped
    response to be a fenced block (``^…$`` anchors); sonnet-4-6 added prose
    around the fence, and :func:`json.loads` saw the opening backticks.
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
            raise LLMParseError(
                f"Claude returned non-JSON: {error}: {stripped[:200]!r}"
            ) from error
        raise LLMParseError(
            f"{_UNREADABLE_JSON}{type(error).__name__}: {error}): {stripped[:200]!r}"
        ) from error
