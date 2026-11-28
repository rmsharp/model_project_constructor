"""The intake report's integers take only what the checkpoint serializer can carry.

``IntakeReport`` has four ``int`` fields. Pydantic's ``int`` has no limit, and the graphs'
checkpoint serializer (LangGraph's msgpack ``JsonPlusSerializer``) carries only a 64-bit integer,
so a report that validated with ``payback_months = 10**30`` made the website graph raise
``TypeError: Integer exceeds 64-bit range`` at its first checkpoint, after the host project had
been created (``BACKLOG.md``, *What the scaffold still gets wrong after Larkspur point (2)*,
Session 312's finding). The schema now holds the serializer's own range. The first test checks the
bounds against the serializer's edges, so a library that changes its range turns this file red
instead of the pipeline.

Most cases go through ``IntakeReport.model_validate`` on a dump of a valid report, so each error is
located at the report-level path the website agent's failure reason names.
"""

from __future__ import annotations

import json
import typing
from collections.abc import Iterator
from typing import Any

import pytest
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from model_project_constructor_data_agent.schemas import refuse_wide_integers
from pydantic import AfterValidator, BaseModel, JsonValue, ValidationError

from model_project_constructor.schemas import v1 as schemas
from model_project_constructor.schemas.v1 import IntakeReport
from model_project_constructor.schemas.v1.common import CHECKPOINT_INT_MAX, CHECKPOINT_INT_MIN
from tests.schemas.fixtures import make_intake_report, make_value_measurement_plan

#: The report's four integers, as dotted paths into its dump.
PATHS = [
    "estimated_value.payback_months",
    "value_measurement_plan.evaluation_horizon_months",
    "questions_asked",
    "revision_cycles",
]

#: The same four, as the schema that owns each field names it, for the census below.
PATHS_BY_OWNER = [
    "EstimatedValue.payback_months",
    "ValueMeasurementPlan.evaluation_horizon_months",
    "IntakeReport.questions_asked",
    "IntakeReport.revision_cycles",
]

#: The fifth integer any exported schema has, in the data report. ``DataSourceEntry`` is defined in
#: the data-agent package (``packages/data-agent``), which cannot import this package's constants
#: and holds its own copy of the bound; ``tests/data_agent_package/test_checkpoint_int.py`` tests
#: that package's three places (this one and the two free-form dicts) and pins the copy to this one.
DATA_REPORT_PATHS_BY_OWNER = ["DataSourceEntry.row_count_estimate"]

#: Past either end of the range, by one and by a great deal.
TOO_LOW = [CHECKPOINT_INT_MIN - 1, -(10**30)]
TOO_HIGH = [CHECKPOINT_INT_MAX + 1, 10**30]


def _dump_with(path: str, value: Any) -> dict[str, Any]:
    """The dump of a valid report, with the integer at ``path`` replaced by ``value``."""
    report = make_intake_report(value_measurement_plan=make_value_measurement_plan())
    dump: dict[str, Any] = report.model_dump(mode="json")
    *parents, leaf = path.split(".")
    holder = dump
    for parent in parents:
        holder = holder[parent]
    assert leaf in holder, path
    holder[leaf] = value
    return dump


def _carries(value: Any) -> bool:
    """Whether the serializer the graphs use writes ``value`` and reads back the same one."""
    serializer = JsonPlusSerializer()
    try:
        kind, data = serializer.dumps_typed(value)
    except TypeError:
        return False
    return bool(serializer.loads_typed((kind, data)) == value)


def test_the_bounds_are_the_serializers_own_range() -> None:
    assert _carries(CHECKPOINT_INT_MIN)
    assert _carries(CHECKPOINT_INT_MAX)
    assert not _carries(CHECKPOINT_INT_MIN - 1)
    assert not _carries(CHECKPOINT_INT_MAX + 1)


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("value", [CHECKPOINT_INT_MIN, 0, CHECKPOINT_INT_MAX], ids=repr)
def test_a_value_the_serializer_carries_is_accepted_and_the_whole_report_is_carried(
    path: str, value: int
) -> None:
    dump = _dump_with(path, value)
    report = IntakeReport.model_validate(dump)

    assert _carries(report.model_dump(mode="json"))


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("value", TOO_LOW + TOO_HIGH, ids=repr)
def test_a_value_the_serializer_cannot_carry_is_refused_at_validation(
    path: str, value: int
) -> None:
    with pytest.raises(ValidationError) as caught:
        IntakeReport.model_validate(_dump_with(path, value))

    assert [".".join(str(part) for part in error["loc"]) for error in caught.value.errors()] == [
        path
    ]


@pytest.mark.parametrize("path", PATHS)
def test_a_report_file_with_a_huge_integer_is_refused_when_it_is_read(path: str) -> None:
    """A report file is read with ``model_validate_json``, as the website command reads one."""
    text = json.dumps(_dump_with(path, 10**30))

    assert str(10**30) in text
    with pytest.raises(ValidationError):
        IntakeReport.model_validate_json(text)


@pytest.mark.parametrize("path", PATHS)
def test_a_digit_string_that_means_a_huge_integer_is_refused_too(path: str) -> None:
    """Pydantic reads the string ``"1000...0"`` as the integer ``10**30`` and the bound must apply
    after that. (A float ``1e30`` never gets this far: pydantic refuses it for any ``int``, bound
    or not, so it would test nothing here.)"""
    with pytest.raises(ValidationError):
        IntakeReport.model_validate(_dump_with(path, str(10**30)))


def _read(dump: dict[str, Any], path: str) -> Any:
    holder: Any = dump
    for part in path.split("."):
        holder = holder[part]
    return holder


#: What pydantic's lax ``int`` coerces and what it refuses: the bound changes neither. Only what
#: holds across the declared range ``pydantic>=2.6`` is listed: 2.6 refuses a string with spaces
#: around its digits (``" 9 "``) and 2.7 and later read it, which Session 316's review found at the
#: floor, in this list as Session 315 wrote it and in its copy for the data report. A later edit
#: that adds ``strict=True`` or narrows the coercion here fails these instead of passing unseen.
COERCED = [("9", 9), (9.0, 9), (True, 1), (False, 0)]
REFUSED = [9.5, "nine", [], {}]


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize(("given", "stored"), COERCED, ids=repr)
def test_a_value_pydantic_coerces_to_an_integer_still_is(
    path: str, given: Any, stored: int
) -> None:
    report = IntakeReport.model_validate(_dump_with(path, given))

    assert _read(report.model_dump(mode="json"), path) == stored


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("given", REFUSED, ids=repr)
def test_a_value_pydantic_refuses_for_an_integer_still_is(path: str, given: Any) -> None:
    with pytest.raises(ValidationError):
        IntakeReport.model_validate(_dump_with(path, given))


#: JSON Schema keywords under which a field's integer can sit inside a container or a union.
NESTED = ("anyOf", "allOf", "oneOf", "items", "prefixItems", "additionalProperties")


def _integer_nodes(node: Any) -> list[dict[str, Any]]:
    """Every JSON Schema node under ``node`` that is an integer a producer may choose freely.

    An ``enum`` or ``const`` integer (a ``Literal[1, 2]``) is a fixed small set, so it cannot reach
    the serializer's limit and is skipped. ``$ref`` is not followed: each definition is its own
    owner in the caller's walk.
    """
    found: list[dict[str, Any]] = []
    if not isinstance(node, dict):
        return found
    if node.get("type") == "integer" and "enum" not in node and "const" not in node:
        found.append(node)
    for keyword in NESTED:
        child = node.get(keyword)
        for item in child if isinstance(child, list) else [child]:
            found.extend(_integer_nodes(item))
    return found


def test_every_integer_any_v1_schema_has_is_bounded() -> None:
    """An ``int`` field added to any schema the package exports needs the same bound.

    Every v1 schema can be dumped into a graph's state, so the census reads all of them, not only
    the intake report. It reads the JSON Schema, which carries ``minimum`` and ``maximum`` for a
    bounded integer and neither for a bare ``int``, and it looks inside lists, dicts, tuples and
    unions, so ``list[int]`` or ``dict[str, int]`` fails it as well.
    """
    both_ends = (CHECKPOINT_INT_MIN, CHECKPOINT_INT_MAX)
    bounded: set[str] = set()
    unbounded: set[str] = set()
    for name in schemas.__all__:
        model = getattr(schemas, name)
        if not (isinstance(model, type) and issubclass(model, BaseModel)):
            continue
        schema = model.model_json_schema()
        for owner, definition in {name: schema, **schema.get("$defs", {})}.items():
            for field, prop in definition.get("properties", {}).items():
                nodes = _integer_nodes(prop)
                if not nodes:
                    continue
                ends = [(node.get("minimum"), node.get("maximum")) for node in nodes]
                (bounded if all(end == both_ends for end in ends) else unbounded).add(
                    f"{owner}.{field}"
                )

    assert bounded == set(PATHS_BY_OWNER) | set(DATA_REPORT_PATHS_BY_OWNER)
    assert unbounded == set()


def _parts(annotation: Any) -> Iterator[Any]:
    """``annotation`` and everything nested in it: type arguments and ``Annotated`` metadata."""
    yield annotation
    for argument in typing.get_args(annotation):
        yield from _parts(argument)


def _exported_models() -> list[type[BaseModel]]:
    """Every model an exported schema is, or holds, at any depth, once each."""
    found: dict[str, type[BaseModel]] = {}
    pending = [getattr(schemas, name) for name in schemas.__all__]
    while pending:
        model = pending.pop()
        if not (isinstance(model, type) and issubclass(model, BaseModel)):
            continue
        if f"{model.__module__}.{model.__qualname__}" in found:
            continue
        found[f"{model.__module__}.{model.__qualname__}"] = model
        for field in model.model_fields.values():
            pending.extend(_parts(field.annotation))
    return sorted(found.values(), key=lambda model: model.__qualname__)


#: Free-form fields that do not refuse a wide integer, and why none needs to. The test below fails
#: when an entry here is made to refuse one, or stops being free-form (delete it), as well as when
#: a free-form field is neither listed nor checked.
#:
#: ``GovernanceManifest.model_registry_entry`` is the website agent's own output: the agent builds
#: it after the graph has finished (``agents/website/nodes.py``, ``build_repo_project_result``) from
#: text, booleans and a list of text taken from the intake report
#: (``build_model_registry_entry``), so no integer reaches it and it is in no checkpointed state.
#: Measured in Session 316.
EXEMPT_FREE_FORM = {"GovernanceManifest.model_registry_entry"}


def _is_free_form(annotation: Any) -> bool:
    """Whether a field typed ``annotation`` can hold an integer the JSON Schema does not show:
    ``Any``, ``object`` or pydantic's ``JsonValue`` anywhere in the type."""
    return any(part is Any or part is object or part is JsonValue for part in _parts(annotation))


@pytest.mark.parametrize(
    ("annotation", "free_form"),
    [
        (dict[str, Any], True),
        (dict[str, Any] | None, True),
        (list[dict[str, Any]], True),
        (Any, True),
        (object, True),
        (JsonValue, True),
        (dict[str, JsonValue] | None, True),
        (int, False),
        (str | None, False),
        (list[str], False),
        (dict[str, list[int]], False),
    ],
    ids=repr,
)
def test_what_the_free_form_census_calls_free_form(annotation: Any, free_form: bool) -> None:
    """Parts of the walker no model in the tree exercises (Session 316's mutation lane): a field
    typed ``object`` or ``JsonValue`` would pass both censuses if these did not hold."""
    assert _is_free_form(annotation) is free_form


def test_every_free_form_field_of_a_v1_schema_refuses_a_wide_integer() -> None:
    """A field typed ``Any`` (``dict[str, Any]`` and the like) holds an integer at any depth.

    The census above cannot see one: the JSON Schema says only ``"type": "object"``, with no integer
    node to read. So this one reads the annotations, of every model an exported schema holds, for
    ``Any``, ``object`` or ``JsonValue`` anywhere in the type, and requires the field to carry the
    data-agent package's ``refuse_wide_integers`` (as the ``CheckpointDict`` alias does), which is
    what keeps ``QualityCheck.raw_result`` and ``DataSourceEntry.extra`` from the crash Session 315
    filed. Its scope is the fields of ``BaseModel`` classes: a member of a stdlib dataclass or a
    ``TypedDict`` is not read, and none exists in an exported schema (measured, Session 316).
    """
    checked: set[str] = set()
    unchecked: set[str] = set()
    for model in _exported_models():
        for name, field in model.model_fields.items():
            parts = [*_parts(field.annotation), *field.metadata]
            if not _is_free_form(field.annotation):
                continue
            refuses = any(
                isinstance(part, AfterValidator) and part.func is refuse_wide_integers
                for part in parts
            )
            (checked if refuses else unchecked).add(f"{model.__qualname__}.{name}")

    assert checked == {"QualityCheck.raw_result", "DataSourceEntry.extra"}
    assert unchecked == EXEMPT_FREE_FORM
