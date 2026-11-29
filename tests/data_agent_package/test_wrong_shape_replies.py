"""A reply whose field has the wrong shape ends a data-agent builder with ``LLMParseError``.

``BACKLOG.md`` ("A bare ``KeyError`` from a well-formed-but-wrong-keyed model response aborts the
whole sweep", filed by Session 221, widened by Session 320) filed it: the six builders of
``AnthropicLLMClient`` (and so of the Bedrock and OpenCode clients, which inherit them) coerce each
field of a model's reply with ``str(...)``, ``float(...)`` or a list of ``str(...)`` and read each
key with ``item["key"]``, so a reply of the wrong shape (a key the model left out, ``null`` where a
list belongs, ``"high"`` where a score belongs, a list where an object belongs) left the builder as
a bare ``KeyError``, ``TypeError``, ``ValueError`` or ``OverflowError``. Nothing in the data graph
catches those: ``DataAgent.run`` wrote ``graph crashed: KeyError`` and the SQL sweep, which retries
and then scores an ``LLMParseError`` and lets anything else abort the run, aborted a run that may be
hours in. The intake agent's twin was closed by Session 320 (``protocol.coerce_field``). **What
changes here is the class of the error, and so what a consumer that tells the classes apart does
with it** (the sweep; the ``graph crashed:`` line of a failed report; the note of an unranked
inventory); nothing about what a builder accepts.

**What these tests hold, and what they leave alone on purpose.** The fix must not change what is
accepted. The builders coerce leniently (``str(5)`` is ``"5"``; ``[str(x) for x in "ab"]`` is two
letters; ``float("0.5")`` is a score; an empty object or text as a group of checks is an empty
group). The intake sweeps were measured through the same leniencies (``BACKLOG.md``, the Larkspur
item, point (i); nothing here measures the data agent's): narrowing it is the operator's call and
would change the instrument, not fix a crash. So the differential here is against the builders as
they stood, written out below (``_old_*``), for every field, every shape and every builder: a
reply the old builder refused must now end as exactly ``LLMParseError`` and a reply it built must
build exactly what it built. The lenient acceptances are not endorsed by this file.

Layers: the premise (the old builders refuse, and in exactly these slots), the grid (every field,
shape, absent key and element; the result types' fields cannot outgrow it), the message and the
chain, the helper alone and its twin in the intake agent, the deep values (Python 3.14's
``RecursionError``), and the consumers (``DataAgent.run``, the baseline node, the discovery probe,
the SQL sweep's sibling file, and the two subclasses that inherit the builders).
"""

from __future__ import annotations

import copy
import dataclasses
import json
import traceback
import types
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from anthropic.types import TextBlock
from model_project_constructor_data_agent import anthropic_client as da_client
from model_project_constructor_data_agent.agent import DataAgent
from model_project_constructor_data_agent.anthropic_client import (
    AnthropicLLMClient,
    LLMParseError,
    _coerce_field,
    _object,
    _score,
    _texts,
)
from model_project_constructor_data_agent.bedrock_client import BedrockLLMClient
from model_project_constructor_data_agent.db import ReadOnlyDB
from model_project_constructor_data_agent.discovery import (
    RANKING_FAILED_NOTE_PREFIX,
    probe_information_schema,
)
from model_project_constructor_data_agent.llm import (
    BaselineQuerySpec,
    PrimaryQuerySpec,
    QualityCheckSpec,
    SummaryResult,
    TableRanking,
)
from model_project_constructor_data_agent.nodes import make_baseline_collection
from model_project_constructor_data_agent.opencode_client import OpenCodeLLMClient
from model_project_constructor_data_agent.schemas import (
    ColumnMetadata,
    DataGranularity,
    DataRequest,
    Datasheet,
    DataSourceEntry,
)

from model_project_constructor.agents.intake.protocol import IntakeLLMError, coerce_field
from tests.agents.intake.test_wrong_shape_replies import (
    PARSING,
    ROUTE_DEPTH,
    TOO_DEEP,
    _deep,
    _Unprintable,
    needs_a_printing_limit,
)
from tests.json_limits import DIGIT_LIMIT

REQ = DataRequest(
    target_description="subrogation recovery on TX auto claims",
    target_granularity=DataGranularity(unit="claim", time_grain="event"),
    required_features=["paid_amount"],
    population_filter="TX auto",
    time_range="2024",
    source="standalone",
    source_ref="wrong-shape",
)
SPEC = PrimaryQuerySpec(name="q", sql="SELECT 1", purpose="x", expected_row_count_order="tens")
ENTRIES = [
    DataSourceEntry(
        name="claims",
        namespace="main",
        fully_qualified_name="main.claims",
        entity_kind="table",
        columns=[ColumnMetadata(name="claim_id", data_type="INTEGER", is_primary_key=True)],
        producer_id="information_schema_probe_v1",
    )
]

# --- the builders as they stood (Session 320's tree, verbatim apart from the names) -------------


def _old_primary_queries(parsed: Any) -> Any:
    return [
        PrimaryQuerySpec(
            name=str(item["name"]),
            sql=str(item["sql"]),
            purpose=str(item["purpose"]),
            expected_row_count_order=str(item["expected_row_count_order"]),
            inventory_entries_used=[str(x) for x in item.get("inventory_entries_used", [])],
        )
        for item in parsed
    ]


def _old_quality_checks(parsed: Any) -> Any:
    return [
        [
            QualityCheckSpec(
                check_name=str(qc["check_name"]),
                check_sql=str(qc["check_sql"]),
                expectation=str(qc["expectation"]),
            )
            for qc in group
        ]
        for group in parsed
    ]


def _old_summary(parsed: Any) -> Any:
    return SummaryResult(
        summary=str(parsed["summary"]),
        confirmed_expectations=[str(x) for x in parsed["confirmed_expectations"]],
        unconfirmed_expectations=[str(x) for x in parsed["unconfirmed_expectations"]],
        data_quality_concerns=[str(x) for x in parsed["data_quality_concerns"]],
    )


def _old_datasheet(parsed: Any) -> Any:
    return Datasheet(
        motivation=str(parsed["motivation"]),
        composition=str(parsed["composition"]),
        collection_process=str(parsed["collection_process"]),
        preprocessing=str(parsed["preprocessing"]),
        uses=str(parsed["uses"]),
        known_biases=[str(x) for x in parsed["known_biases"]],
        maintenance=str(parsed["maintenance"]),
    )


def _old_baseline(parsed: Any) -> Any:
    return BaselineQuerySpec(
        metric_name=str(parsed["metric_name"]),
        sql=str(parsed["sql"]),
        measurement_unit=str(parsed["measurement_unit"]),
    )


def _old_rankings(parsed: Any) -> Any:
    return [
        TableRanking(
            fully_qualified_name=str(item["fully_qualified_name"]),
            relevance_score=float(item["relevance_score"]),
            relevance_reason=str(item["relevance_reason"]),
        )
        for item in parsed
    ]


#: Every class an old builder let out for a reply of the wrong shape. An old builder that raises
#: anything else on the grid fails the test loudly: the premise has moved.
OLD_CLASSES = (KeyError, TypeError, ValueError, OverflowError, RecursionError)

# --- the replies, the shapes, the builders ----------------------------------------------------

PRIMARY = {
    "name": "q1",
    "sql": "SELECT 1",
    "purpose": "p",
    "expected_row_count_order": "tens",
    "inventory_entries_used": ["main.claims"],
}
QC = {"check_name": "c", "check_sql": "SELECT 1", "expectation": "e"}
SUMMARY = {
    "summary": "s",
    "confirmed_expectations": ["a"],
    "unconfirmed_expectations": ["b"],
    "data_quality_concerns": ["c"],
}
SHEET = {
    "motivation": "m",
    "composition": "c",
    "collection_process": "cp",
    "preprocessing": "pp",
    "uses": "u",
    "known_biases": ["b"],
    "maintenance": "mt",
}
BASELINE = {"metric_name": "m", "sql": "SELECT 1", "measurement_unit": "count"}
RANK = {"fully_qualified_name": "main.claims", "relevance_score": 0.5, "relevance_reason": "r"}

#: A JSON value of each kind a model can write, and the shapes that sit close to what a field
#: takes (a number as a text, a pair, a list of one-letter texts, an empty object). Nesting is
#: moderate on purpose: the deep cases have their own tests, and a deep value compares recursively.
SHAPES: list[tuple[str, Any]] = [
    ("text", "text"),
    ("empty-text", ""),
    ("null", None),
    ("zero", 0),
    ("int", 5),
    ("neg-int", -3),
    ("float", 2.5),
    ("float-huge", 1e308),
    ("true", True),
    ("false", False),
    ("empty-list", []),
    ("list-of-text", ["a"]),
    ("list-of-two-letters", ["ab"]),
    ("list-of-int", [1]),
    ("list-of-null", [None]),
    ("list-of-object", [{"a": 1}]),
    ("list-of-pair", [["a", "b"]]),
    ("list-of-triple", [["a", "b", "c"]]),
    ("list-with-empty-text", ["", "x"]),
    ("list-of-six", ["a", "b", "c", "d", "e", "f"]),
    ("empty-object", {}),
    ("object", {"a": 1}),
    ("object-nested", {"a": {"b": [1, 2]}}),
    ("text-number", "0.5"),
    ("text-high", "high"),
    ("text-false", "false"),
    ("text-padded", "  x  "),
    # Values the lenient coercions must hand back unchanged: a float with many digits (rounding),
    # a negative zero (``+ 0.0``), a long list (capping), a long text (truncating).
    ("float-many-digits", 0.123456789012345678),
    ("neg-zero", -0.0),
    ("list-of-thirty", [f"e{i}" for i in range(30)]),
    ("long-text", "x" * 6000 + " tail"),
    ("list-of-long-texts", ["y" * 6000, "z"]),
    ("text-leading-zeros", "007"),
    ("nested-50", json.loads("[" * 50 + "]" * 50)),
    ("nested-200", json.loads("[" * 200 + "]" * 200)),
    # An integer past the range of a float, which JSON can write: ``float()`` raises OverflowError.
    ("int-400-digits", int("1" + "0" * 400)),
    ("nan", float("nan")),
    ("inf", float("inf")),
]
if DIGIT_LIMIT == 0 or DIGIT_LIMIT > 4100:
    SHAPES.append(("int-4000-digits", int("1" + "0" * 4000)))


@dataclass(frozen=True)
class Builder:
    name: str  # the method of the client
    #: One good element (a list builder) or the whole good object.
    base: dict[str, Any]
    #: A good element as the reply holds it: the reply's JSON value.
    wrap: Callable[[Any], Any]
    #: Further places a shape can sit in a reply: ``(slot, a reply value holding it)``.
    extras: tuple[tuple[str, Callable[[Any], Any]], ...]
    #: What every message about the (first) element starts with.
    prefix: str
    #: How each field is coerced: ``str``, ``texts`` (a list of ``str``) or ``float``.
    kinds: dict[str, str]
    #: The keys a reply may lack, with what the builder then uses.
    optional: dict[str, Any]
    old: Callable[[Any], Any]
    call: Callable[[AnthropicLLMClient], Any]
    result_type: type


BUILDERS = [
    Builder(
        name="generate_primary_queries",
        base=PRIMARY,
        wrap=lambda e: [e],
        extras=(("<element>", lambda v: [v]), ("<second element>", lambda v: [PRIMARY, v])),
        prefix="generate_primary_queries[0]",
        kinds={
            "name": "str",
            "sql": "str",
            "purpose": "str",
            "expected_row_count_order": "str",
            "inventory_entries_used": "texts",
        },
        optional={"inventory_entries_used": []},
        old=_old_primary_queries,
        call=lambda c: c.generate_primary_queries(REQ),
        result_type=PrimaryQuerySpec,
    ),
    Builder(
        name="generate_quality_checks",
        base=QC,
        wrap=lambda e: [[e]],
        extras=(
            ("<element>", lambda v: [[v]]),
            ("<second element>", lambda v: [[QC, v]]),
            ("<group>", lambda v: [v]),
        ),
        prefix="generate_quality_checks[0][0]",
        kinds={"check_name": "str", "check_sql": "str", "expectation": "str"},
        optional={},
        old=_old_quality_checks,
        call=lambda c: c.generate_quality_checks(REQ, [SPEC]),
        result_type=QualityCheckSpec,
    ),
    Builder(
        name="summarize",
        base=SUMMARY,
        wrap=lambda e: e,
        extras=(),
        prefix="summarize",
        kinds={
            "summary": "str",
            "confirmed_expectations": "texts",
            "unconfirmed_expectations": "texts",
            "data_quality_concerns": "texts",
        },
        optional={},
        old=_old_summary,
        call=lambda c: c.summarize(REQ, [SPEC], [[]], db_executed=True),
        result_type=SummaryResult,
    ),
    Builder(
        name="generate_datasheet",
        base=SHEET,
        wrap=lambda e: e,
        extras=(),
        prefix="generate_datasheet",
        kinds={
            "motivation": "str",
            "composition": "str",
            "collection_process": "str",
            "preprocessing": "str",
            "uses": "str",
            "known_biases": "texts",
            "maintenance": "str",
        },
        optional={},
        old=_old_datasheet,
        call=lambda c: c.generate_datasheet(REQ, SPEC),
        result_type=Datasheet,
    ),
    Builder(
        name="generate_baseline_query",
        base=BASELINE,
        wrap=lambda e: e,
        extras=(),
        prefix="generate_baseline_query",
        kinds={"metric_name": "str", "sql": "str", "measurement_unit": "str"},
        optional={},
        old=_old_baseline,
        call=lambda c: c.generate_baseline_query(REQ, "m", "d", "w"),
        result_type=BaselineQuerySpec,
    ),
    Builder(
        name="rank_candidate_tables",
        base=RANK,
        wrap=lambda e: [e],
        extras=(("<element>", lambda v: [v]), ("<second element>", lambda v: [RANK, v])),
        prefix="rank_candidate_tables[0]",
        kinds={
            "fully_qualified_name": "str",
            "relevance_score": "float",
            "relevance_reason": "str",
        },
        optional={},
        old=_old_rankings,
        call=lambda c: c.rank_candidate_tables(ENTRIES, "ctx"),
        result_type=TableRanking,
    ),
]
BY_NAME = {b.name: b for b in BUILDERS}


def _sdk(replies: list[str]) -> Any:
    """The SDK, as far as the client touches it: each call answers the next reply."""

    def create(**_kwargs: Any) -> Any:
        return types.SimpleNamespace(
            content=[TextBlock(text=replies.pop(0), type="text")], stop_reason=None
        )

    return types.SimpleNamespace(messages=types.SimpleNamespace(create=create))


def _client(reply: str) -> AnthropicLLMClient:
    return AnthropicLLMClient(client=_sdk([reply]))


def _cells(b: Builder) -> list[tuple[str, Any]]:
    """``(cell id, the reply's JSON value)`` for every field x shape, every absent key, and every
    extra place a shape can sit."""
    cells: list[tuple[str, Any]] = []
    for field in b.base:
        for shape_id, value in SHAPES:
            cells.append((f"{field}/{shape_id}", b.wrap({**b.base, field: copy.deepcopy(value)})))
    for field in b.base:
        cells.append((f"{field}/absent", b.wrap({k: v for k, v in b.base.items() if k != field})))
    for slot, make in b.extras:
        for shape_id, value in SHAPES:
            cells.append((f"{slot}/{shape_id}", make(copy.deepcopy(value))))
    return cells


def _old_outcome(b: Builder, text: str) -> tuple[str, Any]:
    parsed = json.loads(text)
    try:
        return ("built", repr(b.old(parsed)))
    except OLD_CLASSES as exc:
        return ("refused", exc)


def _new_outcome(b: Builder, text: str) -> tuple[str, Any]:
    try:
        result = b.call(_client(text))
    except LLMParseError as exc:
        return ("refused", exc)
    except BaseException as exc:  # noqa: BLE001 - the class is what is reported
        return ("bare", exc)
    return ("built", repr(result))


def _id(b: Builder) -> str:
    return b.name


#: The slots in which the old builders refused a reply, with the classes they let out, found by the
#: grid below. If this is not what the old builders do, the grid exercises nothing, or the wrong
#: things. (A key the reply lacks is a ``KeyError``; a ``<...>`` slot is a place a shape sits.)
REFUSING = {
    "generate_primary_queries": {
        "inventory_entries_used": {"TypeError"},
        "name/absent": {"KeyError"},
        "sql/absent": {"KeyError"},
        "purpose/absent": {"KeyError"},
        "expected_row_count_order/absent": {"KeyError"},
        "<element>": {"KeyError", "TypeError"},
        "<second element>": {"KeyError", "TypeError"},
    },
    "generate_quality_checks": {
        "check_name/absent": {"KeyError"},
        "check_sql/absent": {"KeyError"},
        "expectation/absent": {"KeyError"},
        "<element>": {"KeyError", "TypeError"},
        "<second element>": {"KeyError", "TypeError"},
        "<group>": {"KeyError", "TypeError"},
    },
    "summarize": {
        "confirmed_expectations": {"TypeError"},
        "unconfirmed_expectations": {"TypeError"},
        "data_quality_concerns": {"TypeError"},
        "summary/absent": {"KeyError"},
        "confirmed_expectations/absent": {"KeyError"},
        "unconfirmed_expectations/absent": {"KeyError"},
        "data_quality_concerns/absent": {"KeyError"},
    },
    "generate_datasheet": {
        "known_biases": {"TypeError"},
        **{
            f"{f}/absent": {"KeyError"}
            for f in (
                "motivation",
                "composition",
                "collection_process",
                "preprocessing",
                "uses",
                "known_biases",
                "maintenance",
            )
        },
    },
    "generate_baseline_query": {
        "metric_name/absent": {"KeyError"},
        "sql/absent": {"KeyError"},
        "measurement_unit/absent": {"KeyError"},
    },
    "rank_candidate_tables": {
        "relevance_score": {"TypeError", "ValueError", "OverflowError"},
        "fully_qualified_name/absent": {"KeyError"},
        "relevance_score/absent": {"KeyError"},
        "relevance_reason/absent": {"KeyError"},
        "<element>": {"KeyError", "TypeError"},
        "<second element>": {"KeyError", "TypeError"},
    },
}


def test_the_premise_the_old_builders_refuse_in_exactly_these_slots() -> None:
    assert len(SHAPES) >= 39, "the shape set shrank: the grid sees less than it did"
    for b in BUILDERS:
        found: dict[str, set[str]] = {}
        for cell_id, value in _cells(b):
            kind, old = _old_outcome(b, json.dumps(value))
            if kind == "refused":
                slot = cell_id.rpartition("/")[0] if not cell_id.endswith("/absent") else cell_id
                found.setdefault(slot, set()).add(type(old).__name__)
        assert found == REFUSING[b.name], b.name


def _field_names(result_type: type) -> set[str]:
    """The fields of a result type, a dataclass or a pydantic model."""
    if dataclasses.is_dataclass(result_type):
        return {f.name for f in dataclasses.fields(result_type)}
    return set(result_type.model_fields)  # type: ignore[attr-defined]


def test_the_grid_holds_every_field_of_the_result_types() -> None:
    """A field added to a result type must be added to the replies above and to ``kinds``, or
    this goes red: the differential cannot hold a field it does not list."""
    for b in BUILDERS:
        assert _field_names(b.result_type) == set(b.kinds), b.name
        assert set(b.base) == set(b.kinds), b.name
        assert set(b.optional) <= set(b.kinds), b.name
        assert set(b.kinds.values()) <= {"str", "texts", "float"}, b.name


@pytest.mark.parametrize("b", BUILDERS, ids=_id)
def test_every_cell_is_built_as_it_was_or_refused_by_the_parse_error(b: Builder) -> None:
    """The differential. For each cell: the old builder refused it, and the call now raises exactly
    ``LLMParseError`` (its cause the old class where there is one); or it built a value, and the
    call builds that same value."""
    wrong: list[str] = []
    refused = 0
    built = 0
    for cell_id, value in _cells(b):
        text = json.dumps(value)
        old_kind, old = _old_outcome(b, text)
        new_kind, new = _new_outcome(b, text)
        if old_kind == "refused":
            refused += 1
            old_class = type(old).__name__
            if new_kind != "refused" or type(new) is not LLMParseError:
                wrong.append(f"{cell_id}: old {old_class}, now {new_kind} {type(new).__name__}")
                continue
            message = str(new)
            if old_class == "KeyError":
                ok = "missing key" in message
            else:
                ok = "has the wrong shape" in message or "expected JSON" in message
            if new.__cause__ is not None and type(new.__cause__).__name__ != old_class:
                ok = False
            if not ok:
                wrong.append(f"{cell_id}: old {old_class}, now {message!r} ({new.__cause__!r})")
        else:
            built += 1
            if (new_kind, new) != ("built", old):
                got = new if new_kind == "built" else type(new).__name__
                wrong.append(f"{cell_id}: built {old}, now {new_kind} {got}")
    assert not wrong, "\n".join(wrong)
    assert built, "the grid built nothing: it is not exercising the acceptances"
    assert refused, "the grid refused nothing: it is not exercising the fix"


#: The builders whose reply is a list: the three that read elements.
LIST_BUILDERS = [b for b in BUILDERS if b.extras]


def test_the_list_builders_are_the_three_that_read_elements() -> None:
    assert [b.name for b in LIST_BUILDERS] == [
        "generate_primary_queries",
        "generate_quality_checks",
        "rank_candidate_tables",
    ]


def _several(b: Builder) -> Any:
    """A reply of three elements (the quality checks: three groups of different lengths), each
    different from the others, with the lenient shapes the old builder took in the middle one."""
    e1 = {**b.base}
    e2 = {k: (v if not isinstance(v, str) else v + "-2") for k, v in b.base.items()}
    e3 = {k: (v if not isinstance(v, str) else v + "-3") for k, v in b.base.items()}
    if b.name == "generate_primary_queries":
        e2["inventory_entries_used"] = "ab"  # two letters, as it always was
        return [e1, e2, e3]
    if b.name == "generate_quality_checks":
        return [[e1, e2, e3], [], [e3, e1]]
    e2["relevance_score"] = "0.25"  # a number as text, as it always was
    return [e1, e2, e3]


@pytest.mark.parametrize("b", LIST_BUILDERS, ids=_id)
def test_a_reply_of_several_elements_builds_all_of_them_in_order(b: Builder) -> None:
    """The grid holds one element at a time; this holds the order and the count, which a builder
    that dropped, repeated or reordered what it read would change."""
    reply = _several(b)
    text = json.dumps(reply)
    assert _old_outcome(b, text)[0] == "built"
    assert _new_outcome(b, text) == _old_outcome(b, text)
    result = b.call(_client(text))
    assert len(result) == 3
    if b.name == "generate_quality_checks":
        assert [len(group) for group in result] == [3, 0, 2]
        assert [qc.check_name for qc in result[0]] == ["c", "c-2", "c-3"]
    else:
        assert [getattr(r, next(iter(b.kinds))) for r in result][1].endswith("-2")


@pytest.mark.parametrize("b", LIST_BUILDERS, ids=_id)
def test_a_reply_with_one_bad_element_returns_nothing_of_it(b: Builder) -> None:
    """A list builder does not return the good elements it read before the bad one: a reply of a
    good element and a bad one raises, and the good one is not handed back."""
    make = dict(b.extras)["<second element>"]
    with pytest.raises(LLMParseError) as refusal:
        b.call(_client(json.dumps(make(None))))
    assert type(refusal.value) is LLMParseError
    assert "[1]" in str(refusal.value), "the message names the second element"


# --- what a message says -----------------------------------------------------------------------


def _one(b: Builder, field: str, value: Any, *, drop: bool = False) -> Any:
    element = {k: v for k, v in b.base.items() if not (drop and k == field)}
    if not drop:
        element[field] = value
    return b.wrap(element)


#: ``(builder, the reply's JSON value, the message the refusal carries)``. Exact on purpose.
MESSAGES = [
    pytest.param(
        "generate_primary_queries",
        _one(BY_NAME["generate_primary_queries"], "inventory_entries_used", 7),
        "generate_primary_queries[0]: 'inventory_entries_used' has the wrong shape: "
        "got int (TypeError)",
        id="primary-list-field",
    ),
    pytest.param(
        "generate_primary_queries",
        [PRIMARY, {**PRIMARY, "inventory_entries_used": None}],
        "generate_primary_queries[1]: 'inventory_entries_used' has the wrong shape: "
        "got NoneType (TypeError)",
        id="primary-second-element-null",
    ),
    pytest.param(
        "generate_primary_queries",
        _one(BY_NAME["generate_primary_queries"], "sql", None, drop=True),
        "generate_primary_queries[0]: missing key 'sql'",
        id="primary-missing-key",
    ),
    pytest.param(
        "generate_primary_queries",
        [PRIMARY, 5],
        "generate_primary_queries[1]: expected JSON object, got int",
        id="primary-element-not-an-object",
    ),
    pytest.param(
        "generate_quality_checks",
        [None],
        "generate_quality_checks[0]: 'group' has the wrong shape: got NoneType (TypeError)",
        id="qc-group-null",
    ),
    pytest.param(
        "generate_quality_checks",
        [[QC, "x"]],
        "generate_quality_checks[0][1]: expected JSON object, got str",
        id="qc-element-not-an-object",
    ),
    pytest.param(
        "generate_quality_checks",
        [[{"check_name": "c", "check_sql": "SELECT 1"}]],
        "generate_quality_checks[0][0]: missing key 'expectation'",
        id="qc-missing-key",
    ),
    pytest.param(
        "summarize",
        {**SUMMARY, "confirmed_expectations": None},
        "summarize: 'confirmed_expectations' has the wrong shape: got NoneType (TypeError)",
        id="summarize-null-list",
    ),
    pytest.param(
        "summarize",
        {k: v for k, v in SUMMARY.items() if k != "summary"},
        "summarize: missing key 'summary'",
        id="summarize-missing-key",
    ),
    pytest.param(
        "generate_datasheet",
        {**SHEET, "known_biases": 7},
        "generate_datasheet: 'known_biases' has the wrong shape: got int (TypeError)",
        id="datasheet-number-for-list",
    ),
    pytest.param(
        "generate_baseline_query",
        {k: v for k, v in BASELINE.items() if k != "measurement_unit"},
        "generate_baseline_query: missing key 'measurement_unit'",
        id="baseline-missing-key",
    ),
    pytest.param(
        "rank_candidate_tables",
        [{**RANK, "relevance_score": "high"}],
        "rank_candidate_tables[0]: 'relevance_score' has the wrong shape: got str (ValueError)",
        id="rank-score-text",
    ),
    pytest.param(
        "rank_candidate_tables",
        [{**RANK, "relevance_score": None}],
        "rank_candidate_tables[0]: 'relevance_score' has the wrong shape: "
        "got NoneType (TypeError)",
        id="rank-score-null",
    ),
    pytest.param(
        "rank_candidate_tables",
        [RANK, {**RANK, "relevance_score": 10**400}],
        "rank_candidate_tables[1]: 'relevance_score' has the wrong shape: got int (OverflowError)",
        id="rank-score-too-wide-for-a-float",
    ),
    pytest.param(
        "generate_datasheet",
        {k: v for k, v in SHEET.items() if k != "uses"},
        "generate_datasheet: missing key 'uses'",
        id="datasheet-missing-key",
    ),
    pytest.param(
        "rank_candidate_tables",
        [RANK, {k: v for k, v in RANK.items() if k != "relevance_reason"}],
        "rank_candidate_tables[1]: missing key 'relevance_reason'",
        id="rank-missing-key-second-element",
    ),
    pytest.param(
        "generate_primary_queries",
        [PRIMARY, PRIMARY, {**PRIMARY, "inventory_entries_used": 7}],
        "generate_primary_queries[2]: 'inventory_entries_used' has the wrong shape: "
        "got int (TypeError)",
        id="primary-third-element",
    ),
    pytest.param(
        "rank_candidate_tables",
        [RANK, RANK, {**RANK, "relevance_score": None}],
        "rank_candidate_tables[2]: 'relevance_score' has the wrong shape: got NoneType (TypeError)",
        id="rank-third-element",
    ),
    pytest.param(
        "generate_quality_checks",
        [[QC], [QC, QC, "x"]],
        "generate_quality_checks[1][2]: expected JSON object, got str",
        id="qc-second-group-third-check",
    ),
    pytest.param(
        "generate_quality_checks",
        [[QC], [QC], [{"check_name": "c"}]],
        "generate_quality_checks[2][0]: missing key 'check_sql'",
        id="qc-third-group-missing-key",
    ),
    pytest.param(
        "generate_quality_checks",
        [[QC], None],
        "generate_quality_checks[1]: 'group' has the wrong shape: got NoneType (TypeError)",
        id="qc-second-group-null",
    ),
    pytest.param(
        "generate_quality_checks",
        [QC, QC],
        "generate_quality_checks[0]: expected JSON array, got dict",
        id="qc-flat-reply",
    ),
    pytest.param(
        "generate_quality_checks",
        [[QC], "abc"],
        "generate_quality_checks[1]: expected JSON array, got str",
        id="qc-text-for-a-group",
    ),
    pytest.param(
        "summarize",
        {**SUMMARY, "confirmed_expectations": None, "data_quality_concerns": None},
        "summarize: 'confirmed_expectations' has the wrong shape: got NoneType (TypeError)",
        id="summarize-two-faults-the-first-is-named",
    ),
]


@pytest.mark.parametrize("b", BUILDERS, ids=_id)
def test_a_reply_missing_its_first_and_last_keys_names_the_first(b: Builder) -> None:
    """The fields are read in the order the result type declares them, so the first fault a reply
    has is the one named; reordering a constructor's keyword arguments changes what an operator
    is told."""
    keys = list(b.base)
    reply = b.wrap({k: v for k, v in b.base.items() if k not in (keys[0], keys[-1])})
    with pytest.raises(LLMParseError) as refusal:
        b.call(_client(json.dumps(reply)))
    assert str(refusal.value) == f"{b.prefix}: missing key {keys[0]!r}"


#: A reply of the wrong kind at the top: a list builder given an object or a text, an object builder
#: given a list or a text. The refusals are older than this change; held here because the grid
#: always sends the right kind at the top, and one of them (the baseline's) was sent by nothing.
TOP_LEVEL = [
    pytest.param(b, bad, f"{b.name}: expected JSON {kind}, got {got}", id=f"{b.name}-{got}")
    for b in BUILDERS
    for kind, bads in (("array", ({"a": 1}, "text")) if b.extras else ("object", ([1], "text")),)
    for bad in bads
    for got in (type(bad).__name__,)
]


@pytest.mark.parametrize("b, bad, message", TOP_LEVEL)
def test_a_reply_of_the_wrong_kind_at_the_top_is_refused_with_the_part_named(
    b: Builder, bad: Any, message: str
) -> None:
    with pytest.raises(LLMParseError) as refusal:
        b.call(_client(json.dumps(bad)))
    assert type(refusal.value) is LLMParseError
    assert str(refusal.value) == message


@pytest.mark.parametrize("name, reply, message", MESSAGES)
def test_the_error_names_the_part_the_field_and_the_class_it_found(
    name: str, reply: Any, message: str
) -> None:
    with pytest.raises(LLMParseError) as refusal:
        BY_NAME[name].call(_client(json.dumps(reply)))
    assert type(refusal.value) is LLMParseError
    assert str(refusal.value) == message


@pytest.mark.parametrize("name, reply, message", MESSAGES)
def test_the_cause_is_chained_where_there_is_one(name: str, reply: Any, message: str) -> None:
    with pytest.raises(LLMParseError) as refusal:
        BY_NAME[name].call(_client(json.dumps(reply)))
    cause = refusal.value.__cause__
    if "missing key" in message:
        assert type(cause) is KeyError
    elif "expected JSON" in message:
        assert cause is None
    else:
        expected = message.rsplit("(", 1)[1].rstrip(")")
        assert type(cause).__name__ == expected


def test_an_optional_key_the_reply_lacks_is_the_default_it_was() -> None:
    seen = 0
    for b in BUILDERS:
        for field, default in b.optional.items():
            reply = b.wrap({k: v for k, v in b.base.items() if k != field})
            result = b.call(_client(json.dumps(reply)))
            built = result[0] if isinstance(result, list) else result
            assert getattr(built, field) == default, (b.name, field)
            seen += 1
    assert seen == 1, "the keys a reply may lack changed: say which, here and in the builders"


def test_a_group_the_old_builder_took_as_empty_is_still_an_empty_group() -> None:
    """An empty object or an empty text iterated as nothing, and the old builder built ``[]`` from
    it. Narrowing that is a ruling the operator has not made."""
    b = BY_NAME["generate_quality_checks"]
    assert b.call(_client(json.dumps([{}, "", [], [QC]]))) == [
        [],
        [],
        [],
        [QualityCheckSpec(check_name="c", check_sql="SELECT 1", expectation="e")],
    ]


SECRET = "sk-ant-api03-Zq8Lm2Xv9Rt4Yb7Nc1Hd"


class _Leaky:
    """A value every coercion of every field refuses with a token in the exception's text, standing
    for a reply a gateway echoed a key into."""

    def __str__(self) -> str:
        raise ValueError(SECRET)

    def __iter__(self) -> Any:
        raise TypeError(SECRET)

    def __float__(self) -> float:
        raise ValueError(SECRET)


def _stub_parse(monkeypatch: pytest.MonkeyPatch, parsed: Any) -> AnthropicLLMClient:
    """The client with the parser out of the way: ``parsed`` is what the reply's JSON read as."""
    monkeypatch.setattr(da_client, "_extract_json", lambda raw: parsed)
    return _client("ignored")


_REFUSES_WITH = {"str": "ValueError", "float": "ValueError", "texts": "TypeError"}


@pytest.mark.parametrize("b", BUILDERS, ids=_id)
def test_the_message_never_carries_what_the_coercion_said(
    monkeypatch: pytest.MonkeyPatch, b: Builder
) -> None:
    """Held for every builder and every field. The chain's own text is the coercion's (here the
    token; for a JSON value it names a type or says nothing about the value, and the test after
    this one holds that no piece of a quoted token reaches the message or the chain)."""
    for field, kind in b.kinds.items():
        parsed = b.wrap({**b.base, field: _Leaky()})
        with pytest.raises(LLMParseError) as refusal:
            b.call(_stub_parse(monkeypatch, parsed))
        assert str(refusal.value) == (
            f"{b.prefix}: {field!r} has the wrong shape: got _Leaky ({_REFUSES_WITH[kind]})"
        ), field
        assert SECRET not in str(refusal.value)


#: What a reply that quotes a key can put where a list or a score belongs: the coercion refuses
#: each and says only a type or a position.
QUOTING = (SECRET, [SECRET], [[SECRET, SECRET]], {"k": SECRET}, [{"k": SECRET}])


def _everything_reachable(exc: BaseException) -> str:
    """The text and arguments of every exception reachable from ``exc`` through ``__cause__`` or
    ``__context__``, whatever ``__suppress_context__`` says: what a formatter that walks the graph
    itself (a structured-log handler, say) would print, which ``traceback`` does not."""
    seen: list[BaseException] = []
    todo: list[BaseException | None] = [exc]
    while todo:
        e = todo.pop()
        if e is None or any(e is s for s in seen):
            continue
        seen.append(e)
        todo += [e.__cause__, e.__context__]
    return "\n".join(f"{type(e).__name__}: {e} {e.args!r}" for e in seen)


def test_nothing_of_a_refused_json_value_is_printed_by_the_message_or_the_builtin_chain() -> None:
    """No six-character piece of the token appears in the message, the printed chain or anything
    reachable from the exception, so a credential cut at any point is not there either. The one
    field a quoting text can be refused
    in is ``relevance_score`` (``float("sk-...")`` quotes it, which is why ``_score`` exists); the
    rest of what a reply can get wrong is an element, a group or a key, held here too."""
    pieces = {SECRET[i : i + 6] for i in range(len(SECRET) - 5)}
    refused = 0

    def check(call: Callable[[], Any], where: object) -> None:
        nonlocal refused
        try:
            call()
        except LLMParseError as exc:
            refused += 1
            shown = "".join(traceback.format_exception(exc)) + _everything_reachable(exc)
            leaked = [p for p in pieces if p in shown]
            assert not leaked, (where, leaked)

    for b in BUILDERS:
        for field, kind in b.kinds.items():
            if kind == "str":
                continue  # str() takes any JSON value: nothing to refuse
            for bad in QUOTING:
                reply = json.dumps(b.wrap({**b.base, field: bad}))
                check(lambda b=b, reply=reply: b.call(_client(reply)), (b.name, field, bad))
        for slot, make in b.extras:
            for bad in QUOTING:
                reply = json.dumps(make(bad))
                check(lambda b=b, reply=reply: b.call(_client(reply)), (b.name, slot, bad))
    assert refused >= 40, f"the shapes stopped being refused ({refused}): nothing is exercised"


# --- the helpers alone, and the twin ------------------------------------------------------------


def _boom(cls: type[BaseException]) -> Callable[[Any], Any]:
    def make(_value: Any) -> Any:
        raise cls("detail that must not be printed: " + SECRET)

    return make


def test_the_helper_alone_refuses_the_four_classes_and_passes_everything_else_through() -> None:
    for cls in (TypeError, ValueError, RecursionError, OverflowError):
        with pytest.raises(LLMParseError) as refusal:
            _coerce_field("where", "field", _boom(cls), "v")
        assert str(refusal.value) == f"where: 'field' has the wrong shape: got str ({cls.__name__})"
        assert refusal.value.__cause__.__class__ is cls
    # Anything that is not a coercion failure is not this helper's to translate.
    for cls in (
        KeyError,
        AttributeError,
        KeyboardInterrupt,
        MemoryError,
        RuntimeError,  # the parent of RecursionError, which is translated
        IndexError,
        LookupError,
        ArithmeticError,  # the parent of OverflowError, which is translated
        ZeroDivisionError,
        OSError,
        AssertionError,
        NotImplementedError,
    ):
        with pytest.raises(cls):
            _coerce_field("where", "field", _boom(cls), "v")
    assert _coerce_field("where", "field", float, "0.5") == 0.5


def test_score_is_float_but_a_text_that_is_no_number_does_not_quote_itself() -> None:
    """``_score`` accepts and refuses exactly what ``float()`` does; the one change is the text of
    the ``ValueError``, which carries no context either, so nothing walking the exception's graph
    (not only ``traceback``, which honours ``from None``) finds the reply's text."""
    for ok in (0.5, 1, True, "0.5", " 7 ", "1e3", "nan", "inf", -0.0, 10**300):
        assert repr(_score(ok)) == repr(float(ok))
    for bad in (SECRET, "", "high", "1,5", "0x10"):
        with pytest.raises(ValueError, match="^not a number$") as refusal:
            _score(bad)
        assert refusal.value.__cause__ is None
        assert refusal.value.__context__ is None
        assert not refusal.value.__suppress_context__ or refusal.value.__context__ is None
    for bad in (None, [1], {"a": 1}):
        with pytest.raises(TypeError):
            _score(bad)
    with pytest.raises(OverflowError):
        _score(10**400)


def test_the_helpers_that_coerce_do_what_the_old_expressions_did() -> None:
    """``_texts`` is ``[str(x) for x in v]``, with nothing stripped, dropped, capped or defaulted;
    ``_object`` refuses a non-object and hands an object back as it is."""
    assert _texts("ab") == ["a", "b"]
    assert _texts({"a": 1, "b": 2}) == ["a", "b"]
    assert _texts([1, None, True, 2.5, ["x"]]) == ["1", "None", "True", "2.5", "['x']"]
    assert _texts(["", "x"]) == ["", "x"]
    assert _texts(list("abcdefghijkl")) == list("abcdefghijkl")
    assert _texts([]) == []
    assert _texts("") == []
    for bad in (None, 5, 2.5, True):
        with pytest.raises(TypeError):
            _texts(bad)
    obj = {"a": 1}
    assert _object("w", obj) is obj
    for bad in ([], None, "x", 5, [["a", 1]]):
        with pytest.raises(LLMParseError) as refusal:
            _object("where", bad)
        assert str(refusal.value) == f"where: expected JSON object, got {type(bad).__name__}"
        assert type(refusal.value) is LLMParseError


def test_the_message_is_the_intake_helpers_word_for_word() -> None:
    """The data agent ships as its own wheel and cannot import ``coerce_field``, so the rule is
    written twice; this holds the two together. The one deliberate difference is held beside it."""
    battery: list[tuple[str, str, Callable[[Any], Any], Any]] = [
        ("w", "f", float, "high"),
        ("w", "f", float, None),
        ("w", "f", float, [1]),
        ("w", "f", float, {"a": 1}),
        ("part", "known_biases", _texts, 7),
        ("part", "known_biases", _texts, None),
        ("a[3]", "name", str, "fine"),
        ("a[3]", "name", dict, "text"),
        ("a[3]", "name", dict, [["a", "b", "c"]]),
        ("x", "y", dict, 5),
        ("x", "y", dict, [["a", "b"]]),
    ]
    refused = 0
    for where, field, make, value in battery:
        try:
            intake: tuple[str, Any] = ("built", coerce_field(where, field, make, value))
        except IntakeLLMError as exc:
            intake = ("refused", str(exc))
        try:
            data: tuple[str, Any] = ("built", _coerce_field(where, field, make, value))
        except LLMParseError as exc:
            data = ("refused", str(exc))
        assert intake == data, (where, field, value)
        refused += data[0] == "refused"
    assert refused >= 8
    # The difference: float() of an integer past a float's range raises OverflowError, which no
    # intake coercion can, so only the data agent's helper translates it.
    with pytest.raises(OverflowError):
        coerce_field("w", "f", float, 10**400)
    with pytest.raises(LLMParseError):
        _coerce_field("w", "f", float, 10**400)


# --- deep values: the RecursionError that Python 3.14 raises -----------------------------------


def _unprintable_fields() -> list[Any]:
    cells = []
    for b in BUILDERS:
        for field, kind in b.kinds.items():
            if kind in ("str", "texts"):
                cells.append(pytest.param(b, field, kind == "texts", id=f"{b.name}-{field}"))
    return cells


@pytest.mark.parametrize("b, field, as_entry", _unprintable_fields())
def test_a_value_str_cannot_print_is_refused_by_every_field_that_prints_it(
    monkeypatch: pytest.MonkeyPatch, b: Builder, field: str, as_entry: bool
) -> None:
    """Every field coerced with ``str()``, directly or entry by entry, ends as the parse error with
    the ``RecursionError`` as its cause, on every interpreter."""
    value: Any = [_Unprintable()] if as_entry else _Unprintable()
    parsed = b.wrap({**b.base, field: value})
    with pytest.raises(LLMParseError) as refusal:
        b.call(_stub_parse(monkeypatch, parsed))
    assert type(refusal.value) is LLMParseError
    assert str(refusal.value).startswith(f"{b.prefix}: {field!r} has the wrong shape")
    assert str(refusal.value).endswith("(RecursionError)")
    assert isinstance(refusal.value.__cause__, RecursionError)


@needs_a_printing_limit
def test_a_text_nested_past_what_str_can_print_is_refused_by_the_live_builder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real thing, once: a value nested past the depth ``str()`` fails at here."""
    assert TOO_DEEP is not None
    b = BY_NAME["generate_baseline_query"]
    with pytest.raises(LLMParseError) as refusal:
        b.call(_stub_parse(monkeypatch, {**BASELINE, "metric_name": _deep(TOO_DEEP)}))
    assert str(refusal.value).startswith("generate_baseline_query: 'metric_name' has the wrong")
    assert isinstance(refusal.value.__cause__, RecursionError)


@pytest.mark.skipif(
    ROUTE_DEPTH is None,
    reason=f"on this interpreter json.loads first fails between {PARSING} levels and str() prints "
    "everything it reads, so a real reply never reaches str() too deep to print "
    "(_extract_json refuses it first); the unprintable-value tests hold the rest",
)
def test_a_live_reply_the_parser_reads_but_str_cannot_print_ends_as_the_parse_error() -> None:
    """Python 3.14 and later: ``json.loads`` reads nesting that ``str()`` cannot print, so the
    parsed reply is a value no coercion can take. Before the fix this was a bare ``RecursionError``
    out of the live client, on the interpreter CI runs."""
    assert ROUTE_DEPTH is not None
    deep = "[" * ROUTE_DEPTH + "]" * ROUTE_DEPTH
    reply = '{"metric_name": ' + deep + ', "sql": "SELECT 1", "measurement_unit": "count"}'
    with pytest.raises(LLMParseError) as refusal:
        BY_NAME["generate_baseline_query"].call(_client(reply))
    assert type(refusal.value) is LLMParseError
    assert isinstance(refusal.value.__cause__, RecursionError)


# --- the consumers -----------------------------------------------------------------------------


def test_the_data_agent_reports_a_wrong_shape_reply_as_a_parse_error_not_a_key_error() -> None:
    """``DataAgent.run`` names the class of what ended the graph: it said ``KeyError`` and now says
    what it is, which is the class the sweep and an operator can act on."""
    llm = AnthropicLLMClient(client=_sdk([json.dumps([{"name": "q1"}])]))
    report = DataAgent(llm).run(REQ)
    assert report.status == "EXECUTION_FAILED"
    assert report.data_quality_concerns == ["graph crashed: LLMParseError"]
    assert report.summary == "Data Agent run failed: graph crashed: LLMParseError"


def test_the_baseline_node_names_the_parse_error_in_its_caveat() -> None:
    request = REQ.model_copy(
        update={
            "baseline_metric_name": "m",
            "baseline_metric_definition": "d",
            "baseline_measurement_window": "w",
        }
    )
    llm = AnthropicLLMClient(client=_sdk([json.dumps({"metric_name": "m"})]))
    node = make_baseline_collection(llm, None)
    snapshot = node({"request": request})["baseline_snapshot"]
    assert snapshot.query_execution_status == "FAILED"
    assert snapshot.caveats == ["LLM baseline-query generation failed: LLMParseError"]


def test_the_discovery_probe_names_the_parse_error_in_the_note_of_an_unranked_inventory(
    tmp_path: Path,
) -> None:
    path = tmp_path / "probe.db"
    engine = sa.create_engine(f"sqlite:///{path}")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE claims (claim_id INTEGER PRIMARY KEY, amount REAL)"))
    engine.dispose()
    db = ReadOnlyDB(f"sqlite:///{path}")
    db.connect()
    try:
        reply = json.dumps([{"fully_qualified_name": "main.claims", "relevance_reason": "r"}])
        inventory = probe_information_schema(db, llm=_client(reply), request_context="claims")
    finally:
        db.close()
    notes = inventory.producers[0].notes or ""
    assert notes.startswith(f"{RANKING_FAILED_NOTE_PREFIX} (LLMParseError);"), notes
    assert [e.relevance_score for e in inventory.entries] == [None]


@pytest.mark.parametrize("subclass", [BedrockLLMClient, OpenCodeLLMClient])
def test_the_clients_that_inherit_the_builders_inherit_the_fix(subclass: type) -> None:
    """The Bedrock and OpenCode clients replace the transport only, so one fix covers three
    routes. A subclass that overrode a builder would have to be given the same treatment."""
    for b in BUILDERS:
        assert getattr(subclass, b.name) is getattr(AnthropicLLMClient, b.name), b.name
