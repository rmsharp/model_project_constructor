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

``refuse_a_saver_that_revives`` runs when the saver is built and asks the saver itself, with probes
whose effect is observable and harmless, so a library release that moves or renames a reader stops
the web UI from starting instead of quietly reopening the hole.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from typing import Any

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


def refuse_a_saver_that_revives(saver: Any) -> None:
    """Raise ``RuntimeError`` unless both of ``saver``'s JSON readers give a stored dict back as it
    was written: the metadata reader (``jsonplus_serde``) and the reader of a value stored as
    ``"json"`` (``serde.loads_typed``). A saver with no ``jsonplus_serde`` is refused as well: its
    metadata reader is somewhere this cannot see."""
    metadata_reader = getattr(saver, "jsonplus_serde", None)
    if metadata_reader is None:
        raise RuntimeError(
            "the checkpoint saver has no 'jsonplus_serde': this library release reads a "
            "checkpoint's metadata somewhere this check cannot see, and a stored dict may be "
            "turned back into a call. Refusing to start."
        )
    readers: dict[str, Callable[[bytes], Any]] = {
        "the metadata": metadata_reader.loads,
        "a value stored as JSON": lambda data: saver.serde.loads_typed(("json", data)),
    }
    for name, read in readers.items():
        if _revives(read):
            raise RuntimeError(
                f"the checkpoint saver turns a stored dict back into a call, a variable read or an "
                f"error when it reads {name}. Refusing to start: a model's reply can write such a "
                f"dict (see ui/intake/saver.py)."
            )


class InertSqliteSaver(SqliteSaver):
    """A ``SqliteSaver`` whose every JSON reader is inert, checked when it is built.

    A database written by the stock saver reads back the same: the checkpoint, the channel values
    and the pending writes are msgpack and are read as before, and a dict that was stored as JSON
    comes back as the dict instead of an object.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        super().__init__(conn, serde=InertJsonSerializer())
        # Built inside ``SqliteSaver.__init__``, not taken as an argument: see the module docstring.
        self.jsonplus_serde = InertJsonSerializer()
        refuse_a_saver_that_revives(self)
