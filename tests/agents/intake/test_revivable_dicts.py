"""The intake graph refuses a dict the checkpoint library would turn back into a call.

``SqliteSaver`` (the web UI's saver) writes each node's output into the checkpoint's metadata as
JSON and reads it back with ``JsonPlusSerializer``'s reviver, which acts on a dict that carries the
library's own object encoding: ``{"lc": 2, "type": "constructor", "id": [module, ..., name],
"args": [...]}`` imports the module and calls the function with the dict's own arguments, and the
``langchain-core`` reviver behind it reads an environment variable for ``{"lc": 1, "type":
"secret", ...}``, raises for ``"not_implemented"`` or a constructor it does not allow, and builds a
``langchain-core`` object for one it does. A model reply is JSON, so a revised draft can hold such
a dict in any of its three free-form fields, and every later read of the checkpoint (each page
load, each answer) runs it. Found by Session 318's review, older than it; reproduced by Session 319
through the real ``IntakeSessionStore`` with a function that only records that it ran
(``BACKLOG.md``, the first item, until it closed).

This module holds the *node-level* half of the fix: ``_store`` refuses such a dict, at any depth, so
a caller who builds the graph with their own ``SqliteSaver`` (``graph.py``'s docstring suggests it)
is covered too. The web UI's own saver is made inert as well (``tests/ui/intake/
test_saver_never_revives.py``); neither is the whole answer alone.

``_store`` does not list what the reviver acts on. It refuses the *shape* the library encodes
objects as, deliberately wider than the reviver's current conditions, and these tests hold it to
the installed reviver rather than to a table: the differential layer builds a grid of shapes, asks
the installed ``JsonPlusSerializer`` which of them it acts on (a function was called, an
environment variable was read, an error was raised, an object was built), and requires every one
of those to be refused. Where the installed library revives nothing, the tests that assume it does
skip with that reason.

Layers: the premise (what the installed reviver does); each node and each field of the reply it
stores; what is *not* refused; the walk itself (depth, cycles, shared structure); the grid against
the installed reviver; the real graph on both savers with the check on and, as the oracle, off; the
live client over a faked SDK.
"""

from __future__ import annotations

import collections
import contextlib
import copy
import dataclasses
import itertools
import json
import os
import types
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

import model_project_constructor.agents.intake.nodes as nodes_module
from model_project_constructor.agents.intake.fixture import load_fixture
from model_project_constructor.agents.intake.protocol import IntakeLLMError
from tests.agents.intake.test_checkpoint_int import (
    CASES,
    GOOD_DRAFT,
    QUESTION_REPLY,
    Run,
    _Fake,
    _live_agent,
    _run,
    _shape,
    _state,
)
from tests.agents.intake.test_checkpoint_refusals import (
    AVAILABLE_SAVERS,
    SAVERS,
    _contains,
    _graph_agent,
    _unchecked,
)

#: What a refusal says it found. The message names the node, the channel and this, and never the
#: dict's content.
SHAPE = "a dict shaped like the checkpoint library's own object encoding"

#: A function a model-written dict can name: it only records that it ran. The module path is this
#: file's, which the test run has already imported, so the reviver's ``import_module`` finds it.
CANARY_ID = ["tests", "agents", "intake", "test_revivable_dicts", "canary"]
SECRET_NAME = "MPC_REVIVAL_TEST_SECRET"
SECRET_VALUE = "a-secret-the-reviver-would-read"
CALLS: list[tuple[Any, ...]] = []


def canary(*args: Any, **kwargs: Any) -> str:
    CALLS.append((args, kwargs))
    return "REVIVED"


@pytest.fixture(autouse=True)
def _a_clean_canary(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    CALLS.clear()
    monkeypatch.setenv(SECRET_NAME, SECRET_VALUE)
    yield
    CALLS.clear()


def _acts(shape: Any) -> bool:
    """Whether the installed serializer's JSON reader does anything with ``shape`` but give back
    the dict as it was written: a function ran, an environment variable was read, an object was
    built, or it raised. This is the oracle the grid is held to; nothing here lists the triggers."""
    text = json.dumps(shape)
    previous = os.environ.get(SECRET_NAME)
    os.environ[SECRET_NAME] = SECRET_VALUE
    CALLS.clear()
    try:
        try:
            got = JsonPlusSerializer().loads(text.encode())
        except Exception:  # noqa: BLE001 - an error out of the reader is acting on it
            return True
        return bool(CALLS) or got != json.loads(text)
    finally:
        CALLS.clear()
        if previous is None:
            os.environ.pop(SECRET_NAME, None)
        else:
            os.environ[SECRET_NAME] = previous


def _constructor(**over: Any) -> dict[str, Any]:
    return {"lc": 2, "type": "constructor", "id": CANARY_ID, "args": ["x"], **over}


#: Shapes the installed reviver acts on, one per way it does: ``(id, shape)``.
POISON: list[Any] = [
    pytest.param(_constructor(), id="lc2-calls-a-function"),
    pytest.param(_constructor(kwargs={"a": 1}), id="lc2-with-kwargs"),
    pytest.param(_constructor(method="__call__"), id="lc2-with-a-method"),
    pytest.param({"lc": 1, "type": "secret", "id": [SECRET_NAME]}, id="lc1-reads-the-environment"),
    pytest.param({"lc": 1, "type": "not_implemented", "id": ["a", "b"]}, id="lc1-not-implemented"),
    pytest.param(
        {"lc": 1, "type": "constructor", "id": ["os", "system"], "kwargs": {}},
        id="lc1-constructor-it-refuses",
    ),
    pytest.param(
        {
            "lc": 1,
            "type": "constructor",
            "id": ["langchain", "schema", "messages", "AIMessage"],
            "kwargs": {"content": "x"},
        },
        id="lc1-constructor-it-builds",
    ),
    pytest.param(_constructor(lc=True, type="constructor"), id="lc-true-is-1"),
    pytest.param({"lc": True, "type": "secret", "id": [SECRET_NAME]}, id="lc-true-secret"),
    pytest.param(_constructor(lc=2.0), id="lc-2.0-is-2"),
    pytest.param({"lc": 1.0, "type": "secret", "id": [SECRET_NAME]}, id="lc-1.0-secret"),
]

#: The subset the field-by-field layers use (each of the reviver's four effects once).
CORE_POISON = [p for p in POISON if p.id in {
    "lc2-calls-a-function",
    "lc1-reads-the-environment",
    "lc1-not-implemented",
    "lc-true-secret",
}]

#: Shapes that look near and are not acted on, and which a reply may legitimately hold. A model's
#: ``model_solution`` plausibly has a ``type`` key; none of these has a numeric ``lc`` of 1 or 2
#: and a ``type`` together.
BENIGN: list[Any] = [
    pytest.param({"type": "supervised classification", "target": "recovered"}, id="a-type-key"),
    pytest.param({"lc": 3, "type": "constructor", "id": CANARY_ID}, id="lc-3"),
    pytest.param({"lc": 0, "type": "constructor", "id": CANARY_ID}, id="lc-0"),
    pytest.param({"lc": "2", "type": "constructor", "id": CANARY_ID}, id="lc-as-text"),
    pytest.param({"lc": [2], "type": "constructor", "id": CANARY_ID}, id="lc-a-list"),
    pytest.param({"lc": None, "type": "secret", "id": [SECRET_NAME]}, id="lc-none"),
    pytest.param({"lc": 2, "kind": "constructor", "id": CANARY_ID}, id="lc-2-without-type"),
    pytest.param({"LC": 2, "type": "constructor", "id": CANARY_ID}, id="a-different-key-case"),
    pytest.param({"note": '{"lc": 2, "type": "constructor", "id": ["os"]}'}, id="as-text"),
    pytest.param(["lc", 2, "type", "constructor"], id="as-list-items"),
]


def _reviver_acts_on_the_shapes() -> bool:
    return _acts(_constructor())


REVIVES = _reviver_acts_on_the_shapes()
needs_a_reviver = pytest.mark.skipif(
    not REVIVES,
    reason="the installed JsonPlusSerializer does not call a function a constructor-shaped dict "
    "(lc 2) names (a newer langgraph-checkpoint): the tests that assume it does skip",
)


def _channel(node: str, name: str) -> str:
    """The state channel a field of a node's reply is stored under (the key of its delta)."""
    if node == "plan_next_question":
        return "pending_question" if name == "question" else "believe_enough_info"
    if node == "classify_governance":
        return "governance_fields"
    if node == "draft_report":
        return "draft_fields"
    # ``revise`` stores a draft and, separately, the governance it re-derives and a cycle count.
    draft_fields = {f.name for f in dataclasses.fields(GOOD_DRAFT)}
    return "draft_fields" if name in draft_fields else "governance_fields"


# --- the premise -----------------------------------------------------------------------------


@needs_a_reviver
@pytest.mark.parametrize("shape", POISON)
def test_the_premise_the_installed_reader_acts_on_every_poison_shape(shape: Any) -> None:
    """Without this, "the node refused it" proves nothing about the hole."""
    assert _acts(shape)


def test_the_premise_the_installed_reader_leaves_the_benign_shapes_alone() -> None:
    for param in BENIGN:
        assert not _acts(param.values[0]), param.id


@needs_a_reviver
def test_the_premise_each_effect_is_the_one_it_is_named_for() -> None:
    """The oracle's four ways of acting are distinct and each really happens."""
    CALLS.clear()
    assert JsonPlusSerializer().loads(json.dumps(_constructor()).encode()) == "REVIVED"
    assert CALLS == [(("x",), {})]
    CALLS.clear()
    secret = {"lc": 1, "type": "secret", "id": [SECRET_NAME]}
    assert JsonPlusSerializer().loads(json.dumps(secret).encode()) == SECRET_VALUE
    with pytest.raises(NotImplementedError):
        JsonPlusSerializer().loads(
            json.dumps({"lc": 1, "type": "not_implemented", "id": ["a"]}).encode()
        )
    with pytest.raises(ValueError):
        JsonPlusSerializer().loads(
            json.dumps({"lc": 1, "type": "constructor", "id": ["os", "system"]}).encode()
        )


# --- layer 1: each node, each field of the reply it stores ---------------------------------------


def _refused(run: Run, reply: Any, node: str, channel: str) -> IntakeLLMError:
    with pytest.raises(IntakeLLMError) as refusal:
        run(reply)
    # The class a reply that cannot be parsed already gets, not a subclass and not the library's.
    assert type(refusal.value) is IntakeLLMError
    message = str(refusal.value)
    assert message.startswith(f"{node}: {channel} holds {SHAPE}"), message
    # Never the dict's own text: not the function it names, the variable it reads, or its value.
    for text in (SECRET_NAME, SECRET_VALUE, "test_revivable_dicts", "REVIVED", "AIMessage"):
        assert text not in message, text
    assert not CALLS
    return refusal.value


@pytest.mark.parametrize("poison", CORE_POISON)
@pytest.mark.parametrize("node, good, run, name, annotation", CASES)
def test_a_revivable_dict_in_any_field_of_a_reply_is_refused_before_it_is_stored(
    node: str, good: Any, run: Run, name: str, annotation: Any, poison: dict[str, Any]
) -> None:
    """Every field of every reply a node stores, the dict buried where a shallow check misses it
    (and, in the fields that hold text, where text belongs: a protocol client or a YAML fixture can
    put a dict there)."""
    reply = dataclasses.replace(good, **{name: _shape(annotation, copy.deepcopy(poison))})
    _refused(run, reply, node, _channel(node, name))


@pytest.mark.parametrize("poison", POISON)
def test_every_poison_shape_is_refused_in_the_draft_dicts(poison: dict[str, Any]) -> None:
    for field in ("model_solution", "estimated_value", "value_measurement_plan"):
        held = {"outer": [{"inner": copy.deepcopy(poison)}]}
        reply = dataclasses.replace(GOOD_DRAFT, **{field: held})
        _refused(
            lambda r: nodes_module.make_nodes(_Fake(draft=r))["draft_report"](_state()),
            reply,
            "draft_report",
            "draft_fields",
        )


def test_a_poison_dict_as_the_whole_field_is_refused_too() -> None:
    reply = dataclasses.replace(GOOD_DRAFT, estimated_value=_constructor())
    _refused(
        lambda r: nodes_module.make_nodes(_Fake(draft=r))["draft_report"](_state()),
        reply,
        "draft_report",
        "draft_fields",
    )


@pytest.mark.parametrize("shape", BENIGN)
@pytest.mark.parametrize("node, good, run, name, annotation", CASES)
def test_a_dict_that_only_looks_like_one_is_stored_as_it_came(
    node: str, good: Any, run: Run, name: str, annotation: Any, shape: Any
) -> None:
    """A check that refused a ``type`` key, or any ``lc``, would turn good replies into errors."""
    delta = run(dataclasses.replace(good, **{name: _shape(annotation, copy.deepcopy(shape))}))
    assert _contains(delta, shape)


def test_a_real_looking_model_solution_with_a_type_key_completes() -> None:
    reply = dataclasses.replace(
        GOOD_DRAFT, model_solution={"type": "supervised classification", "target_variable": "t"}
    )
    delta = nodes_module.make_nodes(_Fake(draft=reply))["draft_report"](_state())
    assert delta["draft_fields"]["model_solution"]["type"] == "supervised classification"


# --- layer 2: the walk -------------------------------------------------------------------------


def _holding(depth: int, leaf: Any, *, via: str = "dict") -> Any:
    value: Any = leaf
    for _ in range(depth):
        value = {"k": value} if via == "dict" else [value]
    return value


@pytest.mark.parametrize("via", ["dict", "list"])
@pytest.mark.parametrize("depth", [0, 1, 50, 200])
def test_the_walk_finds_a_poison_dict_at_any_depth_the_serializer_carries(
    depth: int, via: str
) -> None:
    with pytest.raises(IntakeLLMError) as refusal:
        nodes_module._store({"draft_fields": _holding(depth, _constructor(), via=via)}, node="n")
    assert SHAPE in str(refusal.value)


@pytest.mark.parametrize("depth", [3_000, 50_000])
def test_the_walk_is_iterative_so_nesting_past_any_stack_is_refused_not_a_crash(
    depth: int,
) -> None:
    """A fixture is YAML and can nest far past what ``json.loads`` reads. Whatever refuses it, it
    is the intake's own error, never a ``RecursionError`` out of the walk."""
    with pytest.raises(IntakeLLMError):
        nodes_module._store({"draft_fields": _holding(depth, _constructor())}, node="n")
    # The walk alone reaches the bottom of it and says why.
    with pytest.raises(ValueError, match="draft_fields holds"):
        nodes_module._refuse_revivable_dicts({"draft_fields": _holding(depth, _constructor())})


def test_the_walk_reads_tuples_ordered_dicts_and_other_mappings() -> None:
    tup = (1, ({"a": _constructor()},))
    odd = collections.OrderedDict(a=_constructor())
    proxy = types.MappingProxyType({"a": _constructor()})

    class Custom(Mapping[str, Any]):
        def __init__(self, data: dict[str, Any]) -> None:
            self._d = data

        def __getitem__(self, key: str) -> Any:
            return self._d[key]

        def __iter__(self) -> Iterator[str]:
            return iter(self._d)

        def __len__(self) -> int:
            return len(self._d)

    for held in (tup, odd, proxy, Custom({"a": _constructor()}), {"a": (_constructor(),)}):
        with pytest.raises(ValueError, match="draft_fields holds"):
            nodes_module._refuse_revivable_dicts({"draft_fields": held})


def test_the_walk_reads_the_members_of_a_set() -> None:
    """A set cannot hold a ``dict``, but it can hold a hashable mapping (a protocol client's)."""

    class Hashable(Mapping[str, Any]):
        def __init__(self, data: dict[str, Any]) -> None:
            self._d = data

        def __getitem__(self, key: str) -> Any:
            return self._d[key]

        def __iter__(self) -> Iterator[str]:
            return iter(self._d)

        def __len__(self) -> int:
            return len(self._d)

        def __hash__(self) -> int:
            return 1

    for held in (frozenset({Hashable(_constructor())}), {Hashable(_constructor())}):
        with pytest.raises(ValueError, match="draft_fields holds"):
            nodes_module._refuse_revivable_dicts({"draft_fields": held})
    nodes_module._refuse_revivable_dicts({"draft_fields": frozenset({Hashable({"a": 1})})})


def test_a_mapping_that_is_itself_the_poison_is_read() -> None:
    proxy = types.MappingProxyType(_constructor())
    with pytest.raises(ValueError, match="draft_fields holds"):
        nodes_module._refuse_revivable_dicts({"draft_fields": proxy})


def test_the_walk_reads_each_container_once_so_shared_structure_costs_nothing() -> None:
    """A diamond of 2**60 paths and a cycle: neither may make the walk run long or forever."""
    shared: Any = {"leaf": 1}
    for _ in range(60):
        shared = {"a": shared, "b": shared}
    nodes_module._refuse_revivable_dicts({"draft_fields": shared})  # returns: nothing to refuse
    poisoned: Any = {"leaf": _constructor()}
    for _ in range(60):
        poisoned = {"a": poisoned, "b": poisoned}
    with pytest.raises(ValueError, match="draft_fields holds"):
        nodes_module._refuse_revivable_dicts({"draft_fields": poisoned})
    cycle: list[Any] = []
    cycle.append(cycle)
    cycle.append({"x": _constructor()})
    with pytest.raises(ValueError, match="draft_fields holds"):
        nodes_module._refuse_revivable_dicts({"draft_fields": cycle})
    loop: list[Any] = []
    loop.append(loop)
    nodes_module._refuse_revivable_dicts({"draft_fields": loop})  # no poison, and it ends


def test_a_cycle_with_no_poison_is_still_refused_by_the_serializer_not_looped_on() -> None:
    loop: list[Any] = []
    loop.append(loop)
    with pytest.raises(IntakeLLMError):
        nodes_module._store({"draft_fields": loop}, node="n")


def test_what_is_not_a_container_is_left_alone_and_the_delta_comes_back_unchanged() -> None:
    delta = {"draft_fields": {"a": "text", "b": 1, "c": 1.5, "d": None, "e": True, "f": b"x"}}
    assert nodes_module._store(delta, node="n") is delta


def test_the_message_names_the_channel_of_the_delta_that_holds_it() -> None:
    with pytest.raises(ValueError) as refusal:
        nodes_module._refuse_revivable_dicts(
            {"governance_fields": {"ok": 1}, "draft_fields": [_constructor()]}
        )
    assert str(refusal.value).startswith(f"draft_fields holds {SHAPE}")


def test_the_walk_checks_before_the_serializer_is_asked() -> None:
    """A poison dict ends in this check's own message even where the serializer would also refuse
    the value, so the message an operator reads says what it is."""
    deep = _holding(400, _constructor())
    with pytest.raises(IntakeLLMError) as refusal:
        nodes_module._store({"draft_fields": deep}, node="n")
    assert SHAPE in str(refusal.value)


class _Gen(Mapping[str, Any]):
    """A mapping with one key whose value is built afresh by ``make`` on every read, so nothing
    keeps it alive for the walk: CPython can then hand the address of a container it has finished
    with to a later one."""

    def __init__(self, make: Callable[[], Any]) -> None:
        self._make = make

    def __getitem__(self, key: str) -> Any:
        return self._make()

    def __iter__(self) -> Iterator[str]:
        return iter(["k"])

    def __len__(self) -> int:
        return 1


def _fresh_dicts() -> dict[str, Any]:
    """``Gen`` -> a fresh dict holding a ``Gen`` -> a fresh poison dict."""
    inner = _Gen(_constructor)
    return {"draft_fields": {"c": _Gen(lambda: {"n": inner})}}


def _fresh_lists() -> dict[str, Any]:
    """``Gen`` -> a fresh list holding a ``Gen`` -> a fresh list holding the poison dict."""
    inner = _Gen(lambda: [_constructor()])
    return {"draft_fields": {"c": _Gen(lambda: [inner])}}


@pytest.mark.parametrize("structure", [_fresh_dicts, _fresh_lists])
def test_a_container_built_afresh_is_not_skipped_because_an_address_was_reused(
    structure: Callable[[], dict[str, Any]],
) -> None:
    """The walk keeps every container it has read, as ``refuse_wide_integers`` does: without that
    a freed container's address is reused by a later one, which is skipped as already read and the
    poison dict in it passes (Session 319's review: 200 of 200 trials). Each branch of the walk
    (a mapping, a sequence) keeps its own, so each has its own structure."""
    for _ in range(200):
        with pytest.raises(ValueError, match="draft_fields holds"):
            nodes_module._refuse_revivable_dicts(structure())


class _FreshDict(dict[str, Any]):
    """A real ``dict`` (the serializer carries its stored content) whose ``values()`` hands out
    shallow copies."""

    def values(self) -> Any:  # type: ignore[override]
        return [{**v} for v in super().values()]


def test_the_same_through_store_with_a_dict_the_serializer_still_carries() -> None:
    for _ in range(200):
        outer = _FreshDict(n={"m": _FreshDict(k=_constructor())})
        with pytest.raises(IntakeLLMError) as refusal:
            nodes_module._store({"draft_fields": {"c": outer}}, node="n")
        assert SHAPE in str(refusal.value)


@pytest.mark.parametrize("size", [2, 3, 7])
@pytest.mark.parametrize("where", ["first", "middle", "last"])
@pytest.mark.parametrize("kind", ["list", "tuple"])
def test_a_poison_dict_anywhere_in_a_sequence_is_found(kind: str, where: str, size: int) -> None:
    """Every test used to put it first, last or alone; a walk reading only the ends passes those."""
    items: list[Any] = [{"plain": i} for i in range(size)]
    items[{"first": 0, "middle": size // 2, "last": size - 1}[where]] = _constructor()
    held: Any = items if kind == "list" else tuple(items)
    with pytest.raises(ValueError, match="draft_fields holds"):
        nodes_module._refuse_revivable_dicts({"draft_fields": held})


def test_a_set_and_another_mapping_reachable_only_through_a_dict_are_read() -> None:
    class Hashable(Mapping[str, Any]):
        def __init__(self, data: dict[str, Any]) -> None:
            self._d = data

        def __getitem__(self, key: str) -> Any:
            return self._d[key]

        def __iter__(self) -> Iterator[str]:
            return iter(self._d)

        def __len__(self) -> int:
            return len(self._d)

        def __hash__(self) -> int:
            return 1

    for held in (
        {"a": frozenset({Hashable(_constructor())})},
        {"a": types.MappingProxyType({"b": _constructor()})},
        {"a": {"b": {Hashable(_constructor())}}},
    ):
        with pytest.raises(ValueError, match="draft_fields holds"):
            nodes_module._refuse_revivable_dicts({"draft_fields": held})


def test_the_whole_refusal_is_pinned_and_carries_nothing_of_the_dict() -> None:
    with pytest.raises(IntakeLLMError) as refusal:
        nodes_module._store(
            {"draft_fields": {"x": [_constructor(args=["SECRET-ARG"], kwargs={"k": "SECRET-KW"})]}},
            node="draft_report",
        )
    assert str(refusal.value) == (
        f"draft_report: draft_fields holds {SHAPE} (keys 'lc' and 'type'), which a saver that "
        "revives such dicts, as SqliteSaver does when it reads a checkpoint back, would turn "
        "into a call or an error"
    )
    assert isinstance(refusal.value.__cause__, ValueError)


# --- a key the writer rewrites ----------------------------------------------------------------
#
# The checkpoint's JSON writer ends in ``.encode("utf-8", "ignore")``, which drops a lone surrogate,
# so a key written as ``"l\ud800c"`` is stored as ``lc`` and the reader acts on it. On ormsgpack
# 1.12 (the lock) the serializer refuses a surrogate anywhere and the reply never gets that far; on
# 1.10 and 1.11, which the declared range allows, ``dumps_typed`` falls back to JSON for it, so the
# reply is stored and read back with the key rewritten (found by Session 319's review: the canary
# ran 4 times on the stock ``SqliteSaver`` and 2 on ``MemorySaver``). The check reads a key as the
# writer will have left it.

SURROGATE_KEYS: list[Any] = [
    pytest.param({"l\ud800c": 2, "type": "constructor", "id": CANARY_ID}, id="in-lc"),
    pytest.param({"lc": 2, "ty\udfffpe": "constructor", "id": CANARY_ID}, id="in-type"),
    pytest.param({"\ud800lc": True, "\udc00type": "secret", "id": [SECRET_NAME]}, id="in-both"),
]


class _JsonFallback:
    """A serializer that, like ormsgpack 1.10's, hands a surrogate to the JSON writer."""

    def dumps_typed(self, value: Any) -> Any:
        return "json", JsonPlusSerializer().dumps(value)


@pytest.mark.parametrize("shape", SURROGATE_KEYS)
def test_the_premise_the_writer_rewrites_the_key_and_the_reader_then_acts(
    shape: dict[str, Any],
) -> None:
    """Without this, "refused" proves nothing about the hole: the dict as written and read back
    through the library's own JSON writer and reader is acted on, though it as given is not."""
    serializer = JsonPlusSerializer()
    assert not _acts(shape)  # the reader leaves the dict as given alone: its key is not 'lc'
    CALLS.clear()
    got = serializer.loads(serializer.dumps(shape))
    assert CALLS or got != shape


@pytest.mark.parametrize("shape", SURROGATE_KEYS)
def test_a_key_with_a_lone_surrogate_is_read_as_the_writer_will_leave_it(
    shape: dict[str, Any],
) -> None:
    with pytest.raises(ValueError, match="draft_fields holds"):
        nodes_module._refuse_revivable_dicts({"draft_fields": {"x": [shape]}})


@pytest.mark.parametrize("shape", SURROGATE_KEYS)
def test_it_is_refused_by_this_check_where_the_serializer_would_carry_it(
    shape: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """With a serializer that falls back to JSON (ormsgpack 1.10, 1.11), the third step passes it,
    so only this step stands between the reply and the checkpoint."""
    monkeypatch.setattr(nodes_module, "_CHECKPOINT_SERDE", _JsonFallback())
    with pytest.raises(IntakeLLMError) as refusal:
        nodes_module._store({"draft_fields": {"x": [shape]}}, node="n")
    assert SHAPE in str(refusal.value)


def test_a_surrogate_in_a_key_that_is_not_one_of_the_two_is_not_refused_by_this_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(nodes_module, "_CHECKPOINT_SERDE", _JsonFallback())
    benign = {"l\ud800d": 2, "type": "constructor", "note": "\ud800"}
    assert nodes_module._store({"draft_fields": benign}, node="n")["draft_fields"] is benign


# --- layer 3: the grid, held to the installed reviver ------------------------------------------

LC_VALUES: list[Any] = [
    1, 2, 0, 3, -1, True, False, 1.0, 1.5, 2.0, 2.5, "1", "2", None, [2], {"x": 2},
]  # fmt: skip
TYPE_VALUES: list[Any] = [
    "constructor",
    "secret",
    "not_implemented",
    "Constructor",
    "",
    None,
    5,
    ["constructor"],
]
IDS: list[Any] = [
    None,  # absent
    CANARY_ID,
    [SECRET_NAME],
    ["a", "b"],
    # Only things that are harmless to call with these arguments: the reader calls what an ``lc``
    # 2 ``id`` names (``math.sqrt("x", content="x")`` raises and is swallowed); ``os.system`` is
    # never named here, because the grid runs through the real, executing reader.
    ["math", "sqrt"],
    ["langchain", "schema", "messages", "AIMessage"],
]


def _grid() -> Iterator[dict[str, Any]]:
    for lc, type_, id_ in itertools.product(LC_VALUES, TYPE_VALUES, IDS):
        shape: dict[str, Any] = {"lc": lc, "type": type_, "args": ["x"], "kwargs": {"content": "x"}}
        if id_ is not None:
            shape["id"] = id_
        yield shape


def _is_refused(shape: dict[str, Any]) -> bool:
    try:
        nodes_module._store({"draft_fields": {"estimated_value": {"x": [shape]}}}, node="n")
    except IntakeLLMError as exc:
        assert SHAPE in str(exc), str(exc)
        return True
    return False


@needs_a_reviver
def test_everything_the_installed_reader_acts_on_is_refused() -> None:
    """The check is not a list of triggers. It is held, over a grid of shapes, to what the
    installed reader does, so a trigger a newer library adds turns this red rather than passing
    quietly. Where it fails, the failure prints the shapes."""
    acting = [s for s in _grid() if _acts(s)]
    missed = [s for s in acting if not _is_refused(s)]
    assert not missed, f"the reader acts on these and _store lets them through: {missed[:5]}"
    # The grid is not vacuous: the reader acts on shapes of every kind it can.
    kinds = {s["type"] for s in acting if isinstance(s["type"], str)}
    assert {"constructor", "secret", "not_implemented"} <= kinds
    assert len(acting) >= 30


def test_what_is_refused_is_exactly_the_encoding_shape_and_no_wider() -> None:
    """Precision: a shape is refused only if its ``lc`` is 1 or 2 (by ``==``, which is how the
    reader compares, so ``True``, ``1.0`` and ``2.0`` count) and it has a ``type``."""
    for shape in _grid():
        lc = shape["lc"]
        expected = bool((lc == 1 or lc == 2) and "type" in shape)
        assert _is_refused(shape) is expected, shape


@needs_a_reviver
def test_the_grid_found_the_reader_acting_where_the_check_is_wider_than_it_needs_to_be() -> None:
    """The documented over-refusal: a shape the reader leaves alone (no ``id``, or a ``type`` it
    does not know) but which has the encoding's two marker keys is refused anyway, because a library
    that adds a ``type`` tomorrow should not be able to reopen this."""
    inert_but_refused = [s for s in _grid() if not _acts(s) and _is_refused(s)]
    assert inert_but_refused  # the over-refusal exists...
    # ...and is bounded to the two marker keys.
    assert all((s["lc"] == 1 or s["lc"] == 2) and "type" in s for s in inert_but_refused)


# --- layer 4: the real graph, both savers, with the check on and, as the oracle, off -----------

#: Where a model's dict can enter a scripted run: the first draft, or a revised one.
def _in_the_first_draft(poison: dict[str, Any]) -> Callable[[dict[str, Any]], list[str] | None]:
    def mutate(fixture: dict[str, Any]) -> list[str] | None:
        fixture["draft"]["estimated_value"]["x"] = copy.deepcopy(poison)
        return None

    return mutate


def _in_a_revised_draft(poison: dict[str, Any]) -> Callable[[dict[str, Any]], list[str] | None]:
    def mutate(fixture: dict[str, Any]) -> list[str] | None:
        fixture["revised_draft"] = copy.deepcopy(fixture["draft"])
        fixture["revised_draft"]["estimated_value"]["x"] = copy.deepcopy(poison)
        return ["please revise", "ACCEPT"]

    return mutate


ENTRIES = [
    pytest.param(_in_the_first_draft, id="first-draft"),
    pytest.param(_in_a_revised_draft, id="revised-draft"),
]


def _drive(
    saver: str,
    path: Path,
    entry: Callable[..., Any],
    poison: dict[str, Any],
    *,
    history: bool = False,
) -> Exception | None:
    """A whole scripted interview with ``poison`` in the model's draft; the exception it ends in,
    or ``None``. The report's own validation fails at the end (``estimated_value`` forbids extra
    keys) on a run that stored the dict, which is not what is measured.

    A checkpoint's metadata holds the writes of the step that made it, and an ordinary read gets
    the latest checkpoint's. After a revision that is the revise step's, so a revised draft is
    revived on every read while the graph waits at the next review; a first draft is followed by
    the governance step and is revived only by a read of the *history*, which ``history`` makes."""
    fixture = copy.deepcopy(load_fixture(path))
    review = entry(poison)(fixture)
    config = {"configurable": {"thread_id": fixture["session_id"]}}
    with _graph_agent(saver, fixture) as agent:
        try:
            _run(agent, fixture, review)
        except Exception as exc:  # noqa: BLE001 - the class is what is compared
            return exc
        finally:
            with contextlib.suppress(Exception):
                agent.graph.get_state(config)
                if history:
                    list(agent.graph.get_state_history(config))
    return None


@pytest.mark.parametrize("entry", ENTRIES)
@pytest.mark.parametrize("poison", CORE_POISON)
@pytest.mark.parametrize("saver", SAVERS)
def test_a_poison_dict_ends_the_run_with_the_intake_error_and_nothing_is_called(
    saver: str, poison: dict[str, Any], entry: Callable[..., Any], subrogation_fixture_path: Path
) -> None:
    """On the stock ``SqliteSaver`` too: a caller who builds the graph with their own saver, not
    the web UI's inert one, is protected by the node alone."""
    outcome = _drive(saver, subrogation_fixture_path, entry, poison)
    assert type(outcome) is IntakeLLMError, repr(outcome)
    assert SHAPE in str(outcome)
    assert not CALLS


@needs_a_reviver
@pytest.mark.skipif(not AVAILABLE_SAVERS[1:], reason="the ui extra (SqliteSaver) is not installed")
@pytest.mark.parametrize("entry", ENTRIES)
def test_the_oracle_the_stock_sqlite_saver_runs_the_function_when_the_check_is_off(
    entry: Callable[..., Any], subrogation_fixture_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without this, the test above could pass because the dict never reached the saver."""
    _unchecked(monkeypatch)
    _drive("sqlite", subrogation_fixture_path, entry, _constructor(), history=True)
    assert CALLS, "the stock SqliteSaver did not call the function: the hole is gone upstream"


@needs_a_reviver
@pytest.mark.parametrize("entry", ENTRIES)
def test_the_oracle_the_memory_saver_never_revives_so_the_cli_was_not_exposed(
    entry: Callable[..., Any], subrogation_fixture_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _unchecked(monkeypatch)
    _drive("memory", subrogation_fixture_path, entry, _constructor(), history=True)
    assert not CALLS


@pytest.mark.parametrize("saver", SAVERS)
def test_the_unmodified_fixture_still_completes_with_the_check(
    saver: str, subrogation_fixture_path: Path
) -> None:
    fixture = copy.deepcopy(load_fixture(subrogation_fixture_path))
    with _graph_agent(saver, fixture) as agent:
        report = _run(agent, fixture, None)
    assert report.status == "COMPLETE"


# --- layer 5: the live client over a faked SDK ------------------------------------------------


@pytest.mark.parametrize("field", ["model_solution", "estimated_value", "value_measurement_plan"])
def test_a_live_reply_with_a_poison_dict_is_refused_not_stored(
    field: str, subrogation_fixture_path: Path
) -> None:
    """The model's text is parsed by ``json.loads`` and the real client builds the draft from it:
    the dict arrives exactly as the model wrote it."""
    draft = copy.deepcopy(load_fixture(subrogation_fixture_path)["draft"])
    draft[field] = {**draft.get(field, {}), "x": _constructor()}
    agent = _live_agent([QUESTION_REPLY, json.dumps(draft)])
    with pytest.raises(IntakeLLMError) as refusal:
        agent.run_scripted(
            stakeholder_id="s",
            session_id="live",
            interview_answers=["a"],
            review_responses=["ACCEPT"],
        )
    assert str(refusal.value).startswith(f"draft_report: draft_fields holds {SHAPE}")
    assert not CALLS
