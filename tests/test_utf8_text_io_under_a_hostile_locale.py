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
_DROPPED = ("PYTHON", "PYTEST_", "COV_CORE", "COVERAGE", "LC_", "LANG", "MPC_PROBE")


def hostile_env(root: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(_DROPPED)}
    env.update(PYTHONUTF8="0", PYTHONCOERCECLOCALE="0", LC_ALL="C", PYTHONDONTWRITEBYTECODE="1")
    # The package under test, from `root`, whether or not it is also installed editable. A
    # PYTHONPATH the parent was given (an environment that provides its dependencies that way)
    # follows, AFTER the repo's own source: another checkout on it can never shadow `root`.
    inherited = [e for e in os.environ.get("PYTHONPATH", "").split(os.pathsep) if e]
    env["PYTHONPATH"] = os.pathsep.join(
        [str(root / "src"), str(root / "packages" / "data-agent" / "src"), *inherited]
    )
    return env


def _require_ascii_paths(*paths: Path) -> None:
    """The child runs with an ASCII filesystem encoding (Linux; macOS 3.11 too), so a path with a
    non-ASCII character reaches it surrogate-escaped and the failure names no encoding site: say
    so instead. Windows is exempt (its filesystem encoding is UTF-8 whatever LC_ALL says)."""
    if sys.platform == "win32":
        return
    bad = [str(p) for p in paths if not os.fsencode(p).isascii()]
    if bad:
        pytest.skip(
            "the hostile child has an ASCII filesystem encoding and cannot start under a path "
            f"with a non-ASCII character (set TMPDIR / move the checkout): {bad}"
        )


def run_child(root: Path, work: Path) -> dict[str, Any]:
    _require_ascii_paths(root, work, Path(sys.prefix), Path(sys.executable))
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
            pytest.skip(message + "; this Windows' default code page can encode the test text")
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
    assert outcome["hostile_after"], "an import changed the locale: this case ran as UTF-8"


def test_this_module_and_its_child_hold_no_non_ascii_character() -> None:
    # Built with chr(), never typed: both files then read identically through any tool under
    # any locale (a plain Path.read_text() of them under the very default tested here included).
    for path in (Path(__file__), CHILD):
        assert path.read_bytes().isascii(), path.name


# The proof that the cases can FAIL, not only pass: a copy of the shipped tree with an encoding put
# back, run through the same child. SITES is every fixed site a case can reach, named by its text,
# so a fix that moves one makes the test say so ("the fix no longer reads ...") instead of passing
# on a tree it no longer describes. Two tests use it: each of SAMPLED alone must turn red exactly
# the one case that reaches it; and ALL of them together must turn every case red, which proves
# no case can be gutted to a no-op unnoticed (the sampled six alone left nine such cases).
# Not here, and held by the structural guard alone: the writes of ``json.dumps`` text (ASCII, so
# no default can refuse them), the swallowed ``--version`` probes, and the example scripts.
S = "src/model_project_constructor/"
DA = "packages/data-agent/src/model_project_constructor_data_agent/"
# The two OpenCode clients carry the same block; their ``--version`` probe is indented further, so
# this text (16 spaces) is the ``_run`` call only.
PIPE = '                encoding="utf-8",\n                timeout=self._timeout,'
PIPE_REVERTED = "                timeout=self._timeout,"
SITES = [
    # (id, the one case that reaches it, file, text the fix wrote, what a revert puts back)
    ("save", "checkpoints.save", S + "orchestrator/checkpoints.py",
     'envelope.model_dump_json(indent=2), encoding="utf-8")',
     "envelope.model_dump_json(indent=2))"),
    ("save-result", "checkpoints.save_result", S + "orchestrator/checkpoints.py",
     'model.model_dump_json(indent=2), encoding="utf-8")', "model.model_dump_json(indent=2))"),
    ("load", "checkpoints.load", S + "orchestrator/checkpoints.py",
     'path.read_text(encoding="utf-8")', "path.read_text()"),
    ("inventory", "adapters.load_curated_inventory", S + "orchestrator/adapters.py",
     'path.read_text(encoding="utf-8")', "path.read_text()"),
    ("yaml-fixture", "intake.cli.fixture_read+report_write", S + "agents/intake/fixture.py",
     'p.read_text(encoding="utf-8")', "p.read_text()"),
    ("website-intake", "website.cli.intake_read", S + "agents/website/cli.py",
     'intake.read_text(encoding="utf-8")', "intake.read_text()"),
    ("website-data", "website.cli.data_read", S + "agents/website/cli.py",
     'data.read_text(encoding="utf-8")', "data.read_text()"),
    ("request", "data_agent.cli.run:request_read+report_write", DA + "cli.py",
     'json.loads(path.read_text(encoding="utf-8"))', "json.loads(path.read_text())"),
    ("fixture-intake", "run_pipeline.load_intake_fixture", "scripts/run_pipeline.py",
     'IntakeReport.model_validate_json(path.read_text(encoding="utf-8"))',
     "IntakeReport.model_validate_json(path.read_text())"),
    ("fixture-data", "run_pipeline.load_data_fixture", "scripts/run_pipeline.py",
     'DataReport.model_validate_json(path.read_text(encoding="utf-8"))',
     "DataReport.model_validate_json(path.read_text())"),
    ("resume-read", "run_pipeline._handle_already_complete", "scripts/run_pipeline.py",
     'json.loads(result_path.read_text(encoding="utf-8"))',
     "json.loads(result_path.read_text())"),
    ("scaffold-template", "website.templates.data_loading.read_sql",
     S + "agents/website/templates.py",
     r"""'    return path.read_text(encoding="utf-8")\n'""",
     r'''"    return path.read_text()\n"'''),
    ("intake-pipe", "intake.opencode_client._run:text=True",
     S + "agents/intake/opencode_client.py", PIPE, PIPE_REVERTED),
    ("data-agent-pipe", "data_agent.opencode_client._run:text=True",
     DA + "opencode_client.py", PIPE, PIPE_REVERTED),
]  # fmt: skip
SAMPLED = {"save", "load", "resume-read", "intake-pipe", "data-agent-pipe", "scaffold-template"}
# A case that no encoding mutation can turn red: it only asserts the ASCII write still works.
PINS = {"data_agent.cli.discover:inventory_write"}


def _mutated_tree(tmp_path: Path, sites: list[tuple[str, str, str, str, str]]) -> Path:
    """A copy of the shipped tree with each site's fixed text replaced by its reverted text."""
    root = tmp_path / "tree"
    for part in ("src", "packages/data-agent/src", "scripts", "tests/fixtures"):
        shutil.copytree(
            REPO / part, root / part, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
        )
    for _id, _case, path, fixed, reverted in sites:
        target = root / path
        target.chmod(target.stat().st_mode | 0o200)  # a read-only checkout copies read-only
        text = target.read_bytes().decode("utf-8")
        assert text.count(fixed) == 1, f"the fix no longer reads {fixed!r}: update SITES"
        target.write_bytes(text.replace(fixed, reverted).encode("utf-8"))
    return root


def _red(result: dict[str, Any]) -> set[str]:
    return {name for name, outcome in result["cases"].items() if not outcome["ok"]}


@pytest.mark.parametrize("site", [s for s in SITES if s[0] in SAMPLED], ids=lambda s: s[0])
def test_putting_one_encoding_back_turns_red_exactly_the_case_that_reaches_it(
    tmp_path: Path, site: tuple[str, str, str, str, str]
) -> None:
    result = run_child(_mutated_tree(tmp_path, [site]), tmp_path)
    assert _red(result) == {site[1]}


def test_every_case_can_fail(tmp_path: Path) -> None:
    result = run_child(_mutated_tree(tmp_path, SITES), tmp_path)
    assert _red(result) == {site[1] for site in SITES}
    assert sorted(result["cases"]) == sorted({s[1] for s in SITES} | PINS)
