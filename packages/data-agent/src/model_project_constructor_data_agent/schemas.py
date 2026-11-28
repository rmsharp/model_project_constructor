"""Data Agent request/report schemas — canonical definitions.

These schemas are the single source of truth for the Data Agent's public API.
The main ``model_project_constructor`` package re-exports them from
``schemas/v1/data.py`` for backward compatibility with pipeline code, but the
authoritative versions live here so the standalone distribution has zero
runtime dependency on the orchestrator.

This module has its own minimal ``StrictBase`` (three lines) so the standalone
wheel is independent of ``model_project_constructor.schemas.v1.common``.
``StrictBase`` in the main package and here are deliberately duplicated — the
coupling cost (two three-line classes) is cheaper than the coupling it would
introduce if either inherited from the other.

Per §7 of ``docs/planning/architecture-plan.md`` this module MUST NOT
reference ``IntakeReport`` or anything under ``schemas.v1.intake``. The
adapter that turns an intake report into a :class:`DataRequest` lives in the
orchestrator, not here.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


class StrictBase(BaseModel):
    """Base for every Data Agent schema.

    - ``extra="forbid"`` so typos in producer code fail loudly instead of
      silently dropping fields.
    - ``protected_namespaces=()`` disables Pydantic v2's warning on field names
      that start with ``model_``.
    """

    model_config = ConfigDict(extra="forbid", protected_namespaces=())


# The widest integer the website graph's checkpoint serializer carries: LangGraph's msgpack
# ``JsonPlusSerializer`` packs a signed or unsigned 64-bit integer and raises
# ``TypeError: Integer exceeds 64-bit range`` for anything else. Pydantic's ``int`` has no limit and
# a ``dict[str, Any]`` has none at any depth, so a data report that validated with ``10**30`` in one
# made ``WebsiteAgent.run`` create the host project and then crash at its first checkpoint (found by
# Session 315; the intake report's four fields were bounded the same way). These two numbers are
# written twice on purpose, here and in ``model_project_constructor.schemas.v1.common``: this
# standalone package imports nothing from the main one (see the module docstring), the cost of the
# copy is two lines, and ``tests/data_agent_package/test_checkpoint_int.py`` pins both to the
# serializer's own edges.
CHECKPOINT_INT_MIN = -(2**63)
CHECKPOINT_INT_MAX = 2**64 - 1

# An ``int`` field of a report this package defines uses this, never a bare ``int``.
CheckpointInt = Annotated[int, Field(ge=CHECKPOINT_INT_MIN, le=CHECKPOINT_INT_MAX)]

# How many characters of a dict key a refusal's path shows. The path is a hint for the operator, not
# a copy of the data.
_PATH_KEY_WIDTH = 40


def _key_text(key: object) -> str:
    """``key`` as a path segment: its ``repr``, cut short, and never an exception.

    A key can be any hashable, and a hostile one can make ``repr`` raise or return a megabyte.
    """
    try:
        text = repr(key)
    except Exception:  # noqa: BLE001 - a path segment must not become the error
        text = "<unprintable key>"
    return text if len(text) <= _PATH_KEY_WIDTH else text[: _PATH_KEY_WIDTH - 3] + "..."


def _path_text(trail: Any) -> str:
    """The path a ``trail`` spells: linked ``(parent, key_or_index)`` pairs, innermost first, joined
    outermost first. A key shows as its ``repr`` and an index, being an integer, as itself. Only a
    refusal reads a trail, so the walk spends nothing on paths."""
    segments: list[str] = []
    while trail is not None:
        trail, key = trail
        segments.append(f"[{_key_text(key)}]")
    return "".join(reversed(segments))


class _KeySegment:
    """The path segment for a dict key that is itself what was read.

    It shows as a fixed ``<key>`` and never as the key's text: that key can be the very integer the
    walk refuses, and the message must not print it.
    """

    def __repr__(self) -> str:
        return "<key>"


_KEY = _KeySegment()


def refuse_wide_integers(value: dict[str, Any], *, include_keys: bool = False) -> dict[str, Any]:
    """Raise ``ValueError`` if ``value`` holds, at any depth, an integer the serializer refuses.

    It reads integers and the containers that hold them (dicts, lists, tuples, sets) and nothing
    else: a string, a float, a boolean, ``bytes`` or a date is neither refused nor changed, and the
    dict is returned as it came. An object that only becomes an integer when pydantic dumps it (an
    ``Enum`` member, a dataclass, a model, a generator) is not read either; none can come from JSON
    or from a database driver. The message names where the first wide integer is, in reading order,
    and how many bits it has; it never prints the integer, because ``str`` of one past 4,300 digits
    raises ``ValueError`` in CPython and would replace the refusal with a different error.

    A dict key is not read unless ``include_keys`` is true. A JSON-mode dump turns every key into
    text, so the data report's two free-form dicts, which are stored that way, need no more. A graph
    that stores a dict exactly as it was given (the intake graph's state) hands the serializer the
    key itself, which it refuses when the key is a wide integer, or a tuple or frozenset holding
    one. Such a key is read before its value and shown as ``<key>``, never as its text.

    The walk is iterative, so a deeply nested value cannot exhaust the stack, and it reads each
    container once, so a shared sub-structure (a diamond of ``2**30`` paths) or a cycle (which a
    JSON dump refuses on its own account) cannot make it run long or forever. It keeps every
    container it has read alive until it returns: an ``id`` can be reused once its object is freed,
    and a mapping that builds its values afresh on every ``items()`` would otherwise have a later
    container skipped as one already read. Each node costs a constant, however deep, because the
    path is built only when a refusal needs it.
    """
    read: dict[int, Any] = {}
    stack: list[tuple[Any, Any]] = [(value, None)]
    while stack:
        node, trail = stack.pop()
        if isinstance(node, int):
            if not CHECKPOINT_INT_MIN <= node <= CHECKPOINT_INT_MAX:
                raise ValueError(
                    f"integer at {_path_text(trail) or 'the top level'} has "
                    f"{node.bit_length()} bits, outside the range the checkpoint serializer "
                    f"carries ({CHECKPOINT_INT_MIN} to {CHECKPOINT_INT_MAX})"
                )
            continue
        is_mapping = isinstance(node, Mapping)
        if not (is_mapping or isinstance(node, (list, tuple, set, frozenset))):
            continue
        if id(node) in read:
            continue
        read[id(node)] = node
        children: list[tuple[Any, Any]] = []
        for key, child in node.items() if is_mapping else enumerate(node):
            # A text key holds no integer, so only another kind is worth reading.
            if include_keys and is_mapping and not isinstance(key, str):
                children.append((key, (trail, _KEY)))
            children.append((child, (trail, key)))
        # Pushed in reverse so the stack pops them in reading order.
        stack.extend(reversed(children))
    return value


# A ``dict[str, Any]`` field of a report this package defines uses this, never a bare one.
CheckpointDict = Annotated[dict[str, Any], AfterValidator(refuse_wide_integers)]


class DataGranularity(StrictBase):
    unit: str
    time_grain: Literal["event", "daily", "weekly", "monthly", "quarterly", "annual"]


class DataRequest(StrictBase):
    schema_version: Literal["1.0.0"] = "1.0.0"

    target_description: str
    target_granularity: DataGranularity
    required_features: list[str]
    population_filter: str
    time_range: str

    database_hint: str | None = None
    data_quality_concerns: list[str] = Field(default_factory=list)

    data_source_inventory: DataSourceInventory | None = None

    # Baseline-metric projection from upstream IntakeReport.value_measurement_plan
    # (architecture plan §3.2 invariant: intake defines, data agent executes).
    # All three present together or all three None.
    baseline_metric_name: str | None = None
    baseline_metric_definition: str | None = None
    baseline_measurement_window: str | None = None

    source: Literal["pipeline", "standalone"]
    source_ref: str


class QualityCheck(StrictBase):
    check_name: str
    check_sql: str
    expectation: str
    execution_status: Literal["PASSED", "FAILED", "ERROR", "NOT_EXECUTED"]
    result_summary: str
    raw_result: CheckpointDict | None = None


class Datasheet(StrictBase):
    """Per Gebru et al. 2021, 'Datasheets for Datasets'."""

    motivation: str
    composition: str
    collection_process: str
    preprocessing: str
    uses: str
    known_biases: list[str]
    maintenance: str


RowCountOrder = Literal["tens", "hundreds", "thousands", "millions"]
"""Canonical magnitude buckets for a primary query's expected row count.

This named alias is the single source for the vocabulary: the Anthropic client's
prompt prose derives its enumeration from it via ``get_args``
(``anthropic_client._ROW_COUNT_ORDER_CHOICES``), so the producer prose cannot
drift from this validator. Kept in-wheel — the standalone package must not import
the main package's ``join_members`` helper (decoupling boundary; the decoupling
test would not even catch such an import — see
docs/planning/o4-controlled-vocabulary-plan.md §1.4)."""


class PrimaryQuery(StrictBase):
    name: str
    sql: str
    purpose: str
    expected_row_count_order: RowCountOrder
    quality_checks: list[QualityCheck]
    datasheet: Datasheet
    inventory_entries_used: list[str] = Field(default_factory=list)


class BaselineSnapshot(StrictBase):
    metric_name: str
    value: float | None
    # measurement_unit is free-form by design (O4 plan §1.5): domain units are
    # unbounded ("percent", "USD", "count", "claims", "basis points", ...), so
    # this is intentionally a bare str, NOT a Literal. Do not "complete" the
    # audit by closing this set.
    measurement_unit: str
    measurement_window_start: datetime | None = None
    measurement_window_end: datetime | None = None
    query_sql: str
    query_execution_status: Literal["EXECUTED", "NOT_EXECUTED", "FAILED"]
    caveats: list[str] = Field(default_factory=list)


class DataReport(StrictBase):
    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["COMPLETE", "INCOMPLETE_REQUEST", "EXECUTION_FAILED"]
    request: DataRequest
    primary_queries: list[PrimaryQuery]
    summary: str
    confirmed_expectations: list[str]
    unconfirmed_expectations: list[str]
    data_quality_concerns: list[str]
    created_at: datetime
    baseline_snapshot: BaselineSnapshot | None = None


class ColumnMetadata(StrictBase):
    name: str
    data_type: str
    nullable: bool | None = None
    description: str | None = None
    is_primary_key: bool = False
    is_foreign_key: bool = False
    foreign_key_target: str | None = None


class ProducerMetadata(StrictBase):
    producer_id: str
    producer_type: Literal["curated", "automated", "interview", "external_catalog"]
    produced_at: datetime
    producer_version: str | None = None
    notes: str | None = None


class DataSourceEntry(StrictBase):
    schema_version: Literal["1.0.0"] = "1.0.0"

    name: str
    namespace: str | None = None
    source_system: str | None = None
    fully_qualified_name: str

    entity_kind: Literal[
        "table", "view", "materialized_view", "file_dataset", "feature_view", "other"
    ]

    columns: list[ColumnMetadata] = Field(default_factory=list)
    primary_key_columns: list[str] = Field(default_factory=list)
    row_count_estimate: CheckpointInt | None = None

    description: str | None = None
    business_domain: str | None = None
    entity_types: list[str] = Field(default_factory=list)

    relevance_score: float | None = None
    relevance_reason: str | None = None

    last_updated_at: datetime | None = None
    refresh_cadence: str | None = None
    access_notes: str | None = None
    owning_team: str | None = None

    producer_id: str

    extra: CheckpointDict = Field(default_factory=dict)


class DataSourceInventory(StrictBase):
    schema_version: Literal["1.0.0"] = "1.0.0"
    entries: list[DataSourceEntry] = Field(default_factory=list)
    producers: list[ProducerMetadata] = Field(default_factory=list)
    created_at: datetime
    request_context: str | None = None

    @model_validator(mode="after")
    def _producer_ids_resolve(self) -> DataSourceInventory:
        known = {p.producer_id for p in self.producers}
        dangling = sorted({e.producer_id for e in self.entries if e.producer_id not in known})
        if dangling:
            raise ValueError(
                f"DataSourceEntry.producer_id values do not resolve to any "
                f"ProducerMetadata.producer_id: {dangling}. "
                f"Known producers: {sorted(known)}."
            )
        return self


__all__ = [
    "StrictBase",
    "DataGranularity",
    "DataRequest",
    "QualityCheck",
    "Datasheet",
    "RowCountOrder",
    "PrimaryQuery",
    "BaselineSnapshot",
    "DataReport",
    "ColumnMetadata",
    "ProducerMetadata",
    "DataSourceEntry",
    "DataSourceInventory",
]
