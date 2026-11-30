"""The SQL sweep, driven by the real client, scores a reply of the wrong shape as a miss.

``tests/eval/test_sql_sweep.py`` drives the sweep with a fake runner that raises ``LLMParseError``
by fiat. This file drives it with the real ``AnthropicLLMClient`` over a faked SDK, so what is held
is the join: a model reply that is JSON of the wrong shape (a key the model left out) used to leave
the client as a bare ``KeyError`` ("A bare ``KeyError`` ... aborts the whole sweep",
``BACKLOG.md``, filed by Session 221), which the sweep's retry policy does not catch, so it aborted
a run that may have been hours in. It ends as ``LLMParseError`` now (Session 321), which the sweep
retries and then scores a miss: the denominator never shrinks and the run goes on.

The shapes of reply and what each builder does with them are held in
``tests/data_agent_package/test_wrong_shape_replies.py``; this is the one consumer that decides
whether the class matters to a measurement.
"""

from __future__ import annotations

import json
import types
from typing import Any

from anthropic.types import TextBlock
from model_project_constructor_data_agent.anthropic_client import AnthropicLLMClient
from model_project_constructor_data_agent.db import ReadOnlyDB

from tests.eval.eval_corpus import load_sql_cases
from tests.eval.sql_sweep import sweep_sql_capabilities

GOOD_PRIMARY = {
    "name": "q1",
    "sql": "SELECT 1",
    "purpose": "p",
    "expected_row_count_order": "tens",
}


def _client(replies: list[str]) -> AnthropicLLMClient:
    """The real client over a faked SDK that answers each call with the next reply."""

    def create(**_kwargs: Any) -> Any:
        return types.SimpleNamespace(
            content=[TextBlock(text=replies.pop(0), type="text")], stop_reason=None
        )

    sdk = types.SimpleNamespace(messages=types.SimpleNamespace(create=create))
    return AnthropicLLMClient(client=sdk)


def _one_case() -> list[Any]:
    return [c for c in load_sql_cases() if c.kind == "primary"][:1]


def test_a_primary_reply_missing_a_key_costs_samples_it_does_not_abort_the_run(
    seeded_pc_db: ReadOnlyDB,
) -> None:
    """Two samples, each answered with an element that lacks every key but ``name``: each is a
    ``LLMParseError`` on every attempt (three attempts at the default retry bound), so each is
    scored a miss on all three measures, and the run returns."""
    replies = [json.dumps([{"name": "q1"}])] * 6  # 2 samples x 3 attempts
    result = sweep_sql_capabilities(_one_case(), _client(replies), seeded_pc_db, n_samples=2)
    assert result.parse_failures == 2
    assert result.parse_results == [False, False]
    assert result.exec_results == [False, False]
    assert result.qc_results == [False, False]
    assert result.excluded_transient == 0, "a parse error is scored, never excluded"
    assert result.transient_retries == 4, "each sample retried twice, as for any LLMParseError"
    assert replies == [], "every attempt reached the client"


def test_a_quality_check_reply_missing_a_key_scores_only_the_quality_check(
    seeded_pc_db: ReadOnlyDB,
) -> None:
    """The primary query is fine and executes; the checks reply lacks ``expectation``. That is one
    QC miss and leaves the sample's parse and exec observations as they were."""
    primary = json.dumps([GOOD_PRIMARY])
    bad_qc = json.dumps([[{"check_name": "c", "check_sql": "SELECT 1"}]])
    replies = [primary, bad_qc, bad_qc, bad_qc]  # the QC call is retried twice
    result = sweep_sql_capabilities(_one_case(), _client(replies), seeded_pc_db, n_samples=1)
    assert result.parse_results == [True]
    assert result.exec_results == [True]
    assert result.qc_results == [False]
    assert result.parse_failures == 0
    assert result.excluded_transient == 0
    assert result.transient_retries == 2
    assert replies == []


def test_a_primary_reply_that_holds_no_object_is_a_miss_too(
    seeded_pc_db: ReadOnlyDB,
) -> None:
    """The other half of the class change: not a missing key but an element that is not an object
    (the old builder's ``TypeError``: here an array holding a text where an object belongs)."""
    replies = [json.dumps(["not an object"])] * 3
    result = sweep_sql_capabilities(_one_case(), _client(replies), seeded_pc_db, n_samples=1)
    assert result.parse_failures == 1
    assert result.parse_results == [False]
    assert result.exec_results == [False]
    assert result.qc_results == [False]
    assert result.excluded_transient == 0
    assert result.transient_retries == 2
    assert replies == []


def test_a_primary_reply_holding_a_lone_surrogate_is_a_miss_too(
    seeded_pc_db: ReadOnlyDB,
) -> None:
    """Session 325. A text no writer takes (half an emoji, ``chr(0xD800)``) used to be built into
    the spec, and the next prompt, which echoes it, was refused by the SDK as a bare
    ``UnicodeEncodeError`` for some fields: not a class the sweep retries, so a run that may have
    been hours in aborted. The builder refuses it as ``LLMParseError`` now, so it is retried and
    scored a miss like any other reply the model got wrong."""
    bad = {**GOOD_PRIMARY, "purpose": "p" + chr(0xD800)}
    replies = [json.dumps([bad])] * 6  # 2 samples x 3 attempts
    result = sweep_sql_capabilities(_one_case(), _client(replies), seeded_pc_db, n_samples=2)
    assert result.parse_failures == 2
    assert result.parse_results == [False, False]
    assert result.excluded_transient == 0, "a parse error is scored, never excluded"
    assert result.transient_retries == 4
    assert replies == [], "every attempt reached the client"


def test_a_quality_check_reply_holding_a_lone_surrogate_scores_only_the_quality_check(
    seeded_pc_db: ReadOnlyDB,
) -> None:
    primary = json.dumps([GOOD_PRIMARY])
    bad_qc = json.dumps(
        [[{"check_name": "c", "check_sql": "SELECT 1", "expectation": "e" + chr(0xDC00)}]]
    )
    replies = [primary, bad_qc, bad_qc, bad_qc]
    result = sweep_sql_capabilities(_one_case(), _client(replies), seeded_pc_db, n_samples=1)
    assert result.parse_results == [True]
    assert result.exec_results == [True]
    assert result.qc_results == [False]
    assert result.excluded_transient == 0
    assert result.transient_retries == 2
    assert replies == []
