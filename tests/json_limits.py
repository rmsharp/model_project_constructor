"""What the interpreter the tests run on does with JSON text it cannot read.

``json.loads`` raises a plain ``ValueError`` (not a ``JSONDecodeError``) for an integer of more
than ``sys.get_int_max_str_digits()`` digits, and ``RecursionError`` for nesting past its own
limit. That limit is the interpreter's, not a constant of the library: measured by bisection
(Session 318's review), the first nesting ``json.loads`` fails to read is 995 levels on CPython
3.11.2, 9,998 on 3.12.15, 9,999 on 3.13.5, 116,211 on 3.14.8 and 130,744 on 3.15.0. A test that
needs "nesting the parser cannot read" therefore asks the interpreter, here, instead of writing a
number down: the number it writes down is true on some versions and a test that fails on the
others.
"""

from __future__ import annotations

import json
import sys

#: The most levels worth trying. Past this the text itself is large (two characters a level) and
#: no supported interpreter reads that much.
_ABSURD = 1 << 20


def _first_depth_json_cannot_read() -> int | None:
    """A nesting depth ``json.loads`` fails to read, found by doubling from 1,000, or ``None``.

    Doubling lands within a factor of two past the real limit (never far beyond it, so the parse
    that fails does so with a ``RecursionError`` and not by exhausting anything else).
    """
    depth = 1_000
    while depth <= _ABSURD:
        try:
            json.loads("[" * depth + "]" * depth)
        except RecursionError:
            return depth
        depth *= 2
    return None


#: A depth of nesting ``json.loads`` raises ``RecursionError`` for, on this interpreter; ``None``
#: if it reads even a million levels (a test that needs one is then skipped).
PAST_THE_PARSER: int | None = _first_depth_json_cannot_read()

#: The limit on the digits of an integer's text (``sys.set_int_max_str_digits``); 0 means none, in
#: which case ``json.loads`` reads any integer and a test that needs an unreadable one is skipped.
DIGIT_LIMIT: int = sys.get_int_max_str_digits()
