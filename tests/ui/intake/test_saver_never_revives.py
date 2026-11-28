"""The web UI's saver never turns a stored dict back into a call.

``SqliteSaver`` reads each checkpoint's metadata back with ``JsonPlusSerializer``'s reviver, which
acts on a dict in the library's own object encoding (``tests/agents/intake/test_revivable_dicts.py``
holds the premise and the node-level half of the fix; ``ui/intake/saver.py`` explains the rest).
These tests hold the *saver-level* half: the web UI builds its saver through ``InertSqliteSaver``,
so a dict that got into a checkpoint anyway (a database written before the fix, a shape ``_store``
does not know to refuse) comes back as the dict.

Three things are measured rather than assumed:

* ``SqliteSaver(conn, serde=...)`` does **not** make the metadata reader inert, because the library
  builds that reader itself (``test_a_saver_given_only_serde_still_revives_the_metadata``). Without
  that test a later "simplification" to the obvious one-argument form would pass everything else.
* The stock saver really does call the function, through the real ``IntakeSessionStore`` and the
  real FastAPI app, when the node-level check is switched off: the oracle each "never" test stands
  on. Without it a green test could mean the dict never reached the saver.
* The msgpack reader is untouched, so a graph still resumes from its own checkpoints, including a
  database the stock saver wrote.

``refuse_a_saver_that_revives`` is tested against savers that do revive (the stock one; one with
only ``serde`` replaced; one with the other reader replaced; one with no ``jsonplus_serde``), each
of which must stop the web UI from starting.
"""

from __future__ import annotations

import contextlib
import copy
import json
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


def test_the_check_passes_the_inert_saver(conn: sqlite3.Connection) -> None:
    refuse_a_saver_that_revives(_saver("inert", conn))  # built through it already; and again


@needs_a_reviver
def test_the_check_refuses_the_stock_saver_naming_the_reader(conn: sqlite3.Connection) -> None:
    with pytest.raises(RuntimeError, match="reads the metadata"):
        refuse_a_saver_that_revives(SqliteSaver(conn))


@needs_a_reviver
def test_the_check_refuses_a_saver_with_only_serde_replaced(conn: sqlite3.Connection) -> None:
    with pytest.raises(RuntimeError, match="reads the metadata"):
        refuse_a_saver_that_revives(SqliteSaver(conn, serde=InertJsonSerializer()))


@needs_a_reviver
def test_the_check_refuses_a_saver_whose_json_value_reader_revives(
    conn: sqlite3.Connection,
) -> None:
    saver = SqliteSaver(conn)
    saver.jsonplus_serde = InertJsonSerializer()  # the metadata reader is fixed, the other is not
    with pytest.raises(RuntimeError, match="reads a value stored as JSON"):
        refuse_a_saver_that_revives(saver)


def test_the_check_refuses_a_saver_with_no_metadata_reader_to_look_at(
    conn: sqlite3.Connection,
) -> None:
    saver = InertSqliteSaver(conn)
    del saver.jsonplus_serde
    with pytest.raises(RuntimeError, match="no 'jsonplus_serde'"):
        refuse_a_saver_that_revives(saver)


def _stock_reader(data: bytes) -> Any:
    return JsonPlusSerializer().loads(data)


@needs_a_reviver
@pytest.mark.parametrize("probe", _PROBES)
def test_each_probe_is_acted_on_by_the_stock_reader_on_its_own(probe: bytes) -> None:
    """A probe the stock reader leaves alone would be one that cannot fail."""
    assert _revives_on(probe, _stock_reader)


def _revives_on(probe: bytes, read: Callable[[bytes], Any]) -> bool:
    try:
        return bool(read(probe) != json.loads(probe))
    except Exception:  # noqa: BLE001 - raising on a stored dict is acting on it
        return True


class _OnlyConstructs(InertJsonSerializer):
    def loads(self, data: bytes) -> Any:
        value = json.loads(data)
        return "BUILT" if value.get("lc") == 2 and value.get("type") == "constructor" else value


class _OnlyReadsSecrets(InertJsonSerializer):
    def loads(self, data: bytes) -> Any:
        value = json.loads(data)
        return "S" if value.get("lc") == 1 and value.get("type") == "secret" else value


class _OnlyRaisesNotImplemented(InertJsonSerializer):
    def loads(self, data: bytes) -> Any:
        value = json.loads(data)
        if value.get("lc") == 1 and value.get("type") == "not_implemented":
            raise NotImplementedError
        return value


class _OnlyRefusesConstructors(InertJsonSerializer):
    def loads(self, data: bytes) -> Any:
        value = json.loads(data)
        if value.get("lc") == 1 and value.get("type") == "constructor":
            raise ValueError("not allowed")
        return value


@pytest.mark.parametrize(
    "reader_class",
    [_OnlyConstructs, _OnlyReadsSecrets, _OnlyRaisesNotImplemented, _OnlyRefusesConstructors],
)
def test_a_reader_that_revives_only_one_kind_is_caught_so_each_probe_pulls_its_weight(
    reader_class: type[InertJsonSerializer],
) -> None:
    """Deleting or narrowing a probe would let a reader that revives just that kind through."""
    assert _revives(reader_class().loads) is True
    assert _revives(InertJsonSerializer().loads) is False


def test_a_probe_has_no_side_effect_even_on_the_reader_it_catches() -> None:
    _revives(_stock_reader)
    assert not CALLS


def test_building_the_saver_is_what_runs_the_check(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Any] = []
    monkeypatch.setattr(
        "model_project_constructor.ui.intake.saver.refuse_a_saver_that_revives", seen.append
    )
    saver = InertSqliteSaver(conn)
    assert seen == [saver]


def test_a_library_that_builds_the_metadata_reader_late_stops_the_web_ui(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A release whose ``__init__`` sets ``jsonplus_serde`` after this class does would put the
    stock reader back: the check then stops the store from being built."""

    class Late(InertSqliteSaver):
        def __init__(self, c: sqlite3.Connection) -> None:
            SqliteSaver.__init__(self, c, serde=InertJsonSerializer())
            refuse_a_saver_that_revives(self)

    if REVIVES:
        with pytest.raises(RuntimeError):
            Late(conn)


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
    monkeypatch.setattr(runner_module, "InertSqliteSaver", SqliteSaver)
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
