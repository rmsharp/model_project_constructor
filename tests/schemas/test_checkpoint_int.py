"""The intake report's integers take only what the checkpoint serializer can carry.

``IntakeReport`` has four ``int`` fields. Pydantic's ``int`` has no limit, and the graphs'
checkpoint serializer (LangGraph's msgpack ``JsonPlusSerializer``) carries only a 64-bit integer,
so a report that validated with ``payback_months = 10**30`` made the website graph raise
``TypeError: Integer exceeds 64-bit range`` at its first checkpoint, after the host project had
been created (``BACKLOG.md``, *What the scaffold still gets wrong after Larkspur point (2)*,
Session 312's finding). The schema now holds the serializer's own range. The first test derives
that range from the serializer, so a library that changes it turns this file red instead of the
pipeline.

Every case goes through ``IntakeReport.model_validate`` on a dump, the route a report file or a
model's reply takes, so each error is located at the report-level path the website agent's failure
reason names.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from pydantic import BaseModel, ValidationError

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
    """The route the shipped entry points take: a report file, then ``model_validate_json``."""
    text = json.dumps(_dump_with(path, 10**30))

    assert str(10**30) in text
    with pytest.raises(ValidationError):
        IntakeReport.model_validate_json(text)


@pytest.mark.parametrize("path", PATHS)
def test_a_float_that_means_a_huge_integer_is_refused_too(path: str) -> None:
    """Pydantic reads ``1e30`` as the integer ``10**30``; the bound must apply after that."""
    with pytest.raises(ValidationError):
        IntakeReport.model_validate(_dump_with(path, 1e30))


#: Integers a v1 schema still has no bound on. ``DataSourceEntry`` is defined in the data-agent
#: package (``packages/data-agent``), which cannot import this package's constants, so bounding its
#: ``row_count_estimate`` is its own change; filed in ``BACKLOG.md`` (Session 315). Measured: a
#: ``DataReport`` carrying ``row_count_estimate = 10**30`` validates, and ``WebsiteAgent.run`` then
#: raises the same ``TypeError`` after the host project exists. The test below fails when an entry
#: here is bounded (delete it) as well as when an unbounded integer is not listed.
KNOWN_UNBOUNDED = {"DataSourceEntry.row_count_estimate"}


def test_every_integer_any_v1_schema_has_is_bounded() -> None:
    """A fifth ``int`` field added to any schema the package exports needs the same bound.

    Every v1 schema can be dumped into a graph's state, so the census reads all of them, not only
    the intake report. It reads the JSON Schema, which carries ``minimum`` and ``maximum`` for a
    bounded integer and neither for a bare ``int``.
    """
    found: dict[str, tuple[Any, Any]] = {}
    for name in schemas.__all__:
        model = getattr(schemas, name)
        if not (isinstance(model, type) and issubclass(model, BaseModel)):
            continue
        schema = model.model_json_schema()
        for owner, definition in {name: schema, **schema.get("$defs", {})}.items():
            for field, prop in definition.get("properties", {}).items():
                for branch in [prop, *prop.get("anyOf", [])]:
                    if branch.get("type") == "integer":
                        found[f"{owner}.{field}"] = (branch.get("minimum"), branch.get("maximum"))

    both_ends = (CHECKPOINT_INT_MIN, CHECKPOINT_INT_MAX)
    bounded = {path for path, ends in found.items() if ends == both_ends}
    assert bounded == set(PATHS_BY_OWNER)
    assert set(found) - bounded == KNOWN_UNBOUNDED
