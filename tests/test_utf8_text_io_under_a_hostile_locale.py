"""Shipped text-file I/O names its encoding: held under a locale whose default is NOT UTF-8.

Why a subprocess. ``open()``'s default encoding is fixed when the interpreter starts (from the
locale, or UTF-8 mode), so no in-process monkeypatch can stand in for it: a patched default
exercises the patch, not the shipped call. The parent therefore starts ONE fresh interpreter
(``tests/_utf8_probe_child.py``) with ``PYTHONUTF8=0 PYTHONCOERCECLOCALE=0 LC_ALL=C``, and that
child runs every case and reports one JSON object. One child, not one per case, because the
imports dominate its cost; a case failing does not stop the next.

Why those three variables. ``LC_ALL=C`` makes the locale ASCII. Since Python 3.7 the C locale
is otherwise rescued twice: PEP 538 coerces it to C.UTF-8 (``PYTHONCOERCECLOCALE=0`` turns that
off) and PEP 540 switches on UTF-8 mode (``PYTHONUTF8=0`` turns that off, and also overrides a
developer's own ``PYTHONUTF8=1``). Python 3.15 makes UTF-8 the default (PEP 686) and keeps
``PYTHONUTF8=0`` as the way back, so this harness stays meaningful there.

What it must never do is pass because the child quietly ran as UTF-8 -- the harness would then
prove nothing. The child therefore PROBES its own default (a write of U+2192 must be refused, a
read of UTF-8 bytes must not come back equal) and the ``probe`` fixture FAILS the whole module
when it does not, rather than skipping: the one exception is Windows, where ``LC_ALL`` does
nothing and a machine set to the "Use Unicode UTF-8" code page really cannot be made hostile.

ASCII is a sufficient detector. Under any other non-UTF-8 locale (cp1252, ISO-8859-1) a site
that omits ``encoding=`` fails on a subset of what it fails on here, or corrupts silently; it
never fails where ASCII passes. The cases judge a write by the file's BYTES, never by reading
it back with the same default, because a cp1252 write and read agree with each other and are
still not UTF-8.

What it cannot see: a write whose text is pure ASCII anyway (``json.dumps`` with its default
``ensure_ascii=True``). Those routes are listed as ``*_write`` below so they stay exercised, but
they cannot turn red today; the structural guard is what holds them.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
CHILD = Path(__file__).with_name("_utf8_probe_child.py")

# Hand-declared, and compared with what the child reports, so a case dropped from the child
# (or a rename) is a failure rather than a smaller module.
CASES = [
    "checkpoints.save",
    "checkpoints.save_result",
    "checkpoints.load",
    "adapters.load_curated_inventory",
    "intake.cli.fixture_read+report_write",
    "website.cli.intake_read",
    "website.cli.data_read",
    "data_agent.cli.run:request_read+report_write",
    "data_agent.cli.discover:inventory_write",
    "run_pipeline.load_intake_fixture",
    "run_pipeline.load_data_fixture",
    "run_pipeline._handle_already_complete",
    "website.templates.data_loading.read_sql",
    "intake.opencode_client._run:text=True",
    "data_agent.opencode_client._run:text=True",
]

# A variable the child must not inherit: the locale family would undo the harness, PYTHON*
# would re-point the interpreter (PYTHONPATH and PYTHONHOME leak a developer's source tree),
# and the test runner's own variables would start coverage or pytest inside the child.
_DROPPED = ("PYTHON", "PYTEST_", "COV_CORE", "COVERAGE", "LC_", "LANG")


def hostile_env(root: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(_DROPPED)}
    env.update(PYTHONUTF8="0", PYTHONCOERCECLOCALE="0", LC_ALL="C", PYTHONDONTWRITEBYTECODE="1")
    # The package under test, from `root`, whether or not it is also installed editable.
    env["PYTHONPATH"] = os.pathsep.join(
        [str(root / "src"), str(root / "packages" / "data-agent" / "src")]
    )
    return env


def run_child(root: Path, work: Path) -> dict[str, Any]:
    report = work / "report.json"
    done = subprocess.run(  # bytes in and out: the parent's own locale must not be involved
        [sys.executable, str(CHILD), str(root), str(work / "w"), str(report)],
        env=hostile_env(root),
        capture_output=True,
        timeout=300,
        check=False,
    )
    tail = done.stderr.decode("utf-8", "replace")[-3000:]
    if done.returncode != 0 or not report.exists():
        pytest.fail(f"probe child exited {done.returncode} without a report:\n{tail}")
    result: dict[str, Any] = json.loads(report.read_bytes().decode("ascii"))
    canary = result["canary"]
    if not all(Path(o).resolve().is_relative_to(root.resolve()) for o in canary["origin"]):
        pytest.fail(f"the child imported the package from outside {root}: {canary['origin']}")
    if not (canary["write_refused"] and canary["read_mangled"]):
        message = (
            "the child's default text encoding is not hostile (default_encoding="
            f"{canary['default_encoding']!r}, utf8_mode={canary['utf8_mode']}, "
            f"python {canary['version']}): every case below would pass vacuously"
        )
        if sys.platform == "win32":
            pytest.skip(message + "; this Windows is set to a UTF-8 system code page")
        pytest.fail(message)
    return result


@pytest.fixture(scope="module")
def probe(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return run_child(REPO, tmp_path_factory.mktemp("hostile"))


def test_the_child_ran_exactly_the_declared_cases(probe: dict[str, Any]) -> None:
    assert sorted(probe["cases"]) == sorted(CASES)


@pytest.mark.parametrize("case", CASES)
def test_shipped_text_io_survives_a_non_utf8_default(probe: dict[str, Any], case: str) -> None:
    outcome = probe["cases"][case]
    assert outcome["ok"], outcome["error"]


def test_this_module_and_its_child_hold_no_non_ascii_character() -> None:
    # Built with chr(), never typed: both files then read identically through any tool under
    # any locale (a plain Path.read_text() of them under the very default tested here included).
    for path in (Path(__file__), CHILD):
        assert path.read_bytes().isascii(), path.name


# The proof that the cases can FAIL, not only pass: a copy of the shipped tree with ONE site's
# encoding put back, run through the same child. Each mutant must turn red exactly the case that
# reaches that site. The sites are named by their text, so a fix that moves one makes this test
# say so ("did not apply") instead of passing on a tree it no longer describes.
S = "src/model_project_constructor/"
DA = "packages/data-agent/src/model_project_constructor_data_agent/"
# The two OpenCode clients carry the same block; their ``--version`` probe is indented further, so
# this text (16 spaces) is the ``_run`` call only.
PIPE = '                encoding="utf-8",\n                timeout=self._timeout,'
PIPE_REVERTED = "                timeout=self._timeout,"
MUTANTS = [
    # (id, file, text the fix wrote, what a revert puts back, the one case that must go red)
    ("save", S + "orchestrator/checkpoints.py",
     'envelope.model_dump_json(indent=2), encoding="utf-8")',
     "envelope.model_dump_json(indent=2))", "checkpoints.save"),
    ("load", S + "orchestrator/checkpoints.py",
     'path.read_text(encoding="utf-8")', "path.read_text()", "checkpoints.load"),
    ("resume-read", "scripts/run_pipeline.py",
     'json.loads(result_path.read_text(encoding="utf-8"))',
     "json.loads(result_path.read_text())", "run_pipeline._handle_already_complete"),
    ("intake-pipe", S + "agents/intake/opencode_client.py", PIPE, PIPE_REVERTED,
     "intake.opencode_client._run:text=True"),
    ("data-agent-pipe", DA + "opencode_client.py", PIPE, PIPE_REVERTED,
     "data_agent.opencode_client._run:text=True"),
    ("scaffold-template", S + "agents/website/templates.py",
     r"""'    return path.read_text(encoding="utf-8")\n'""",
     r'''"    return path.read_text()\n"''', "website.templates.data_loading.read_sql"),
]  # fmt: skip


@pytest.mark.parametrize(
    ("path", "fixed", "reverted", "expected"),
    [pytest.param(*m[1:], id=m[0]) for m in MUTANTS],
)
def test_putting_one_encoding_back_turns_red_exactly_the_case_that_reaches_it(
    tmp_path: Path, path: str, fixed: str, reverted: str, expected: str
) -> None:
    root = tmp_path / "tree"
    for part in ("src", "packages/data-agent/src", "scripts", "tests/fixtures"):
        shutil.copytree(
            REPO / part, root / part, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
        )
    target = root / path
    text = target.read_bytes().decode("utf-8")
    assert text.count(fixed) == 1, f"the fix no longer reads {fixed!r}: update MUTANTS"
    target.write_bytes(text.replace(fixed, reverted).encode("utf-8"))
    result = run_child(root, tmp_path)
    red = {name for name, outcome in result["cases"].items() if not outcome["ok"]}
    assert red == {expected}
