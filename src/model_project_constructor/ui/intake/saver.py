"""The web UI's checkpoint saver: one that never turns stored JSON back into objects.

``SqliteSaver`` writes each node's output into the checkpoint's metadata as JSON and reads it back
with ``JsonPlusSerializer``'s reviver. For a dict in the library's own object encoding that reviver
acts: ``{"lc": 2, "type": "constructor", "id": [module, ..., name], "args": [...]}`` imports the
module and calls the function with the dict's own arguments, and the ``langchain-core`` reviver
behind it reads an environment variable for ``{"lc": 1, "type": "secret", ...}``, raises for a
``"not_implemented"`` one and for a constructor it does not allow, and builds an object for one it
does. A revised draft is written by a language model, steered by the stakeholder's feedback text,
and the saver reads it back on every page load, answer and review, for anyone who knows the session
id: the web UI has no login (found by Session 318's review, closed by Session 319).

Two things in the library make the obvious fix not work, and this module is written around them:

* ``SqliteSaver(conn, serde=...)`` takes the serializer for checkpoints and pending writes, but it
  builds the reader of the **metadata** itself, as ``self.jsonplus_serde = JsonPlusSerializer()``
  (every release in the range this project declares, ``langgraph-checkpoint-sqlite`` 2.0.0 to
  2.0.11). Passing ``serde=`` alone leaves the hole open, and a test holds that down.
* The checkpoint and the writes are msgpack, whose reader revives the *library's own* types (the
  ``Interrupt`` a paused graph carries, for one) through ``ext`` codes that no JSON reply can
  produce. That reader is left alone: this saver needs it. It is only the JSON reader, used for the
  metadata and for any value the library falls back to JSON for, that is made inert.

The node-level half of the fix is ``_store`` in ``agents/intake/nodes.py``, which refuses such a
dict before it is stored. That covers a caller who builds the graph with a saver of their own
(``graph.py`` suggests it); this covers what ``_store`` cannot see: a database already holding such
a dict, from before the fix, and a shape a future library reads that ``_store`` does not know to
refuse.

``build_inert_saver`` is how the web UI gets its saver, and it checks before it hands one over.
The check (``refuse_a_saver_that_revives``) does not look at an attribute: it builds a throwaway
saver of the same class on an in-memory database and measures what the saver's **own** ``put``,
``get_tuple`` and ``list`` do with four harmless dicts the library's readers act on, so whatever a
release calls its reader, wherever it builds it (even in ``setup``), a saver that reads a stored
dict back as anything but the dict stops the web UI from starting. An earlier version of this check
probed ``jsonplus_serde``, the attribute the subclass sets itself, and so could not have noticed a
rename (Session 319's review, three lenses). What it still reads directly is the reader of a value
stored as ``"json"`` (``serde.loads_typed``), which ``put`` cannot be made to produce.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from typing import Any

from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver


class InertJsonSerializer(JsonPlusSerializer):
    """``JsonPlusSerializer`` whose JSON reader returns plain data, never objects.

    ``loads`` is the reader (``loads_typed`` reaches it for a value stored as ``"json"``), and
    ``_reviver`` is the ``object_hook`` it would pass; both are overridden, so a release that wires
    one to the other differently is covered either way. Writing, and the msgpack reader, are the
    library's own.
    """

    def _reviver(self, value: dict[str, Any]) -> Any:
        return value

    def loads(self, data: bytes) -> Any:
        return json.loads(data)


#: Each is a dict a reviver acts on, with nothing that can do harm if one does: a standard-library
#: class it would build (``lc`` 2), a variable name nothing sets (``lc`` 1 ``secret``: the library
#: returns ``None`` for an unset one, which is not the dict), and the two ``lc`` 1 shapes that make
#: it raise. A reader that gives any of them back as anything but the dict it was is reviving.
_PROBES: tuple[bytes, ...] = (
    b'{"lc": 2, "type": "constructor", "id": ["collections", "OrderedDict"], "args": [[["a", 1]]]}',
    b'{"lc": 1, "type": "secret", "id": ["MPC_SAVER_PROBE_NOT_SET"]}',
    b'{"lc": 1, "type": "not_implemented", "id": ["a", "b"]}',
    b'{"lc": 1, "type": "constructor", "id": ["a", "b"], "kwargs": {}}',
)


def _revives(read: Callable[[bytes], Any]) -> bool:
    for probe in _PROBES:
        try:
            got = read(probe)
        except Exception:  # noqa: BLE001 - a reader that raises on a stored dict is acting on it
            return True
        if got != json.loads(probe):
            return True
    return False


def _acts_on_a_round_trip(saver: Any) -> str | None:
    """What the saver's own ``put``, ``get_tuple`` and ``list`` do to each probe stored as a node's
    write: the name of the read that gave it back as anything but the dict (or raised), else
    ``None``. ``saver`` must be on a database of its own."""
    saver.setup()
    for number, probe in enumerate(_PROBES):
        value = json.loads(probe)
        config = {"configurable": {"thread_id": f"probe-{number}", "checkpoint_ns": ""}}
        metadata = {"source": "loop", "step": 1, "writes": {"probe": value}, "parents": {}}
        saver.put(config, empty_checkpoint(), metadata, {})
        latest = {"configurable": {"thread_id": f"probe-{number}"}}
        reads: dict[str, Callable[[Any], Any]] = {
            "get_tuple": lambda cfg: saver.get_tuple(cfg),
            "list": lambda cfg: next(iter(saver.list(cfg)), None),
        }
        for name, read in reads.items():
            try:
                got = read(latest)
                gave = got.metadata["writes"]["probe"]
            except Exception:  # noqa: BLE001 - a read that raises on a stored dict is acting on it
                return name
            if gave != value:
                return name
    return None


def refuse_a_saver_that_revives(make: Callable[[sqlite3.Connection], Any]) -> None:
    """Raise ``RuntimeError`` unless a saver made by ``make`` reads a stored dict back as it was
    written, by every route this can reach.

    ``make(connection)`` is called once, on a throwaway in-memory database that is closed
    afterwards, so nothing is written to the real one. The route a checkpoint's metadata takes is
    measured through the saver's own ``put`` / ``get_tuple`` / ``list`` (the metadata is where a
    node's output is read back with the reviver); the route of a value stored as ``"json"`` is
    read directly from ``serde.loads_typed``.
    """
    probe_connection = sqlite3.connect(":memory:", check_same_thread=False)
    try:
        saver = make(probe_connection)
        read = _acts_on_a_round_trip(saver)
        if read is not None:
            raise RuntimeError(
                "the checkpoint saver turns a stored dict back into a call, a variable read or an "
                f"error when it reads the metadata ({read}). Refusing to start: a model's reply "
                "can write such a dict (see ui/intake/saver.py)."
            )
        if _revives(lambda data: saver.serde.loads_typed(("json", data))):
            raise RuntimeError(
                "the checkpoint saver turns a stored dict back into a call, a variable read or an "
                "error when it reads a value stored as JSON. Refusing to start: a model's reply "
                "can write such a dict (see ui/intake/saver.py)."
            )
    finally:
        probe_connection.close()


class InertSqliteSaver(SqliteSaver):
    """A ``SqliteSaver`` whose every JSON reader is inert. Build it with ``build_inert_saver``,
    which checks it first (the library's own ``from_conn_string`` builds a plain ``SqliteSaver``
    on releases 2.0.0 and 2.0.1, so it is not the way to one).

    A database written by the stock saver reads back the same: the checkpoint, the channel values
    and the pending writes are msgpack and are read as before, and a dict that was stored as JSON
    comes back as the dict instead of an object.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        super().__init__(conn, serde=InertJsonSerializer())
        # Built inside ``SqliteSaver.__init__``, not taken as an argument: see the module docstring.
        self.jsonplus_serde = InertJsonSerializer()


def build_inert_saver(conn: sqlite3.Connection) -> InertSqliteSaver:
    """An ``InertSqliteSaver`` on ``conn``, after checking that this library release's saver, built
    the same way, does not revive (``refuse_a_saver_that_revives``)."""
    refuse_a_saver_that_revives(InertSqliteSaver)
    return InertSqliteSaver(conn)
