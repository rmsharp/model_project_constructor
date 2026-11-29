"""``_CODE_FENCE`` reads a reply in time proportional to its length, and finds what it always did.

Both ``_extract_json`` copies (the intake agent's and the data agent's, deliberately separate: see
``tests/test_llm_json_parity.py``) searched a reply that is not JSON for a fenced block with

    ```(?:json)?\\s*\\n?(.*?)\\n?```

whose greedy ``\\s*`` and lazy ``(.*?)`` both consume whitespace. Given an opening fence, a long run
of whitespace, text after the run that is not whitespace, and no closing fence, the engine tried
every length of the run for ``\\s*`` and, for each, scanned the rest of the reply for a closing
fence: time grew with the *square* of the run (8,000 characters took 0.38 s here, each doubling four
times as long, 59 s at 100,000). A run at the very end of a reply never mattered, because
``_extract_json`` strips the reply before it searches. Every builder of both clients reads its
reply through that search and no sweep has a per-call timeout. A reply that stopped at
``max_tokens`` is refused before the search, and how long a run a model writes before a normal stop
is not measured here (the OpenCode route has no such cap), so the claim is only that one reply
could hold a run for minutes (``BACKLOG.md``, Larkspur (vi), found by Session 321's review, fixed
in Session 324).

The fix leaves out ``\\s*\\n?`` and the closing ``\\n?``, which did nothing: both callers
``strip()`` what the group captured, and ``str.strip`` and the pattern's ``\\s`` agree on what
whitespace is (checked over every code point of Python 3.13.5: the same 29).

This module pins three things, over BOTH copies:

* **time** — a reply of 100,000 characters that opens a fence it never closes is read inside a few
  seconds (the old pattern needed about a minute), whatever the whitespace is made of, down to a
  run of any ONE of the 29 whitespace code points; and the ``strip()`` that comes first, which
  is why a run at the very end was never slow, is pinned too;
* **result** — the old pattern, kept below as the oracle, and the new one agree on every string of
  a large grid and of a seeded random corpus, through the whole ``_extract_json`` (the value, or
  the error's class and message), and a handful of fence shapes are pinned by value, not only by
  agreement with the old one;
* **the clients** — the same reply through ``_call_json`` and ``_call_claude`` ends as the seam's
  own error, promptly.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import random
import re
import signal
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from types import ModuleType
from typing import Any

import pytest
from anthropic.types import TextBlock
from model_project_constructor_data_agent import anthropic_client as da_client
from model_project_constructor_data_agent.anthropic_client import LLMParseError

from model_project_constructor.agents.intake import anthropic_client as intake_client
from model_project_constructor.agents.intake.protocol import IntakeLLMError
from tests.test_llm_json_parity import _client_pair

#: The pattern both copies carried until Session 324, kept as the oracle the new one is held to.
OLD_PATTERN = re.compile(r"```(?:json)?\s*\n?(.*?)\n?```", re.DOTALL)

#: How many characters the long runs have, and how long a read of one may take. Measured at Session
#: 324 on one machine, Python 3.13.5: the old pattern 59.3 s at this size (3.7 s at 25,000 and 14.8
#: s at 50,000: four times as long for each doubling), the new one 0.8 to 1.5 ms, and ten times as
#: long for ten times the text up to 10,000,000 characters. So the limit is not a tuned margin: a
#: pattern that is quadratic again is far over it on any machine that runs the suite.
RUN = 100_000
LIMIT = 3


@dataclass(frozen=True)
class _Twin:
    name: str
    module: ModuleType
    error_cls: type[Exception]


TWINS = [
    _Twin("intake", intake_client, IntakeLLMError),
    _Twin("data_agent", da_client, LLMParseError),
]
TWIN_IDS = [twin.name for twin in TWINS]


@contextlib.contextmanager
def _deadline(seconds: int) -> Iterator[None]:
    """Raise ``TimeoutError`` if the block takes longer (where signals allow it).

    The same device as ``tests/agents/website/test_quarto_markup.py``'s (learning #394): Python's
    ``re`` looks for a pending signal while it matches, so this turns a pattern that backtracks
    for minutes into a red test in the test that met it. Windows has no ``SIGALRM`` and a worker
    thread cannot take one; there the block runs to its end and the test measures the time after.
    """

    if not hasattr(signal, "SIGALRM") or threading.current_thread() is not threading.main_thread():
        yield
        return

    def stop(signum: int, frame: Any) -> None:
        raise TimeoutError(f"took longer than {seconds} seconds")

    previous = signal.signal(signal.SIGALRM, stop)
    outer = signal.alarm(seconds)  # the seconds an enclosing deadline had left, or 0
    started = time.monotonic()
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
        if outer:  # the enclosing deadline goes on counting from where it stood
            signal.alarm(max(1, outer - int(time.monotonic() - started)))


@pytest.fixture(autouse=True)
def _no_test_may_hang() -> Iterator[None]:
    """Every test here runs under a deadline of a minute where the platform has one: the corpus
    tests call the old pattern on short strings only, but a regression elsewhere in a test must
    be a failure in that test and not a run that never ends."""

    with _deadline(60):
        yield


@contextlib.contextmanager
def _pattern(module: ModuleType, pattern: re.Pattern[str]) -> Iterator[None]:
    """``module._extract_json`` searches with ``pattern`` for the length of the block."""
    previous = module._CODE_FENCE
    module._CODE_FENCE = pattern
    try:
        yield
    finally:
        module._CODE_FENCE = previous


def _outcome(module: ModuleType, raw: str) -> tuple[Any, ...]:
    """What ``module._extract_json(raw)`` does, as a value two runs can be compared by."""
    try:
        return ("value", module._extract_json(raw))
    except TimeoutError:  # the deadline's, not an outcome of the parser
        raise
    except Exception as exc:
        return ("raised", type(exc).__name__, str(exc))


def _seconds(call: Callable[[], Any]) -> float:
    start = time.perf_counter()
    call()
    return time.perf_counter() - start


# --- time ---------------------------------------------------------------------------------------

#: Replies that open a fence they never close, by what the run after it is made of. Each is the
#: shape of a reply a model can write; none holds a closing fence, so none has a match to find.
#: **Each ends in something that is not whitespace, and that is the point:** ``_extract_json``
#: strips the reply before it searches, so a run at the very end of a reply was never slow (Session
#: 324's first draft of these shapes ended in the run and every one of them passed on the old
#: pattern); the quadratic needs text after the run for the engine to fail on.
NEVER_CLOSED: dict[str, Callable[[int], str]] = {
    "spaces": lambda n: "```" + " " * n + "{",
    "spaces after the language tag": lambda n: "```json" + " " * n + "{",
    "newlines": lambda n: "```" + "\n" * n + "{",
    "tabs": lambda n: "```" + "\t" * n + "{",
    "a space and a newline": lambda n: "```" + " \n" * (n // 2) + "{",
    "a carriage return and a newline": lambda n: "```json" + "\r\n" * (n // 2) + "{",
    "no-break spaces and an em space": lambda n: "```" + "\u00a0\u2003 " * (n // 3) + "{",
    "prose before, the run, then text": lambda n: "Here is the answer:\n```json" + " " * n + "{",
    "a run of backticks first": lambda n: "````" + " " * n + "{",
    "two backticks at the end": lambda n: "```" + " " * n + "``",
    "the run, then a tag that is not json": lambda n: "```" + " " * n + "jso",
    "the run, then more prose": lambda n: "```" + " " * n + "That is all I have.",
}


@pytest.mark.parametrize("twin", TWINS, ids=TWIN_IDS)
@pytest.mark.parametrize("shape", list(NEVER_CLOSED))
def test_a_fence_that_is_never_closed_is_read_in_linear_time(twin: _Twin, shape: str) -> None:
    """The reply is not JSON and holds no fenced block: the seam's own error, from a search that
    did not run for minutes (the old pattern: about a minute at ``RUN`` characters, or one
    ``TimeoutError`` from the deadline here)."""
    raw = NEVER_CLOSED[shape](RUN)
    with _deadline(LIMIT):
        start = time.perf_counter()
        with pytest.raises(twin.error_cls) as exc:
            twin.module._extract_json(raw)
        elapsed = time.perf_counter() - start
    assert elapsed < LIMIT, f"{twin.name}: {shape}: {elapsed:.1f} s"
    assert str(exc.value).startswith("Claude returned non-JSON: ")


#: Every code point ``str.isspace`` calls whitespace: 29 on each of the Pythons checked (3.11 to
#: 3.15, Unicode 14 to 17). A pattern that skips a CLASS of them (``[ ]*``, ``[\x0b\x0c]*``) is
#: quadratic on a run of those alone, and no run of mixed characters shows it.
WHITESPACE = [chr(code) for code in range(sys.maxunicode + 1) if chr(code).isspace()]
WHITESPACE_IDS = [f"U+{ord(char):04X}" for char in WHITESPACE]


@pytest.mark.parametrize("twin", TWINS, ids=TWIN_IDS)
@pytest.mark.parametrize("char", WHITESPACE, ids=WHITESPACE_IDS)
def test_a_run_of_any_one_whitespace_character_is_read_in_linear_time(
    twin: _Twin, char: str
) -> None:
    raw = "```" + char * RUN + "{"
    with _deadline(LIMIT):
        start = time.perf_counter()
        with pytest.raises(twin.error_cls):
            twin.module._extract_json(raw)
        elapsed = time.perf_counter() - start
    assert elapsed < LIMIT, (
        f"{twin.name}: {WHITESPACE_IDS[WHITESPACE.index(char)]}: {elapsed:.1f} s"
    )


@pytest.mark.parametrize("twin", TWINS, ids=TWIN_IDS)
def test_every_whitespace_character_is_stripped_from_a_bare_and_from_a_fenced_body(
    twin: _Twin,
) -> None:
    """The claim the fix rests on, by value: the characters the old pattern's ``\\s*`` skipped are
    the ones ``strip()`` removes, for the reply (``stripped = raw.strip()``, before the search) and
    for what the group captures. ``json.loads`` itself skips only four of the 29."""
    assert len(WHITESPACE) >= 29
    for char in WHITESPACE:
        assert twin.module._extract_json(char + '{"a": 1}' + char) == {"a": 1}, repr(char)
        fenced = "```json" + char + '{"a": 1}' + char + "```"
        assert twin.module._extract_json(fenced) == {"a": 1}, repr(char)


@pytest.mark.parametrize("twin", TWINS, ids=TWIN_IDS)
def test_a_run_at_the_very_end_of_a_reply_is_stripped_before_the_search(twin: _Twin) -> None:
    """Why the filing's description of the trigger was incomplete: the reply is stripped first, so
    a fence followed by a run and nothing else was never slow, even under the OLD pattern. This
    holds that, and with it the line (``stripped = raw.strip()``) the premise rests on."""
    raw = "```json" + " " * RUN
    with _pattern(twin.module, OLD_PATTERN), _deadline(LIMIT):
        start = time.perf_counter()
        with pytest.raises(twin.error_cls):
            twin.module._extract_json(raw)
        elapsed = time.perf_counter() - start
    assert elapsed < LIMIT, f"{twin.name}: {elapsed:.1f} s"


@pytest.mark.parametrize("twin", TWINS, ids=TWIN_IDS)
@pytest.mark.parametrize("gap", [" ", "\n", " \n", "\r\n", "\t"], ids=repr)
def test_a_fence_around_json_with_long_gaps_is_read_in_linear_time(twin: _Twin, gap: str) -> None:
    """The case the old pattern did not slow down (a closing fence ends the search at once) must
    not become the one that does: long gaps before and after the body, with prose around."""
    body = gap * RUN + '{"a": [1, 2]}' + gap * RUN
    raw = "Here you go:\n```json" + body + "```\nHope that helps."
    with _deadline(LIMIT):
        start = time.perf_counter()
        result = twin.module._extract_json(raw)
        elapsed = time.perf_counter() - start
    assert elapsed < LIMIT, f"{twin.name}: {gap!r}: {elapsed:.1f} s"
    assert result == {"a": [1, 2]}


@pytest.mark.parametrize("twin", TWINS, ids=TWIN_IDS)
def test_a_reply_that_is_all_backticks_is_read_in_linear_time(twin: _Twin) -> None:
    """A long run of backticks has a start at every position. On the shipped pattern the leftmost
    start matches at once (any later fence closes it), so this passes on the old pattern too: it
    pins that such a reply never becomes a slow path. Session 324's review found no mutant that
    only this test catches."""
    raw = "`" * RUN
    with _deadline(LIMIT):
        start = time.perf_counter()
        with pytest.raises(twin.error_cls):
            twin.module._extract_json(raw)
        elapsed = time.perf_counter() - start
    assert elapsed < LIMIT, f"{twin.name}: {elapsed:.1f} s"


@pytest.mark.parametrize("twin", TWINS, ids=TWIN_IDS)
def test_the_old_pattern_is_what_this_module_says_it_was(twin: _Twin) -> None:
    """The oracle below is only worth anything if it is slow where the docstring says: at 3,000
    characters (3% of ``RUN``, so this one is cheap) it takes a few tens of milliseconds, the new
    pattern well under one, and both say "no match". The fast side is the best of 25 reads: a
    stall can only make a read slower, and one stall in a single 26-microsecond read is the only
    way this ratio, about 2,000 undisturbed, could fall under 10."""
    raw = "```" + " " * 3_000
    assert OLD_PATTERN.search(raw) is None
    assert twin.module._CODE_FENCE.search(raw) is None
    old = _seconds(lambda: OLD_PATTERN.search(raw))
    new = min(_seconds(lambda: twin.module._CODE_FENCE.search(raw)) for _ in range(25))
    assert old > 10 * new, f"the oracle is not slower: old {old:.4f} s, new {new:.6f} s"


# --- result: the same value, or the same error, as before -----------------------------------------

TOKENS = [
    "```", "`", "json", " ", "\n", "\t", "\r\n", "\u00a0", '{"a": 1}', "[1]", "x",
    "```json", "\n```",
]  # fmt: skip


def _grid(max_tokens: int) -> Iterator[str]:
    """Every string of up to ``max_tokens`` tokens, in order of length."""
    for length in range(max_tokens + 1):
        for combo in itertools.product(TOKENS, repeat=length):
            yield "".join(combo)


def _random_corpus(count: int, seed: int) -> Iterator[str]:
    """``count`` strings of 5 to 14 tokens, the same every run."""
    rng = random.Random(seed)
    for _ in range(count):
        yield "".join(rng.choice(TOKENS) for _ in range(rng.randint(5, 14)))


def _corpus() -> list[str]:
    return list(_grid(4)) + list(_random_corpus(20_000, seed=3241))


@pytest.mark.parametrize("twin", TWINS, ids=TWIN_IDS)
def test_the_new_pattern_gives_the_old_answer_on_a_corpus(twin: _Twin) -> None:
    corpus = _corpus()
    with _pattern(twin.module, OLD_PATTERN):
        old = [_outcome(twin.module, raw) for raw in corpus]
    new = [_outcome(twin.module, raw) for raw in corpus]
    different = [(raw, o, n) for raw, o, n in zip(corpus, old, new, strict=True) if o != n]
    assert not different, f"{len(different)} of {len(corpus)} differ; first: {different[:3]!r}"

    # The corpus has to reach the code the pattern feeds, or agreement on it says nothing: a
    # fenced block that parsed, a fence that was found and held no JSON, and replies that never
    # opened one.
    def bare(raw: str) -> bool:
        try:
            json.loads(raw.strip())
        except ValueError:
            return False
        return True

    via_a_fence = sum(
        1
        for raw, outcome in zip(corpus, new, strict=True)
        if outcome[0] == "value" and not bare(raw)
    )
    found_no_json = sum(
        1
        for raw, outcome in zip(corpus, new, strict=True)
        if outcome[0] == "raised" and twin.module._CODE_FENCE.search(raw.strip())
    )
    never_opened = sum(
        1
        for raw, outcome in zip(corpus, new, strict=True)
        if outcome[0] == "raised" and "```" not in raw
    )
    # Measured at Session 324 over this corpus (50,941 strings): 2,099, 17,683 and 11,986. The
    # floors are about half of each, so a change of seed or tokens that starves a path is red.
    assert via_a_fence > 1_000, via_a_fence
    assert found_no_json > 8_000, found_no_json
    assert never_opened > 5_000, never_opened


@pytest.mark.parametrize("twin", TWINS, ids=TWIN_IDS)
def test_the_new_pattern_matches_where_the_old_one_did(twin: _Twin) -> None:
    """The pattern itself, not only what ``_extract_json`` makes of it: the same strings match,
    and what the group captures differs at most by the whitespace ``strip()`` removes."""
    for raw in _corpus():
        old = OLD_PATTERN.search(raw)
        new = twin.module._CODE_FENCE.search(raw)
        assert (old is None) == (new is None), repr(raw)
        if old is not None and new is not None:
            assert old.group(1).strip() == new.group(1).strip(), repr(raw)


FENCES: list[tuple[str, Any]] = [
    ('```json\n{"a": 1}\n```', {"a": 1}),
    ('```json{"a": 1}```', {"a": 1}),  # nothing between the tag and the body
    ('```{"a": 1}```', {"a": 1}),
    ('``` \n {"a": 1} \n ```', {"a": 1}),
    ('```json\r\n{"a": 1}\r\n```', {"a": 1}),
    ('```json\t{"a": 1}\t```', {"a": 1}),
    ('```\n\n\n{"a": 1}\n\n\n```', {"a": 1}),
    ('```json\u00a0{"a": 1}\u00a0```', {"a": 1}),  # no-break space: whitespace to both
    ('```json\x1c{"a": 1}\x1f```', {"a": 1}),  # so are the four separators U+001C to U+001F
    ('prose ```json\n{"a": 1}\n``` more ```json\n{"b": 2}\n```', {"a": 1}),  # the first block
    ('Sure:\n```json\n{"a": 1}\n```\nand\n```\n[1]\n```', {"a": 1}),
    ('```json\n{"a": "`x`"}\n```', {"a": "`x`"}),  # a body may hold backticks: one of them...
    ('```json\n{"a": "``"}\n```', {"a": "``"}),  # ...or two, which are not a closing fence
]


@pytest.mark.parametrize("twin", TWINS, ids=TWIN_IDS)
@pytest.mark.parametrize(("raw", "expected"), FENCES, ids=[repr(raw)[:40] for raw, _ in FENCES])
def test_fence_shapes_that_were_read_are_still_read(twin: _Twin, raw: str, expected: Any) -> None:
    assert twin.module._extract_json(raw) == expected
    with _pattern(twin.module, OLD_PATTERN):  # and the oracle agrees that this is what they gave
        assert twin.module._extract_json(raw) == expected


#: Replies whose fence is found and does not hold JSON, or that hold none: the error is the bare
#: reply's, before and after. The label is exactly ``json``, in lower case and with no space, so
#: ``JSON``, `` json``, ``jsonc``, ``json5``, ``js`` and ``python`` are part of the body, which is
#: then not JSON; and only a run of three backticks is a fence, not ``~~~``.
NOT_FENCES = [
    '```JSON\n{"a": 1}\n```',
    '``` json\n{"a": 1}\n```',
    '```jsonc\n{"a": 1}\n```',
    '```json5\n{"a": 1}\n```',
    '```js\n{"a": 1}\n```',
    '```python\n{"a": 1}\n```',
    '~~~json\n{"a": 1}\n~~~',
    '````json\n{"a": 1}\n```',
    '```json\n{"a": 1}\n``',
    '``json\n{"a": 1}\n```',
    "```\n```",
    "``````",
]


@pytest.mark.parametrize("twin", TWINS, ids=TWIN_IDS)
@pytest.mark.parametrize("raw", NOT_FENCES, ids=repr)
def test_replies_that_hold_no_readable_block_still_end_as_the_seams_error(
    twin: _Twin, raw: str
) -> None:
    with pytest.raises(twin.error_cls) as exc:
        twin.module._extract_json(raw)
    with _pattern(twin.module, OLD_PATTERN), pytest.raises(twin.error_cls) as old:
        twin.module._extract_json(raw)
    assert str(exc.value) == str(old.value)


# --- the helper -----------------------------------------------------------------------------------


@pytest.mark.skipif(not hasattr(signal, "SIGALRM"), reason="no SIGALRM on this platform")
def test_a_deadline_inside_a_deadline_leaves_the_outer_one_armed() -> None:
    """The first version cancelled the enclosing timer when an inner block ended, so the autouse
    minute held only until the first inner deadline (found by Session 324's review)."""
    with _deadline(30):
        with _deadline(2):
            pass
        remaining = signal.alarm(0)
    assert 0 < remaining <= 30, remaining


# --- the clients ----------------------------------------------------------------------------------


def test_a_reply_that_never_closes_its_fence_ends_as_the_seams_error_through_the_clients() -> None:
    """``_call_json`` (the intake agent's, which every interview call goes through) and
    ``_call_claude`` followed by the parse every data agent method does next."""
    reply = TextBlock(text="```json" + " " * RUN + "{", type="text")  # not a run at the very end
    intake, data_agent = _client_pair([reply])
    with _deadline(LIMIT):
        start = time.perf_counter()
        with pytest.raises(IntakeLLMError, match="non-JSON"):
            intake._call_json("system", "user")
        text = data_agent._call_claude("system", "user")
        with pytest.raises(LLMParseError, match="non-JSON"):
            da_client._extract_json(text)
        elapsed = time.perf_counter() - start
    assert elapsed < LIMIT, f"{elapsed:.1f} s"
