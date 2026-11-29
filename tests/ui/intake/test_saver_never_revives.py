"""The web UI's saver never turns a stored dict back into a call.

``SqliteSaver`` reads each checkpoint's metadata back with ``JsonPlusSerializer``'s reviver, which
acts on a dict in the library's own object encoding (``tests/agents/intake/test_revivable_dicts.py``
holds the premise and the node-level half of the fix; ``ui/intake/saver.py`` explains the rest).
These tests hold the *saver-level* half: the web UI builds its saver through ``build_inert_saver``,
so a dict that got into a checkpoint anyway (a database written before the fix, a shape ``_store``
does not know to refuse) comes back as the dict.

Three things are measured rather than assumed:

* ``SqliteSaver(conn, serde=...)`` does **not** make the metadata reader inert, because the library
  builds that reader itself (``test_a_saver_given_only_serde_still_revives_the_metadata``). Without
  that test a later "simplification" to the obvious one-argument form would pass everything else.
* The stock saver really does call the function, through the real ``IntakeSessionStore`` and, at
  the bottom, the bare saver, when the node-level check is switched off: the oracle each "never"
  test stands on (the FastAPI app is held to the "never" side only). Without it a green test
  could mean the dict never reached the saver.
* The msgpack reader is untouched, so a graph still resumes from its own checkpoints, including a
  database the stock saver wrote.

``refuse_a_saver_that_revives`` is given a factory and measures what the saver it builds does with
a stored dict. It is tested against savers that do revive (the stock one; one with only ``serde``
replaced; one whose JSON value reader revives; one that builds its metadata reader late, in
``setup``; one whose library reads the metadata through another attribute, which a check of the
attribute ``InertSqliteSaver`` sets itself could not have noticed: the review's finding), and each
must stop the web UI from starting.
"""

from __future__ import annotations

import contextlib
import copy
import json
import os
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi", reason="the ui extra is not installed")
pytest.importorskip("langgraph.checkpoint.sqlite", reason="the ui extra is not installed")

from fastapi.testclient import TestClient  # noqa: E402
from langgraph.checkpoint.base import empty_checkpoint  # noqa: E402
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer  # noqa: E402
from langgraph.checkpoint.sqlite import SqliteSaver  # noqa: E402
from langgraph.types import Interrupt  # noqa: E402

import model_project_constructor.agents.intake.nodes as nodes_module  # noqa: E402
import model_project_constructor.ui.intake.runner as runner_module  # noqa: E402
import model_project_constructor.ui.intake.saver as saver_module  # noqa: E402
from model_project_constructor.agents.intake import FixtureLLMClient, IntakeAgent  # noqa: E402
from model_project_constructor.agents.intake.fixture import (  # noqa: E402
    answers_from_fixture,
    load_fixture,
)
from model_project_constructor.agents.intake.graph import build_intake_graph  # noqa: E402
from model_project_constructor.ui.intake import create_app  # noqa: E402
from model_project_constructor.ui.intake.runner import IntakeSessionStore  # noqa: E402
from model_project_constructor.ui.intake.saver import (  # noqa: E402
    _PROBES,
    InertJsonSerializer,
    InertSqliteSaver,
    _revives,
    build_inert_saver,
    refuse_a_saver_that_revives,
)
from tests.agents.intake.test_revivable_dicts import (  # noqa: E402
    CALLS,
    POISON,
    REVIVES,
    _a_clean_canary,  # noqa: F401 - an autouse fixture, imported so it applies here too
    _constructor,
)

needs_a_reviver = pytest.mark.skipif(
    not REVIVES,
    reason="the installed JsonPlusSerializer does not revive a constructor-shaped dict (a newer "
    "langgraph-checkpoint): there is nothing for the saver to be inert about",
)

SUBROGATION = "tests/fixtures/subrogation.yaml"


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    try:
        yield connection
    finally:
        connection.close()


def _saver(kind: str, connection: sqlite3.Connection) -> SqliteSaver:
    saver = InertSqliteSaver(connection) if kind == "inert" else SqliteSaver(connection)
    saver.setup()
    return saver


def _put(saver: SqliteSaver, value: Any) -> dict[str, Any]:
    """A checkpoint whose metadata holds ``value`` as a node's write, as the graph's own would."""
    config = {"configurable": {"thread_id": "t", "checkpoint_ns": ""}}
    metadata = {"source": "loop", "step": 1, "writes": {"revise": value}, "parents": {}}
    saver.put(config, empty_checkpoint(), metadata, {})
    return {"configurable": {"thread_id": "t"}}


def _written(saver: SqliteSaver, value: Any) -> Any:
    got = saver.get_tuple(_put(saver, value))
    assert got is not None
    return got.metadata["writes"]["revise"]


# --- the reader --------------------------------------------------------------------------------


@pytest.mark.parametrize("shape", POISON)
def test_the_inert_reader_gives_every_poison_shape_back_as_written(shape: dict[str, Any]) -> None:
    reader = InertJsonSerializer()
    text = json.dumps(shape).encode()
    assert reader.loads(text) == shape
    assert reader.loads_typed(("json", text)) == shape
    assert reader._reviver(shape) is shape
    assert not CALLS


def test_the_inert_reader_still_reads_ordinary_json_and_writes_as_the_library_does() -> None:
    reader = InertJsonSerializer()
    value = {"a": [1, 2.5, "x", None, True], "b": {"c": "d"}}
    assert reader.loads(reader.dumps(value)) == value
    # Writing and the msgpack reader are the library's own, so a checkpoint still round trips and
    # the library's own types (what a paused graph carries) still come back as themselves.
    interrupt = Interrupt(value={"kind": "question"}, resumable=True, ns=["n:1"], when="during")
    assert reader.loads_typed(reader.dumps_typed(interrupt)) == interrupt
    assert reader.loads_typed(reader.dumps_typed(value)) == value


# --- the saver: the trap, the oracle, and the fix ----------------------------------------------


@needs_a_reviver
@pytest.mark.parametrize("shape", POISON)
def test_the_oracle_the_stock_saver_acts_on_a_stored_dict_when_it_reads_the_metadata(
    conn: sqlite3.Connection, shape: dict[str, Any]
) -> None:
    try:
        got = _written(_saver("stock", conn), shape)
    except Exception:  # noqa: BLE001 - a read that raises on a stored dict is acting on it
        return
    assert got != shape, "the stock saver gave the dict back: the hole is gone upstream"


@needs_a_reviver
def test_the_oracle_the_stock_saver_calls_the_function(conn: sqlite3.Connection) -> None:
    assert _written(_saver("stock", conn), _constructor()) == "REVIVED"
    assert CALLS


@needs_a_reviver
def test_a_saver_given_only_serde_still_revives_the_metadata(conn: sqlite3.Connection) -> None:
    """The obvious fix, and not one: ``SqliteSaver.__init__`` builds the metadata reader itself."""
    saver = SqliteSaver(conn, serde=InertJsonSerializer())
    saver.setup()
    assert _written(saver, _constructor()) == "REVIVED"
    assert CALLS


@pytest.mark.parametrize("shape", POISON)
def test_the_inert_saver_gives_a_stored_dict_back_as_written(
    conn: sqlite3.Connection, shape: dict[str, Any]
) -> None:
    assert _written(_saver("inert", conn), shape) == shape
    assert not CALLS


def test_the_inert_saver_reads_a_dict_a_stock_saver_stored_before_the_fix(
    tmp_path: Path,
) -> None:
    """The upgrade path: a database that already holds a poisoned checkpoint is read as data."""
    path = tmp_path / "old.db"
    old = sqlite3.connect(path, check_same_thread=False)
    with contextlib.closing(old):
        stock = SqliteSaver(old)
        stock.setup()
        _put(stock, _constructor())  # writing does not revive; only a read does
    assert not CALLS
    fresh = sqlite3.connect(path, check_same_thread=False)
    with contextlib.closing(fresh):
        saver = InertSqliteSaver(fresh)
        got = saver.get_tuple({"configurable": {"thread_id": "t"}})
        assert got is not None
        assert got.metadata["writes"]["revise"] == _constructor()
        history = list(saver.list({"configurable": {"thread_id": "t"}}))
        assert history[0].metadata["writes"]["revise"] == _constructor()
    assert not CALLS


# --- the fail-closed check ------------------------------------------------------------------------


def _inert(c: sqlite3.Connection) -> SqliteSaver:
    return InertSqliteSaver(c)


def test_the_check_passes_the_inert_saver_and_builds_nothing_in_the_real_database(
    conn: sqlite3.Connection,
) -> None:
    refuse_a_saver_that_revives(_inert)
    saver = build_inert_saver(conn)
    assert type(saver) is InertSqliteSaver
    saver.setup()
    assert saver.get_tuple({"configurable": {"thread_id": "probe-0"}}) is None
    assert conn.execute("select count(*) from checkpoints").fetchone() == (0,)


@needs_a_reviver
def test_the_check_refuses_the_stock_saver_naming_the_read() -> None:
    with pytest.raises(RuntimeError, match=r"reads the metadata \(get_tuple\)"):
        refuse_a_saver_that_revives(SqliteSaver)


@needs_a_reviver
def test_the_check_refuses_a_saver_with_only_serde_replaced() -> None:
    with pytest.raises(RuntimeError, match="reads the metadata"):
        refuse_a_saver_that_revives(lambda c: SqliteSaver(c, serde=InertJsonSerializer()))


@needs_a_reviver
def test_the_check_refuses_a_saver_whose_json_value_reader_revives() -> None:
    def make(c: sqlite3.Connection) -> SqliteSaver:
        saver = SqliteSaver(c)
        saver.jsonplus_serde = InertJsonSerializer()  # metadata reader fixed; the other is not
        return saver

    with pytest.raises(RuntimeError, match="reads a value stored as JSON"):
        refuse_a_saver_that_revives(make)


class _BuildsItsReaderLate(InertSqliteSaver):
    """A release whose ``setup`` (which the store calls right after building the saver) puts the
    stock reader back."""

    def setup(self) -> None:
        super().setup()
        self.jsonplus_serde = JsonPlusSerializer()


class _ReadsItElsewhere(InertSqliteSaver):
    """A release that moved the metadata reader to another attribute: what ``InertSqliteSaver``
    sets (``jsonplus_serde``) is then read by nothing, and the library's own reader is the stock
    one. An attribute check passes this; a round trip does not."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        super().__init__(conn)
        self._moved = JsonPlusSerializer()

    def _through_the_moved_reader(self, call: Callable[[], Any]) -> Any:
        inert, self.jsonplus_serde = self.jsonplus_serde, self._moved
        try:
            return call()
        finally:
            self.jsonplus_serde = inert

    def get_tuple(self, config: Any) -> Any:
        return self._through_the_moved_reader(
            lambda: super(_ReadsItElsewhere, self).get_tuple(config)
        )

    def list(self, config: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        return self._through_the_moved_reader(
            lambda: list_(super(_ReadsItElsewhere, self).list(config, **kwargs))
        )


def list_(iterator: Any) -> list[Any]:
    return [*iterator]


@needs_a_reviver
@pytest.mark.parametrize("make", [_BuildsItsReaderLate, _ReadsItElsewhere])
def test_the_check_refuses_a_library_that_builds_or_reads_its_reader_somewhere_else(
    make: Callable[[sqlite3.Connection], SqliteSaver],
) -> None:
    """The scenarios the review named, each of which passed the attribute check the first version
    of this guard was: a reader built after construction, and a reader renamed."""
    with pytest.raises(RuntimeError, match="reads the metadata"):
        refuse_a_saver_that_revives(make)


class _OnlyListRevives(InertSqliteSaver):
    """The metadata is read inertly by ``get_tuple`` and with the stock reader by ``list``."""

    def list(self, config: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        inert, self.jsonplus_serde = self.jsonplus_serde, JsonPlusSerializer()
        try:
            return [*super().list(config, **kwargs)]
        finally:
            self.jsonplus_serde = inert


class _OnlyGetTupleRevives(InertSqliteSaver):
    def get_tuple(self, config: Any) -> Any:
        inert, self.jsonplus_serde = self.jsonplus_serde, JsonPlusSerializer()
        try:
            return super().get_tuple(config)
        finally:
            self.jsonplus_serde = inert


@needs_a_reviver
@pytest.mark.parametrize(
    "make, read",
    [(_OnlyListRevives, "list"), (_OnlyGetTupleRevives, "get_tuple")],
)
def test_each_route_the_saver_reads_a_checkpoint_by_is_probed(
    make: Callable[[sqlite3.Connection], SqliteSaver], read: str
) -> None:
    with pytest.raises(RuntimeError, match=rf"reads the metadata \({read}\)"):
        refuse_a_saver_that_revives(make)


def test_the_throwaway_database_is_closed_and_the_real_one_is_not_touched() -> None:
    seen: list[sqlite3.Connection] = []

    def make(c: sqlite3.Connection) -> SqliteSaver:
        seen.append(c)
        return InertSqliteSaver(c)

    refuse_a_saver_that_revives(make)
    assert len(seen) == 1
    with pytest.raises(sqlite3.ProgrammingError):
        seen[0].execute("select 1")


def _stock_reader(data: bytes) -> Any:
    return JsonPlusSerializer().loads(data)


def _revives_on(probe: bytes, read: Callable[[bytes], Any]) -> bool:
    try:
        return bool(read(probe) != json.loads(probe))
    except Exception:  # noqa: BLE001 - raising on a stored dict is acting on it
        return True


@needs_a_reviver
@pytest.mark.parametrize("probe", _PROBES)
def test_each_probe_is_acted_on_by_the_stock_reader_on_its_own(probe: bytes) -> None:
    """A probe the stock reader leaves alone would be one that cannot fail."""
    assert _revives_on(probe, _stock_reader)


class _Hooked(InertJsonSerializer):
    """A reader that, like the library's, is an ``object_hook`` of ``json.loads``: it acts on a dict
    at any depth, so it acts on one a node wrote inside a checkpoint's metadata."""

    def hook(self, value: dict[str, Any]) -> Any:
        return value

    def loads(self, data: bytes) -> Any:
        return json.loads(data, object_hook=self.hook)


class _OnlyConstructs(_Hooked):
    def hook(self, value: dict[str, Any]) -> Any:
        return "BUILT" if value.get("lc") == 2 and value.get("type") == "constructor" else value


class _OnlyReadsSecrets(_Hooked):
    def hook(self, value: dict[str, Any]) -> Any:
        return "S" if value.get("lc") == 1 and value.get("type") == "secret" else value


class _OnlyRaisesNotImplemented(_Hooked):
    def hook(self, value: dict[str, Any]) -> Any:
        if value.get("lc") == 1 and value.get("type") == "not_implemented":
            raise NotImplementedError
        return value


class _OnlyRefusesConstructors(_Hooked):
    def hook(self, value: dict[str, Any]) -> Any:
        if value.get("lc") == 1 and value.get("type") == "constructor":
            raise ValueError("not allowed")
        return value


ONE_KIND = [_OnlyConstructs, _OnlyReadsSecrets, _OnlyRaisesNotImplemented, _OnlyRefusesConstructors]


@pytest.mark.parametrize("reader_class", ONE_KIND)
def test_a_reader_that_revives_only_one_kind_is_caught_so_each_probe_pulls_its_weight(
    reader_class: type[InertJsonSerializer],
) -> None:
    """Deleting or narrowing a probe would let a reader that revives just that kind through, on the
    reader of a JSON value (read directly) and on the metadata (through ``put``/``get_tuple``)."""
    assert _revives(reader_class().loads) is True
    assert _revives(InertJsonSerializer().loads) is False
    assert _revives(_Hooked().loads) is False

    def make(c: sqlite3.Connection) -> SqliteSaver:
        saver = InertSqliteSaver(c)
        saver.jsonplus_serde = reader_class()
        return saver

    with pytest.raises(RuntimeError, match="reads the metadata"):
        refuse_a_saver_that_revives(make)


def test_the_probes_name_only_things_that_are_harmless_to_act_on() -> None:
    """A probe is acted on by exactly the reader it exists to catch, so it must be harmless when it
    is: a standard-library class that builds an empty-ish value, a variable nothing sets, a name
    that cannot be imported. ``test_a_probe_has_no_side_effect...`` could only ever fail for the
    test's own canary; this holds the probes themselves."""
    constructors = secrets = other = 0
    for probe in _PROBES:
        shape = json.loads(probe)
        if shape["lc"] == 2:
            constructors += 1
            assert shape["id"] == ["collections", "OrderedDict"], shape
        elif shape["type"] == "secret":
            secrets += 1
            assert shape["id"][0] not in os.environ, shape
            assert shape["id"][0].startswith("MPC_SAVER_PROBE_"), shape
        else:
            other += 1
            assert shape["id"] == ["a", "b"], shape
    assert (constructors, secrets, other) == (1, 1, 2)


def test_a_probe_has_no_side_effect_even_on_the_reader_it_catches() -> None:
    _revives(_stock_reader)
    assert not CALLS


def test_the_store_builds_its_saver_through_build_inert_saver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[sqlite3.Connection] = []

    def recording(c: sqlite3.Connection) -> InertSqliteSaver:
        seen.append(c)
        return build_inert_saver(c)

    monkeypatch.setattr(runner_module, "build_inert_saver", recording)
    store = _store(tmp_path, load_fixture(SUBROGATION))
    try:
        assert seen == [store._conn]
    finally:
        store.close()


@needs_a_reviver
def test_a_library_that_revives_stops_the_store_from_being_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(saver_module, "InertSqliteSaver", _ReadsItElsewhere)
    with pytest.raises(RuntimeError, match="Refusing to start"):
        _store(tmp_path, load_fixture(SUBROGATION))


# --- the real store and the real app -----------------------------------------------------------


def _poisoned(poison: dict[str, Any]) -> dict[str, Any]:
    fixture = copy.deepcopy(load_fixture(SUBROGATION))
    fixture["revised_draft"] = copy.deepcopy(fixture["draft"])
    fixture["revised_draft"]["estimated_value"]["x"] = copy.deepcopy(poison)
    return fixture


def _to_the_revised_draft(store: IntakeSessionStore, fixture: dict[str, Any]) -> None:
    snap = store.start_session(stakeholder_id="s", session_id="x1")
    answers = iter(answers_from_fixture(fixture))
    while snap.phase == "question":
        snap = store.answer("x1", next(answers))
    assert snap.phase == "review"
    snap = store.review("x1", "please revise the estimated value")
    assert snap.phase == "review"


def _store(tmp_path: Path, fixture: dict[str, Any]) -> IntakeSessionStore:
    return IntakeSessionStore(
        db_path=tmp_path / "s.db", llm_factory=lambda _sid: FixtureLLMClient(fixture)
    )


def test_the_session_store_builds_its_saver_through_the_inert_one(tmp_path: Path) -> None:
    store = _store(tmp_path, load_fixture(SUBROGATION))
    try:
        assert type(store._saver) is InertSqliteSaver
    finally:
        store.close()


@pytest.mark.parametrize("shape", POISON)
def test_a_poisoned_revised_draft_is_read_back_as_data_by_every_page_of_the_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shape: dict[str, Any]
) -> None:
    """With the node-level check off, so this is the saver alone: the revised draft holds the dict,
    the store reads the checkpoint on every call, and nothing runs and nothing raises."""
    monkeypatch.setattr(nodes_module, "_store", lambda delta, *, node: delta)
    fixture = _poisoned(shape)
    store = _store(tmp_path, fixture)
    try:
        _to_the_revised_draft(store, fixture)
        for _ in range(3):
            assert store.get_snapshot("x1").phase == "review"
        state = store._get_graph("x1").get_state(store._config("x1"))
        revised = state.metadata["writes"]["revise"]["draft_fields"]["estimated_value"]["x"]
        assert revised == shape
        assert not CALLS
    finally:
        store.close()


@needs_a_reviver
def test_the_oracle_the_same_flow_on_a_stock_saver_runs_the_function(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(nodes_module, "_store", lambda delta, *, node: delta)
    monkeypatch.setattr(runner_module, "build_inert_saver", SqliteSaver)
    fixture = _poisoned(_constructor())
    store = _store(tmp_path, fixture)
    try:
        _to_the_revised_draft(store, fixture)
        store.get_snapshot("x1")
        assert CALLS, "the stock saver did not call the function: the hole is gone upstream"
    finally:
        store.close()


def test_the_app_serves_every_page_of_a_poisoned_session_and_runs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(nodes_module, "_store", lambda delta, *, node: delta)
    fixture = _poisoned(_constructor())
    app = create_app(llm_factory=lambda _sid: FixtureLLMClient(fixture), db_path=tmp_path / "a.db")
    try:
        with TestClient(app) as client:
            client.post("/sessions", data={"stakeholder_id": "s", "session_id": "x1"})
            for answer in answers_from_fixture(fixture):
                resp = client.post("/sessions/x1/answer", data={"answer": answer})
                assert resp.status_code == 200
                if "Review draft" in resp.text:
                    break
            resp = client.post("/sessions/x1/review", data={"review": "please revise"})
            assert resp.status_code == 200
            for path in ("/sessions/x1", "/sessions/x1/state.json", "/sessions/x1/state.json"):
                assert client.get(path).status_code == 200, path
            assert not CALLS
    finally:
        app.state.store.close()


# --- a database the stock saver wrote still resumes under the inert one --------------------------


def test_a_session_the_stock_saver_started_resumes_under_the_inert_one(tmp_path: Path) -> None:
    """The upgrade path for the state, not only the metadata: the checkpoint and the interrupt a
    paused graph carries are msgpack, which the inert saver reads as before."""
    fixture = load_fixture(SUBROGATION)
    path = tmp_path / "upgrade.db"
    answers = answers_from_fixture(fixture)

    old = sqlite3.connect(path, check_same_thread=False)
    with contextlib.closing(old):
        stock = SqliteSaver(old)
        stock.setup()
        graph = build_intake_graph(FixtureLLMClient(fixture), checkpointer=stock)
        agent = IntakeAgent(llm=FixtureLLMClient(fixture))
        agent.graph = graph
        # Two answers in, then "the process dies".
        from langgraph.types import Command

        from model_project_constructor.agents.intake import initial_state

        config = {"configurable": {"thread_id": "up"}}
        graph.invoke(initial_state(stakeholder_id="s", session_id="up"), config=config)
        for answer in answers[:2]:
            graph.invoke(Command(resume=answer), config=config)
        before = graph.get_state(config)

    store = IntakeSessionStore(
        db_path=path, llm_factory=lambda _sid: FixtureLLMClient(fixture)
    )
    try:
        snap = store.get_snapshot("up")
        assert snap.phase == "question"
        assert snap.question_number == before.values["questions_asked"] + 1
        state = store._get_graph("up").get_state(store._config("up"))
        assert state.values == before.values
        # And the interview finishes on the inert saver.
        for answer in answers[2:]:
            snap = store.answer("up", answer)
            if snap.phase == "review":
                break
        assert store.review("up", "accept").phase == "complete"
    finally:
        store.close()
