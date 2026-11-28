"""The data report's integers take only what the checkpoint serializer can carry.

``DataReport`` holds three places a caller-chosen integer can sit:
``DataSourceEntry.row_count_estimate`` (a typed ``int``) and the free-form ``DataSourceEntry.extra``
and ``QualityCheck.raw_result`` (``dict[str, Any]``, which can hold an integer at any depth). The
website graph dumps the report into its checkpointed state, and LangGraph's msgpack
``JsonPlusSerializer`` carries only a 64-bit integer, so a report that validated with ``10**30`` in
any of them made ``WebsiteAgent.run`` create the host project and then raise
``TypeError: Integer exceeds 64-bit range`` (``BACKLOG.md``, *What the scaffold still gets wrong
after Larkspur point (2)*, found by Session 315, which bounded the intake report's four fields the
same way). This package cannot import the main package's constants (the standalone wheel has no
dependency on it), so it holds its own copy and this file pins both to the serializer.

Most cases go through ``DataReport.model_validate`` on a dump of a valid report, so each error is
located at the report-level path a caller sees.
"""

from __future__ import annotations

import collections
import enum
import json
from collections.abc import Iterator, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from model_project_constructor_data_agent import schemas as data_schemas
from model_project_constructor_data_agent.schemas import (
    CHECKPOINT_INT_MAX,
    CHECKPOINT_INT_MIN,
    DataReport,
    DataSourceEntry,
    DataSourceInventory,
    ProducerMetadata,
    QualityCheck,
)
from pydantic import ValidationError

from model_project_constructor.schemas.v1 import common
from tests.schemas.fixtures import FIXED_TS, make_data_report, make_data_request

ENTRY = "request.data_source_inventory.entries.0"
CHECK = "primary_queries.0.quality_checks.0"

#: The three places, as dotted paths into a report's dump. The first is a typed integer; the other
#: two are free-form and hold their integer wherever a test puts it.
ROW_COUNT = f"{ENTRY}.row_count_estimate"
EXTRA = f"{ENTRY}.extra"
RAW_RESULT = f"{CHECK}.raw_result"
FREE_FORM = [EXTRA, RAW_RESULT]

#: Past either end of the range, by one and by a great deal.
TOO_LOW = [CHECKPOINT_INT_MIN - 1, -(10**30)]
TOO_HIGH = [CHECKPOINT_INT_MAX + 1, 10**30]


def _dump() -> dict[str, Any]:
    """The dump of a valid report whose request carries a one-entry inventory."""
    inventory = DataSourceInventory(
        entries=[
            DataSourceEntry(
                name="claim_events",
                fully_qualified_name="public.claim_events",
                entity_kind="table",
                producer_id="curated_v1",
                row_count_estimate=5,
                extra={"owner": "claims"},
            )
        ],
        producers=[
            ProducerMetadata(
                producer_id="curated_v1", producer_type="curated", produced_at=FIXED_TS
            )
        ],
        created_at=FIXED_TS,
    )
    report = make_data_report(request=make_data_request(data_source_inventory=inventory))
    dumped: dict[str, Any] = report.model_dump(mode="json")
    return dumped


def _put(dump: dict[str, Any], path: str, value: Any) -> dict[str, Any]:
    """``dump`` with the value at ``path`` replaced (the path must already exist)."""
    *parents, leaf = path.split(".")
    holder: Any = dump
    for parent in parents:
        holder = holder[int(parent)] if isinstance(holder, list) else holder[parent]
    assert leaf in holder, path
    holder[leaf] = value
    return dump


def _locations(error: ValidationError) -> list[str]:
    return [".".join(str(part) for part in item["loc"]) for item in error.errors()]


def _carries(value: Any) -> bool:
    """Whether the serializer the graphs use writes ``value`` and reads back the same one."""
    serializer = JsonPlusSerializer()
    try:
        kind, data = serializer.dumps_typed(value)
    except TypeError:
        return False
    return bool(serializer.loads_typed((kind, data)) == value)


# --- the bounds ----------------------------------------------------------------------------------


def test_the_bounds_are_the_serializers_own_range() -> None:
    assert _carries(CHECKPOINT_INT_MIN)
    assert _carries(CHECKPOINT_INT_MAX)
    assert not _carries(CHECKPOINT_INT_MIN - 1)
    assert not _carries(CHECKPOINT_INT_MAX + 1)


def test_the_copy_this_package_holds_is_the_main_packages() -> None:
    """The two constants are written twice on purpose (this wheel imports nothing from the main
    package); this is what stops them drifting apart."""
    assert CHECKPOINT_INT_MIN == common.CHECKPOINT_INT_MIN
    assert CHECKPOINT_INT_MAX == common.CHECKPOINT_INT_MAX


# --- row_count_estimate --------------------------------------------------------------------------


@pytest.mark.parametrize("value", [CHECKPOINT_INT_MIN, 0, CHECKPOINT_INT_MAX, None], ids=repr)
def test_a_row_count_the_serializer_carries_is_accepted_and_the_whole_report_is_carried(
    value: int | None,
) -> None:
    report = DataReport.model_validate(_put(_dump(), ROW_COUNT, value))

    assert _carries(report.model_dump(mode="json"))


@pytest.mark.parametrize("value", TOO_LOW + TOO_HIGH, ids=repr)
def test_a_row_count_the_serializer_cannot_carry_is_refused_at_validation(value: int) -> None:
    with pytest.raises(ValidationError) as caught:
        DataReport.model_validate(_put(_dump(), ROW_COUNT, value))

    assert _locations(caught.value) == [ROW_COUNT]


def test_a_report_file_with_a_huge_row_count_is_refused_when_it_is_read() -> None:
    """A report file is read with ``model_validate_json``, as the website command reads one."""
    text = json.dumps(_put(_dump(), ROW_COUNT, 10**30))

    assert str(10**30) in text
    with pytest.raises(ValidationError):
        DataReport.model_validate_json(text)


def test_a_digit_string_that_means_a_huge_row_count_is_refused_too() -> None:
    """Pydantic reads the string ``"1000...0"`` as the integer ``10**30`` and the bound must apply
    after that. (A float ``1e30`` never gets this far: pydantic refuses it for any ``int``.)"""
    with pytest.raises(ValidationError):
        DataReport.model_validate(_put(_dump(), ROW_COUNT, str(10**30)))


#: What pydantic's lax ``int`` coerces and what it refuses: the bound changes neither. A later edit
#: that adds ``strict=True`` or narrows the coercion here fails these instead of passing unseen.
#: Only what holds across the declared range ``pydantic>=2.6`` is listed: 2.6 refuses a string with
#: spaces around its digits, and 2.7 and later read it (found by Session 316's review).
COERCED = [("9", 9), (9.0, 9), (True, 1), (False, 0)]
REFUSED = [9.5, "nine", [], {}]


@pytest.mark.parametrize(("given", "stored"), COERCED, ids=repr)
def test_a_value_pydantic_coerces_to_an_integer_still_is(given: Any, stored: int) -> None:
    report = DataReport.model_validate(_put(_dump(), ROW_COUNT, given))

    entry = report.request.data_source_inventory.entries[0]  # type: ignore[union-attr]
    assert entry.row_count_estimate == stored


@pytest.mark.parametrize("given", REFUSED, ids=repr)
def test_a_value_pydantic_refuses_for_an_integer_still_is(given: Any) -> None:
    with pytest.raises(ValidationError):
        DataReport.model_validate(_put(_dump(), ROW_COUNT, given))


# --- the free-form dicts -------------------------------------------------------------------------

#: Where in a free-form dict the integer sits. Each is a shape a producer can build: a database's
#: row (``raw_result`` holds ``rows[:5]``, each a dict), a list, a tuple, a set, nesting.
WHERE = {
    "top level": lambda n: {"count": n},
    "in a list": lambda n: {"counts": [1, 2, n]},
    "in a dict in a list": lambda n: {"sample_rows": [{"a": 1}, {"b": n}]},
    "in a list in a dict in a dict": lambda n: {"a": {"b": {"c": [0, [n]]}}},
    "in a tuple": lambda n: {"pair": (1, n)},
    "in a set": lambda n: {"seen": {n}},
    "in a frozenset": lambda n: {"seen": frozenset({n})},
}


@pytest.mark.parametrize("where", WHERE)
@pytest.mark.parametrize("path", FREE_FORM)
@pytest.mark.parametrize("value", TOO_LOW + TOO_HIGH, ids=repr)
def test_an_integer_the_serializer_cannot_carry_is_refused_anywhere_in_a_free_form_dict(
    path: str, where: str, value: int
) -> None:
    with pytest.raises(ValidationError) as caught:
        DataReport.model_validate(_put(_dump(), path, WHERE[where](value)))

    assert _locations(caught.value) == [path]


@pytest.mark.parametrize("where", WHERE)
@pytest.mark.parametrize("path", FREE_FORM)
@pytest.mark.parametrize("value", [CHECKPOINT_INT_MIN, -1, 0, CHECKPOINT_INT_MAX], ids=repr)
def test_an_integer_the_serializer_carries_is_accepted_anywhere_in_a_free_form_dict(
    path: str, where: str, value: int
) -> None:
    free_form = WHERE[where](value)
    report = DataReport.model_validate(_put(_dump(), path, free_form))

    assert _carries(report.model_dump(mode="json"))


@pytest.mark.parametrize("path", FREE_FORM)
def test_a_report_file_with_a_huge_integer_in_a_free_form_dict_is_refused_when_it_is_read(
    path: str,
) -> None:
    text = json.dumps(_put(_dump(), path, {"rows": [{"n": 10**30}]}))

    assert str(10**30) in text
    with pytest.raises(ValidationError):
        DataReport.model_validate_json(text)


#: Values that are not integers the serializer would refuse, however large they look. The check
#: reads integers only: a digit string, a float and a boolean pass untouched and stay as they were.
NOT_INTEGERS = [str(10**30), 1e30, float("inf"), True, False, None, "text", 3.5, [], {}]


@pytest.mark.parametrize("path", FREE_FORM)
@pytest.mark.parametrize("value", NOT_INTEGERS, ids=repr)
def test_a_value_that_is_not_an_integer_is_left_alone(path: str, value: Any) -> None:
    given = {"v": value, "nested": [value, {"k": value}]}
    holder = _put(_dump(), path, given)
    report = DataReport.model_validate(holder)

    stored = (
        report.request.data_source_inventory.entries[0].extra  # type: ignore[union-attr]
        if path == EXTRA
        else report.primary_queries[0].quality_checks[0].raw_result
    )
    assert stored == given


@pytest.mark.parametrize("path", FREE_FORM)
def test_the_dict_a_producer_gave_is_stored_as_it_was_given(path: str) -> None:
    given = {"row_count": 3, "sample_rows": [{"id": 1, "name": "a"}, {"id": 2, "name": None}]}
    report = DataReport.model_validate(_put(_dump(), path, given))

    stored = (
        report.request.data_source_inventory.entries[0].extra  # type: ignore[union-attr]
        if path == EXTRA
        else report.primary_queries[0].quality_checks[0].raw_result
    )
    assert stored == given


def test_an_empty_dict_and_a_missing_raw_result_are_still_valid() -> None:
    assert (
        QualityCheck(
            check_name="c",
            check_sql="select 1",
            expectation="e",
            execution_status="NOT_EXECUTED",
            result_summary="not yet executed",
        ).raw_result
        is None
    )
    entry = DataSourceEntry(
        name="n", fully_qualified_name="s.n", entity_kind="table", producer_id="p"
    )
    assert entry.extra == {}
    assert entry.row_count_estimate is None


# --- the refusal's message -----------------------------------------------------------------------


def _refusal(path: str, free_form: dict[str, Any]) -> str:
    with pytest.raises(ValidationError) as caught:
        DataReport.model_validate(_put(_dump(), path, free_form))
    (item,) = caught.value.errors()
    return str(item["msg"])


@pytest.mark.parametrize("path", FREE_FORM)
def test_the_message_names_where_in_the_dict_the_integer_is(path: str) -> None:
    message = _refusal(path, {"sample_rows": [{"id": 1}, {"total": 10**30}]})

    assert "sample_rows" in message
    assert "[1]" in message
    assert "total" in message


@pytest.mark.parametrize("path", FREE_FORM)
def test_the_message_does_not_print_the_integer_and_survives_one_python_cannot_print(
    path: str,
) -> None:
    """``str`` of an integer past 4,300 digits raises ``ValueError`` in CPython, so a message that
    interpolated the value would replace the refusal with a different error. This one is ten
    thousand digits long and the message names how many bits it has, not its digits."""
    huge = 10**10_000
    message = _refusal(path, {"n": huge})

    assert "bits" in message
    assert "0000000000" not in message


@pytest.mark.parametrize("path", FREE_FORM)
def test_the_first_integer_in_reading_order_is_the_one_named(path: str) -> None:
    message = _refusal(path, {"first": [10**30], "second": 10**31})

    assert "first" in message
    assert "second" not in message


class _Wide(int):
    """An ``int`` subclass, as a driver or a caller can hand over."""


class _Size(enum.IntEnum):
    HUGE = 10**30


@pytest.mark.parametrize("path", FREE_FORM)
@pytest.mark.parametrize("value", [_Wide(10**30), _Size.HUGE], ids=["subclass", "IntEnum"])
def test_an_integer_subclass_is_read_as_an_integer(path: str, value: int) -> None:
    """Pydantic dumps an ``int`` subclass as the plain integer it holds, so one holding ``10**30``
    reaches the serializer as ``10**30``: the check reads ``isinstance``, not ``type``."""
    with pytest.raises(ValidationError) as caught:
        DataReport.model_validate(_put(_dump(), path, {"n": [value]}))

    assert _locations(caught.value) == [path]


@pytest.mark.parametrize("path", FREE_FORM)
def test_a_long_key_is_cut_short_in_the_path(path: str) -> None:
    """The path is a hint for the operator, not a copy of the data: a key of ten thousand
    characters (a database can name a column anything) is shown as the first thirty-seven
    characters of its ``repr`` and three dots."""
    message = _refusal(path, {"k" * 10_000: 10**30})

    assert "[" + repr("k" * 10_000)[:37] + "...]" in message
    assert len(message) < 300


@pytest.mark.parametrize("path", FREE_FORM)
def test_a_key_exactly_as_wide_as_the_limit_is_shown_whole_and_one_wider_is_cut(path: str) -> None:
    """The repr of a ``k`` * 38 is 40 characters including its quotes, the limit."""
    assert f"integer at ['{'k' * 38}'] has" in _refusal(path, {"k" * 38: 10**30})
    assert f"integer at ['{'k' * 36}...] has" in _refusal(path, {"k" * 39: 10**30})


@pytest.mark.parametrize("path", FREE_FORM)
@pytest.mark.parametrize("error", [RuntimeError, ValueError, TypeError, KeyError, OSError])
def test_a_key_whose_repr_raises_does_not_replace_the_refusal(
    path: str, error: type[Exception]
) -> None:
    class Unprintable:
        def __repr__(self) -> str:
            raise error("no repr")

    message = _refusal(path, {"n": {Unprintable(): 10**30}})

    assert "<unprintable key>" in message


def test_called_on_a_bare_integer_it_names_the_top_level() -> None:
    """The field types it guards are dicts, but the function reads any value, so a bare ``Any``
    field could carry it too."""
    with pytest.raises(ValueError, match="integer at the top level has 100 bits"):
        data_schemas.refuse_wide_integers(10**30)  # type: ignore[arg-type]
    assert data_schemas.refuse_wide_integers(5) == 5  # type: ignore[arg-type]


#: What a database row or a JSON file puts beside an integer: text, null, a float, a boolean, bytes,
#: a decimal, a date. The walk must go on past each of them.
SIBLINGS = ["x", None, 1.5, True, b"b", Decimal("1"), date(2026, 1, 1)]
SIBLING_IDS = ["str", "None", "float", "bool", "bytes", "Decimal", "date"]


@pytest.mark.parametrize("path", FREE_FORM)
@pytest.mark.parametrize("sibling", SIBLINGS, ids=SIBLING_IDS)
@pytest.mark.parametrize(
    "shape",
    [
        lambda s: {"name": s, "n": 10**30},
        lambda s: {"rows": [{"name": s, "n": 10**30}]},
        lambda s: {"rows": [s, 10**30]},
        lambda s: {"rows": [(s, 10**30)]},
    ],
    ids=["flat row", "row in a list", "list beside a scalar", "tuple beside a scalar"],
)
def test_a_wide_integer_after_a_scalar_is_found(path: str, sibling: Any, shape: Any) -> None:
    """A real row is ``{"name": "x", "n": ...}``: a walk that stopped at the first scalar would
    switch the check off for it."""
    with pytest.raises(ValidationError) as caught:
        DataReport.model_validate(_put(_dump(), path, shape(sibling)))

    assert _locations(caught.value) == [path]


def _shared(kind: str) -> Any:
    return {
        "list": [1, 2],
        "tuple": (1, 2),
        "dict": {"a": 1},
        "set": {1, 2},
        "frozenset": frozenset({1, 2}),
    }[kind]


@pytest.mark.parametrize("path", FREE_FORM)
@pytest.mark.parametrize("kind", ["list", "tuple", "dict", "set", "frozenset"])
def test_a_wide_integer_after_a_container_that_appears_twice_is_found(path: str, kind: str) -> None:
    """The second sight of a container is skipped, not the walk: a ``return`` would stop it."""
    shared = _shared(kind)
    with pytest.raises(ValidationError) as caught:
        DataReport.model_validate(
            _put(_dump(), path, {"a": shared, "b": shared, "c": [shared, 10**30]})
        )

    assert _locations(caught.value) == [path]


@pytest.mark.parametrize("path", FREE_FORM)
@pytest.mark.parametrize("kind", ["list", "tuple"])
def test_a_diamond_of_lists_or_tuples_is_read_once_too(path: str, kind: str) -> None:
    """The guard is on every container, not only on dicts (a regression here does not fail: it
    runs for ``2**30`` paths)."""
    node: Any = [1] if kind == "list" else (1,)
    for _ in range(30):
        node = [node, node] if kind == "list" else (node, node)

    DataReport.model_validate(_put(_dump(), path, {"d": node}))


@pytest.mark.parametrize("path", FREE_FORM)
def test_a_cycle_through_lists_alone_does_not_hang(path: str) -> None:
    ring: list[Any] = [1]
    ring.append(ring)
    ring.append([ring, 2])

    DataReport.model_validate(_put(_dump(), path, {"ring": ring}))


class _Fresh(Mapping[Any, Any]):
    """A mapping that builds each value afresh on every read, so nothing keeps one alive for the
    walk: CPython can then hand the address of a container it has finished with to a later one."""

    def __init__(self, size: int, wide_at: int | None) -> None:
        self._size = size
        self._wide_at = wide_at

    def __iter__(self) -> Iterator[int]:
        return iter(range(self._size))

    def __len__(self) -> int:
        return self._size

    def __getitem__(self, key: int) -> list[int]:
        return [10**30] if key == self._wide_at else [key]


def test_a_container_built_afresh_is_not_skipped_because_an_address_was_reused() -> None:
    """Session 316's review (differential lane): the walk used to remember each container by
    ``id`` and let it be freed, so a later one at the same address was skipped as already read and
    its wide integer passed (200 of 200 trials). It now keeps every container it has read."""
    for _ in range(20):
        crowd = {f"m{i}": _Fresh(30, 17 if i == 39 else None) for i in range(40)}
        with pytest.raises(ValueError, match=r"integer at \['m39'\]\[17\]\[0\] has 100 bits"):
            data_schemas.refuse_wide_integers(crowd)


def _message(free_form: Any) -> str:
    with pytest.raises(ValueError) as caught:
        data_schemas.refuse_wide_integers(free_form)
    return str(caught.value)


def test_the_whole_message_is_pinned() -> None:
    """The path outermost first with a key as its ``repr`` and an index bare, the bit count, and
    the range: each a part a mutant could drop, reverse or swap."""
    assert _message({"sample_rows": [{"id": 1}, {"total": 10**30}]}) == (
        "integer at ['sample_rows'][1]['total'] has 100 bits, outside the range the checkpoint "
        "serializer carries (-9223372036854775808 to 18446744073709551615)"
    )
    assert _message({"v": [1, 10**30, 10**31]}).startswith("integer at ['v'][1] has 100 bits")


def test_a_list_of_wide_integers_names_the_first() -> None:
    assert _message({"v": [10**30, 10**31, 10**32]}).startswith("integer at ['v'][0] ")
    assert _message({"v": [[1], [10**30], [10**31]]}).startswith("integer at ['v'][1][0] ")


# --- hostile shapes ------------------------------------------------------------------------------


@pytest.mark.parametrize("path", FREE_FORM)
def test_a_very_deep_dict_is_read_without_exhausting_the_stack(path: str) -> None:
    """A recursive walk dies with ``RecursionError`` around a thousand levels; this one is an
    explicit stack. Nested lists, with the integer at the bottom."""
    deep: Any = [10**30]
    for _ in range(50_000):
        deep = [deep]

    with pytest.raises(ValidationError) as caught:
        DataReport.model_validate(_put(_dump(), path, {"deep": deep}))

    assert _locations(caught.value) == [path]


@pytest.mark.parametrize("path", FREE_FORM)
def test_a_self_referencing_dict_does_not_hang_or_overflow(path: str) -> None:
    """A cycle cannot be written as JSON, so it fails where it always did (the dump). The check
    must not be what hangs on it."""
    cycle: dict[str, Any] = {"n": 1}
    cycle["me"] = cycle
    cycle["list"] = [cycle]

    holder = _put(_dump(), path, cycle)
    DataReport.model_validate(holder)


@pytest.mark.parametrize("path", FREE_FORM)
def test_a_shared_subtree_is_read_once_so_a_diamond_cannot_blow_up(path: str) -> None:
    """Thirty levels, each holding the level below twice: 2**30 paths, 31 distinct containers."""
    node: Any = {"leaf": 1}
    for _ in range(30):
        node = {"a": node, "b": node}

    DataReport.model_validate(_put(_dump(), path, node))


@pytest.mark.parametrize("path", FREE_FORM)
def test_a_value_of_a_type_the_check_does_not_know_is_not_its_business(path: str) -> None:
    """Bytes, decimals, dates: how those dump is another question (``BACKLOG.md``, *``run``
    crashes at the very end if a database check returns binary data*). The check only reads
    integers and the containers that hold them, so it neither refuses nor changes them."""
    from datetime import date
    from decimal import Decimal

    given = {"b": b"\xff", "d": Decimal("1e30"), "when": date(2026, 1, 1), "big": Decimal(10**30)}
    holder = _put(_dump(), path, given)
    DataReport.model_validate(holder)


# --- a direct construction ----------------------------------------------------------------------


def test_a_quality_check_built_directly_is_refused_too() -> None:
    """The data agent's ``execute_qc`` builds ``QualityCheck`` from a database's rows, not from a
    dump, so the refusal must be on the model and not on the report's parse."""
    with pytest.raises(ValidationError) as caught:
        QualityCheck(
            check_name="c",
            check_sql="select 1",
            expectation="e",
            execution_status="PASSED",
            result_summary="1 row(s) returned",
            raw_result={"row_count": 1, "sample_rows": [{"x": 10**30}]},
        )

    assert _locations(caught.value) == ["raw_result"]


def test_a_data_source_entry_built_directly_is_refused_too() -> None:
    for field in ("row_count_estimate", "extra"):
        value: Any = 10**30 if field == "row_count_estimate" else {"n": 10**30}
        with pytest.raises(ValidationError) as caught:
            DataSourceEntry(
                name="n",
                fully_qualified_name="s.n",
                entity_kind="table",
                producer_id="p",
                **{field: value},
            )

        assert _locations(caught.value) == [field]


# --- dict keys, for a graph that stores a dict exactly as it was given ---------------------------
#
# The intake graph's state keeps the dicts a model's reply made (``dict(...)`` of whatever JSON
# gave), so the serializer sees every key itself. The data report is stored as a JSON-mode dump,
# which turns keys into text, so it does not need keys read and the option defaults to off. The
# review of Session 317's change found the live route: a reply with a list of pairs where an object
# belongs becomes a dict with an integer key.

KEY_REFUSED = [
    pytest.param(10**30, id="10**30"),
    pytest.param(-(10**30), id="-10**30"),
    pytest.param(CHECKPOINT_INT_MAX + 1, id="2**64"),
    pytest.param(CHECKPOINT_INT_MIN - 1, id="-2**63-1"),
    pytest.param(10**5000, id="10**5000"),
]
KEY_ACCEPTED = [
    pytest.param(CHECKPOINT_INT_MIN, id="-2**63"),
    pytest.param(CHECKPOINT_INT_MAX, id="2**64-1"),
]
#: The same key at the top, below a dict, below a list of dicts, below a tuple of them.
KEY_SHAPES = [
    pytest.param(lambda k: {k: 1}, "integer at [<key>] has ", id="top"),
    pytest.param(lambda k: {"a": {k: 1}}, "integer at ['a'][<key>] has ", id="nested"),
    pytest.param(
        lambda k: {"a": [{"b": {k: 1}}]}, "integer at ['a'][0]['b'][<key>] has ", id="deep"
    ),
    pytest.param(lambda k: {"a": ({k: 1},)}, "integer at ['a'][0][<key>] has ", id="in-a-tuple"),
]


def _packs(value: Any) -> bool:
    """Whether the serializer the graphs use writes ``value`` at all (a tuple comes back a list, so
    ``_carries`` would call a tuple lost)."""
    try:
        JsonPlusSerializer().dumps_typed(value)
    except TypeError:
        return False
    return True


def _keys_message(value: Any) -> str:
    with pytest.raises(ValueError) as caught:
        data_schemas.refuse_wide_integers(value, include_keys=True)
    return str(caught.value)


@pytest.mark.parametrize("shape, where", KEY_SHAPES)
@pytest.mark.parametrize("key", KEY_REFUSED)
def test_with_keys_read_a_wide_integer_key_is_refused_where_the_serializer_refuses_it(
    key: int, shape: Any, where: str
) -> None:
    value = shape(key)
    assert not _packs(value), "the premise: the serializer refuses this dict"
    message = _keys_message(value)
    assert message.startswith(where)
    assert "outside the range the checkpoint serializer carries" in message
    if key.bit_length() < 10_000:
        assert str(abs(key)) not in message


@pytest.mark.parametrize("shape, where", KEY_SHAPES)
@pytest.mark.parametrize("key", KEY_ACCEPTED)
def test_with_keys_read_the_edge_keys_are_accepted_and_the_dict_comes_back_as_it_came(
    key: int, shape: Any, where: str
) -> None:
    value = shape(key)
    assert _packs(value)
    assert data_schemas.refuse_wide_integers(value, include_keys=True) is value


@pytest.mark.parametrize(
    "value",
    [
        pytest.param({(1, 10**30): 1}, id="tuple key"),
        pytest.param({(1, (2, 10**30)): 1}, id="nested tuple key"),
        pytest.param({"a": {(10**30,): [1]}}, id="tuple key below a dict"),
    ],
)
def test_with_keys_read_a_tuple_key_is_read_like_a_container(value: Any) -> None:
    assert not _packs(value)
    assert "<key>" in _keys_message(value)


@pytest.mark.parametrize("kind", [collections.OrderedDict, collections.defaultdict])
def test_with_keys_read_a_dict_subclass_has_its_keys_read_too(kind: Any) -> None:
    """The walk reads the values of any ``Mapping``; its keys must be read the same way."""
    value = kind()
    value[10**30] = 1
    assert not _packs(value)
    assert _keys_message({"a": value}).startswith("integer at ['a'][<key>] has 100 bits")


def test_with_keys_read_a_tuple_key_without_a_wide_integer_is_left_alone() -> None:
    value = {(1, 2): 1, ("a", None, True): 2, 5: 3, None: 4, 1.5: 5, "s": 6}
    assert _carries(value)
    assert data_schemas.refuse_wide_integers(value, include_keys=True) is value


def test_a_key_is_shown_as_a_marker_and_never_as_its_text() -> None:
    assert _keys_message({10**30: 1}) == (
        "integer at [<key>] has 100 bits, outside the range the checkpoint serializer carries "
        "(-9223372036854775808 to 18446744073709551615)"
    )
    # Nor does the path of a wide *value* print a wide key that was read first: the key refuses.
    assert _keys_message({"m": {10**30: 10**31}}).startswith("integer at ['m'][<key>] has 100 bits")


def test_a_key_is_read_before_its_value_and_after_the_entries_before_it() -> None:
    assert _keys_message({10**30: 10**31}).startswith("integer at [<key>] ")
    assert _keys_message({"a": 10**30, 10**31: 1}).startswith("integer at ['a'] ")
    assert _keys_message({1: 1, 10**30: 10**31}).startswith("integer at [<key>] ")


@pytest.mark.parametrize(
    "value",
    [
        {"sample_rows": [{"id": 1}, {"total": 10**30}]},
        {"v": [1, 10**30, 10**31]},
        {"first": [10**30], "second": 10**31},
    ],
)
def test_reading_keys_does_not_change_what_a_wide_value_is_called(value: Any) -> None:
    assert _keys_message(value) == _message(value)


def test_by_default_a_dict_key_is_left_alone() -> None:
    """The data report's two free-form dicts are stored as a JSON-mode dump, which turns a nested
    key into text, and the serializer carries what is stored: reading keys there would refuse what
    works. (A top-level key of those dicts is already refused by pydantic as not a string.)"""
    value = {"a": {10**30: 1}}
    assert data_schemas.refuse_wide_integers(value) is value

    entry = DataSourceEntry(
        name="n", fully_qualified_name="s.n", entity_kind="table", producer_id="p", extra=value
    )
    assert _carries(entry.model_dump(mode="json"))


def test_the_option_is_keyword_only() -> None:
    with pytest.raises(TypeError):
        data_schemas.refuse_wide_integers({"a": 1}, True)  # type: ignore[misc]
