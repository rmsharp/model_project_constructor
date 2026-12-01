"""Shipped code that reads or writes TEXT names its encoding.

Python up to 3.14 opens a text stream with the *locale's* encoding when ``encoding=`` is left out:
UTF-8 on a developer's Mac or an Ubuntu runner, cp1252 on Windows, ASCII under ``LC_ALL=C`` with
``PYTHONUTF8=0`` (without that variable Python 3.7+ rescues the C locale into UTF-8 mode). The
failure cannot be reproduced where the code is written, so this module reads the SOURCE and is
therefore locale-independent: it fails on a call that opens a text stream without naming UTF-8.

The rule, per call (``ast``; a keyword ``encoding=`` is required, a positional one is not accepted):

* ``open`` / ``io.open`` / ``codecs.open`` / ``os.fdopen`` / ``NamedTemporaryFile`` /
  ``TemporaryFile`` / ``SpooledTemporaryFile`` / ``gzip|bz2|lzma.open``: text mode, i.e. no ``b``
  in the mode (a mode that is not a string literal fails closed);
* ``<receiver>.open(...)`` (``Path.open``) unless the receiver is on ``NOT_A_TEXT_FILE``;
* ``<receiver>.read_text(...)`` / ``.write_text(...)``: ATTRIBUTE calls only, because a bare
  ``read_text(...)`` is a helper somebody defined and ``importlib.resources.read_text`` defaults
  to UTF-8 (a bare reference such as ``map(Path.read_text, ...)`` fails closed);
* ANY call that passes ``text=True`` or ``universal_newlines=True``, whatever its name: that is how
  the OpenCode clients reach ``subprocess.run`` through the injected ``self._runner``;
  ``subprocess.*(errors=...)`` alone is text mode too;
* ``logging.*FileHandler``, ``logging.basicConfig(filename=...)``, ``fileinput.input``,
  ``io.TextIOWrapper``, and ``os.popen`` (which cannot name an encoding at all).

The keyword must be a literal that names the UTF-8 codec (``codecs.lookup`` decides, so
``"utf-8"``, ``"UTF-8"`` and ``"utf8"`` pass). ``encoding=None``, ``"utf-8-sig"`` (it writes a
BOM), ``"locale"``, ``""`` and every other codec fail: a call that names the WRONG encoding is the
same defect with a reassuring keyword on it. ``encoding=<variable>`` is trusted. ``**kwargs`` fails
closed.

What it does NOT see (each pinned below as a strict xfail, so a widening of the rule is a visible
edit): ``getattr(path, "read_text")``, an alias made by assignment (``rt = path.read_text``, seen
only as a reference), ``configparser.ConfigParser().read(path)``, a callee imported ``as`` another
name, a variable ``text=`` on a call that is not spelled ``subprocess.<run|Popen|...>`` (``from
subprocess import run``, ``import subprocess as sp``, ``self._runner(..., universal_newlines=f)``),
and anything outside ``SCAN_ROOTS``: ``tests/`` (about 150 sites, out of scope by ruling) and
``methodology/*.py`` (synced third-party scripts, decision D1: fix upstream, never here). It reads
the working tree, so an untracked scratch ``.py`` under a scan root is red on the author's machine
and green in CI, as a stale ``out/`` would be (skipped by name for that reason). It guards against
the accidental next call, not an adversary. It also cannot see Python written inside a string
literal: that is the second arm, which drives the website agent itself over every tier fixture and
both CI platforms and applies the same rule to everything it commits.
"""

from __future__ import annotations

import ast
import codecs
import pathlib
import re
import sys
from dataclasses import dataclass

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
#: The shipped trees: what CI lints (``ruff check src/ tests/ packages/ scripts/``) except
#: ``tests/`` (out of scope), plus the runnable examples.
SCAN_ROOTS = ("src", "packages", "scripts", "examples")
#: ``examples/*/out/`` is gitignored build output: present on the author's machine, absent in CI.
SKIPPED_PARTS = {".venv", "venv", "node_modules", "build", "dist", "site-packages", "__pycache__",
                 "out"}
#: Files that must be reached, so a mistyped root or skip rule fails instead of passing vacuously.
KNOWN_FILES = {
    "src/model_project_constructor/orchestrator/checkpoints.py",
    "src/model_project_constructor/agents/website/cli.py",
    "src/model_project_constructor/agents/intake/opencode_client.py",
    "packages/data-agent/src/model_project_constructor_data_agent/cli.py",
    "packages/data-agent/src/model_project_constructor_data_agent/opencode_client.py",
    "scripts/run_pipeline.py",
    "examples/larkspur_mutual/run_example.py",
}

#: callee -> (position of ``mode``, mode when absent). Dotted names are matched whole, so that
#: ``webbrowser.open`` and ``archive.open`` are not mistaken for the builtin.
_OPENERS: dict[str, tuple[int, str]] = {
    "open": (1, "r"), "io.open": (1, "r"), "codecs.open": (1, "r"), "os.fdopen": (1, "r"),
    "gzip.open": (1, "rb"), "bz2.open": (1, "rb"), "lzma.open": (1, "rb"),
}
#: ``tempfile`` classes are matched by their last name, imported bare or not.
_TEMPFILES: dict[str, tuple[int, str]] = {
    "NamedTemporaryFile": (0, "w+b"), "TemporaryFile": (0, "w+b"),
    "SpooledTemporaryFile": (1, "w+b"),
}
#: ``<name>.open(...)`` that is not a text file, or not a file: the one place a new false
#: positive is resolved (a per-occurrence entry, never a whole-file exemption).
NOT_A_TEXT_FILE = {"webbrowser", "os", "tarfile", "zipfile", "Image", "PIL", "ZipFile", "TarFile"}
_LOG_HANDLERS = {"FileHandler", "RotatingFileHandler", "TimedRotatingFileHandler",
                 "WatchedFileHandler"}
_SUBPROCESS = {"run", "Popen", "check_output", "check_call", "call"}
_NOT_TEXT_FLAG = {"mkstemp", "mkdtemp"}  # ``tempfile.mkstemp(text=True)`` is not a decoder


@dataclass(frozen=True)
class Finding:
    label: str
    line: int
    what: str

    def __str__(self) -> str:
        return f'{self.label}:{self.line}: {self.what}: pass encoding="utf-8" (or open in binary)'


def _dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value) or '<expr>'}.{node.attr}"
    return ""


def _keyword(call: ast.Call, name: str) -> ast.keyword | None:
    return next((k for k in call.keywords if k.arg == name), None)


def _is_constant(node: ast.expr, *values: object) -> bool:
    return isinstance(node, ast.Constant) and any(node.value is v for v in values)


def _encoding_verdict(call: ast.Call) -> str | None:
    """None when the call names UTF-8 (a variable is trusted); otherwise what is wrong."""
    keyword = _keyword(call, "encoding")
    if keyword is None or _is_constant(keyword.value, None):
        return "names no encoding"
    value = keyword.value
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        try:
            named = codecs.lookup(value.value).name
        except LookupError:
            named = None
        if named != "utf-8":
            return f"names encoding={value.value!r}, which is not UTF-8"
    return None


def _mode(call: ast.Call, position: int, default: str) -> str | None:
    """The literal mode; ``default`` when absent; None when it is not a string literal."""
    node: ast.expr | None = call.args[position] if len(call.args) > position else None
    if node is None and (keyword := _keyword(call, "mode")) is not None:
        node = keyword.value
    if node is None:
        return default
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _asks_for_text(call: ast.Call, tail: str, head: str) -> bool:
    """``text=True`` (a literal: ``TextBlock(text=body)`` and ``Response(text=...)`` are content,
    not a mode), or, on a ``subprocess`` call, any truthy ``text``/``universal_newlines``."""
    subprocess_call = head == "subprocess" and tail in _SUBPROCESS
    for name in ("text", "universal_newlines"):
        keyword = _keyword(call, name)
        if keyword is None:
            continue
        if _is_constant(keyword.value, True) or (
            subprocess_call and not _is_constant(keyword.value, False, None)
        ):
            return True
    return subprocess_call and _keyword(call, "errors") is not None


def _opens_text(call: ast.Call, dotted: str, tail: str, head: str) -> str | None:
    """A description when this call opens a text stream, else None."""
    if dotted in _OPENERS:
        position, default = _OPENERS[dotted]
    elif tail in _TEMPFILES:
        position, default = _TEMPFILES[tail]
    elif isinstance(call.func, ast.Attribute) and tail == "open" and head not in NOT_A_TEXT_FILE:
        position, default = 0, "r"  # Path.open(mode='r', ...): mode comes first
    else:
        return None
    mode = _mode(call, position, default)
    if mode is not None and "b" in mode:
        return None
    return f"{dotted}() opening text ({'mode is not a literal' if mode is None else repr(mode)})"


def unnamed_encodings(source: str, label: str) -> list[Finding]:
    tree = ast.parse(source, filename=label)
    called = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    found: list[Finding] = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute) and node.attr in {"read_text", "write_text"}
                and id(node) not in called):
            what = f".{node.attr} used as a value names no encoding"
            found.append(Finding(label, node.lineno, what))
        if not isinstance(node, ast.Call):
            continue
        dotted = _dotted(node.func)
        tail = dotted.rsplit(".", 1)[-1]
        head = dotted.split(".", 1)[0] if "." in dotted else ""
        site: str | None = None
        if isinstance(node.func, ast.Attribute) and tail in {"read_text", "write_text"}:
            if "resources" not in dotted.split("."):  # importlib.resources.read_text: UTF-8
                site = f".{tail}()"
        elif dotted == "os.popen":
            site = "os.popen()"
        elif dotted == "io.TextIOWrapper" or tail == "TextIOWrapper":
            site = f"{dotted}()"
        elif tail in _LOG_HANDLERS or (tail == "basicConfig" and _keyword(node, "filename")):
            site = f"{dotted}() (it writes a log file)"
        elif dotted in {"fileinput.input", "fileinput.FileInput"}:
            mode = _mode(node, 99, "r")  # keyword-only in the stdlib
            site = None if mode is not None and "b" in mode else f"{dotted}()"
        else:
            site = _opens_text(node, dotted, tail, head)
            if site is None and tail not in _NOT_TEXT_FLAG and _asks_for_text(node, tail, head):
                site = f"{dotted or '<call>'}() in text mode"
        if site is None:
            continue
        verdict = "cannot name an encoding" if dotted == "os.popen" else _encoding_verdict(node)
        if verdict is None:
            continue
        if verdict == "names no encoding" and any(k.arg is None for k in node.keywords):
            verdict += " (a **kwargs may hide it: fails closed)"
        found.append(Finding(label, node.lineno, f"{site} {verdict}"))
    return sorted(found, key=lambda f: (f.line, f.what))


def scan_paths() -> list[pathlib.Path]:
    return sorted(
        path
        for root in SCAN_ROOTS
        for path in (REPO_ROOT / root).rglob("*.py")
        if path.is_file() and not SKIPPED_PARTS & set(path.relative_to(REPO_ROOT).parts)
    )


def scan_tree() -> list[Finding]:
    found: list[Finding] = []
    for path in scan_paths():
        label = path.relative_to(REPO_ROOT).as_posix()
        found += unnamed_encodings(path.read_bytes().decode("utf-8"), label)
    return found


# --------------------------------------------------------------------------- the tree ----------


def test_the_scan_reaches_the_files_that_matter() -> None:
    reached = {p.relative_to(REPO_ROOT).as_posix() for p in scan_paths()}
    assert reached >= KNOWN_FILES, sorted(KNOWN_FILES - reached)


def test_a_gitignored_build_output_directory_is_not_scanned(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``examples/*/out/`` holds the last local run's generated project: on the author's machine
    only. A scan that read it would be red there and green in CI, so ``out`` is skipped by name."""
    for name in ("examples/demo/run.py", "examples/demo/out/project/generated.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"x = 1\n")
    monkeypatch.setattr(sys.modules[__name__], "REPO_ROOT", tmp_path)
    assert [p.relative_to(tmp_path).as_posix() for p in scan_paths()] == ["examples/demo/run.py"]


def test_shipped_text_io_names_its_encoding() -> None:
    found = scan_tree()
    assert not found, "\n" + "\n".join(map(str, found))


# --------------------------------------------------------------------------- generated code ----

_QMD_PYTHON = re.compile(r"^```\{python[^}]*\}\n(.*?)^```", re.DOTALL | re.MULTILINE)


#: The three tier fixtures differ in what the scaffold emits (only tier 1 sets
#: ``uses_protected_attributes``, which adds the fairness module, its audit notebook and its tests)
#: and the two CI platforms differ in the pipeline files, so the arm drives the agent over all six.
_TIER_FIXTURES = ("subrogation_intake", "tier1_intake", "tier2_intake")
_CI_PLATFORMS = ("gitlab", "github")


def _generated_python() -> dict[str, str]:
    """Every Python source the scaffold commits: ``.py`` files and Quarto python chunks.

    Drives the real ``WebsiteAgent`` into a ``FakeRepoClient`` rather than calling the template
    builders by hand: a hand-picked builder list silently misses the next builder (the first
    version of this arm called two of four and never rendered the fairness scaffold).
    """
    from model_project_constructor.agents.website.agent import WebsiteAgent
    from model_project_constructor.agents.website.fake_client import FakeRepoClient
    from model_project_constructor.schemas.v1.data import DataReport
    from model_project_constructor.schemas.v1.intake import IntakeReport
    from model_project_constructor.schemas.v1.repo import RepoTarget

    fixtures = REPO_ROOT / "tests" / "fixtures"
    data = DataReport.model_validate_json((fixtures / "sample_datareport.json").read_bytes())
    sources: dict[str, str] = {}
    for name in _TIER_FIXTURES:
        intake = IntakeReport.model_validate_json((fixtures / f"{name}.json").read_bytes())
        target = RepoTarget(host_url="https://fake.example", namespace="ns",
                            project_name_hint=intake.session_id, visibility="private")
        for platform in _CI_PLATFORMS:
            client = FakeRepoClient()
            result = WebsiteAgent(client, ci_platform=platform).run(intake, data, target)  # type: ignore[arg-type]
            assert result.status == "COMPLETE", (name, platform, result.failure_reason)
            for project in client.projects.values():
                for path, text in project.files.items():
                    if path.endswith(".py"):
                        sources[f"{name}/{platform}/{path}"] = text
                    elif path.endswith(".qmd"):
                        for index, chunk in enumerate(_QMD_PYTHON.findall(text)):
                            sources[f"{name}/{platform}/{path}[chunk {index}]"] = chunk
    return sources


def test_the_generated_project_names_its_encoding() -> None:
    sources = _generated_python()
    assert any(p.endswith("data_loading.py") for p in sources), "the scaffold moved: update me"
    assert any("[chunk" in p for p in sources), "no Quarto python chunk found: the extractor broke"
    # Tier 1 is the only fixture that emits the fairness module: if it vanishes, the arm has
    # stopped reaching the builders the first version missed.
    assert any(p.startswith("tier1_intake/") and p.endswith("fairness/audit.py") for p in sources)
    assert any(p.startswith("tier1_intake/") and "fairness_audit.qmd[chunk" in p for p in sources)
    found = [f for path, text in sources.items() for f in unnamed_encodings(text, path)]
    assert not found, "\n" + "\n".join(map(str, found))


# --------------------------------------------------------------------------- the rule itself ---
# One snippet per way the rule can be wrong. FLAGGED must be found; CLEAN must not be.

FLAGGED = {
    "open": "open(p)",
    "open-w": "open(p, 'w')",
    "open-mode-kw": "open(p, mode='w')",
    "open-encoding-none": "open(p, encoding=None)",
    "open-positional-encoding": "open(p, 'r', -1, 'utf-8')",
    "open-mode-variable": "open(p, mode)",
    "io-open": "io.open(p)",
    "codecs-open": "codecs.open(p)",
    "path-open": "path.open()",
    "path-open-w": "path.open('w')",
    "read-text": "path.read_text()",
    "read-text-none": "path.read_text(encoding=None)",
    "write-text": "path.write_text(text)",
    "chained-read-text": "(root / name).read_text()",
    "read-text-as-value": "list(map(Path.read_text, paths))",
    "named-temporary-w": "tempfile.NamedTemporaryFile('w')",
    "named-temporary-mode-kw": "NamedTemporaryFile(mode='w+')",
    "spooled-w": "tempfile.SpooledTemporaryFile(mode='w+')",
    "fdopen": "os.fdopen(fd, 'w')",
    "gzip-text": "gzip.open(p, 'rt')",
    "file-handler": "logging.FileHandler(p)",
    "rotating-handler": "logging.handlers.RotatingFileHandler(p)",
    "basic-config-file": "logging.basicConfig(filename=p)",
    "fileinput": "fileinput.input([p])",
    "text-io-wrapper": "io.TextIOWrapper(buffer)",
    "popen-shell": "os.popen(cmd)",
    "subprocess-text": "subprocess.run(argv, text=True)",
    "subprocess-universal-newlines": "subprocess.check_output(argv, universal_newlines=True)",
    "subprocess-text-variable": "subprocess.run(argv, text=text_mode)",
    "subprocess-errors-only": "subprocess.run(argv, errors='replace')",
    "subprocess-capture-text": "subprocess.run(argv, capture_output=True, text=True)",
    "injected-runner": "self._runner(argv, input=prompt, text=True)",
    "kwargs-hide-it": "open(p, **options)",
    # A call that names the WRONG encoding is the same defect with a reassuring keyword on it.
    "open-ascii": "open(p, encoding='ascii')",
    "read-text-latin-1": "path.read_text(encoding='latin-1')",
    "write-text-cp1252": "path.write_text(text, encoding='cp1252')",
    "read-text-utf-16": "path.read_text(encoding='utf-16')",
    "write-text-utf-8-sig": "path.write_text(text, encoding='utf-8-sig')",
    "read-text-locale": "path.read_text(encoding='locale')",
    "read-text-empty": "path.read_text(encoding='')",
    "path-open-ascii": "path.open('w', encoding='ascii')",
    "pipe-wrong-encoding": "self._runner(argv, text=True, encoding='latin-1')",
}
CLEAN = {
    "open-binary": "open(p, 'rb')",
    "open-binary-kw": "open(p, mode='wb')",
    "open-encoding": "open(p, encoding='utf-8')",
    "open-encoding-variable": "open(p, encoding=enc)",
    "io-open-encoding": "io.open(p, 'w', encoding='utf-8')",
    "path-open-binary": "path.open('rb')",
    "path-open-encoding": "path.open(encoding='utf-8')",
    "read-text-encoding": "path.read_text(encoding='utf-8')",
    "read-text-errors": "path.read_text(encoding='utf-8', errors='replace')",
    "write-text-encoding": "path.write_text(text, encoding='utf-8')",
    "read-bytes": "path.read_bytes()",
    "write-bytes": "path.write_bytes(data)",
    "bare-read-text-is-a-helper": "read_text(page)",
    "importlib-resources": "importlib.resources.read_text('pkg', 'name')",
    "named-temporary-default-is-binary": "tempfile.NamedTemporaryFile()",
    "named-temporary-encoding": "tempfile.NamedTemporaryFile('w', encoding='utf-8')",
    "mkstemp-text-flag": "tempfile.mkstemp(text=True)",
    "gzip-binary": "gzip.open(p)",
    "file-handler-encoding": "logging.FileHandler(p, encoding='utf-8')",
    "basic-config-stream": "logging.basicConfig(level=10)",
    "fileinput-binary": "fileinput.input([p], mode='rb')",
    "text-io-wrapper-encoding": "io.TextIOWrapper(buffer, encoding='utf-8')",
    "text-keyword-is-content": "TextBlock(type='text', text=body)",
    "response-text-is-content": "httpx.Response(200, text=body)",
    "subprocess-bytes": "subprocess.run(argv, capture_output=True)",
    "subprocess-text-false": "subprocess.run(argv, text=False)",
    "subprocess-text-encoding": "subprocess.run(argv, text=True, encoding='utf-8')",
    "subprocess-encoding-only": "subprocess.run(argv, encoding='utf-8')",
    "injected-runner-encoding": "self._runner(argv, text=True, encoding='utf-8')",
    "encoding-spelled-upper": "open(p, encoding='UTF-8')",
    "encoding-spelled-utf8": "path.read_text(encoding='utf8')",
    "encoding-spelled-underscore": "path.read_text(encoding='utf_8')",
    "forwarder-without-text": "subprocess.run(argv, **kwargs)",
    "web-browser": "webbrowser.open(url)",
    "call-result-open-binary": "make().open('rb')",
    "kwargs-beside-encoding": "open(p, encoding='utf-8', **options)",
    "encode-decode": "text.encode().decode()",
}


@pytest.mark.parametrize("snippet", FLAGGED.values(), ids=FLAGGED.keys())
def test_the_rule_flags_an_unnamed_encoding(snippet: str) -> None:
    found = unnamed_encodings(snippet + "\n", "snippet.py")
    assert [f.line for f in found] == [1], found


@pytest.mark.parametrize("snippet", CLEAN.values(), ids=CLEAN.keys())
def test_the_rule_passes_a_call_that_names_it_or_is_not_text(snippet: str) -> None:
    assert unnamed_encodings(snippet + "\n", "snippet.py") == []


#: Fail-closed false positives: an ``.open`` on a receiver the rule cannot name is taken for
#: ``Path.open``. None exists in the tree today; the first one is resolved in ``NOT_A_TEXT_FILE``.
FALSE_POSITIVES = {"zip-member": "zipfile.ZipFile(p).open(name)"}


@pytest.mark.parametrize("snippet", FALSE_POSITIVES.values(), ids=FALSE_POSITIVES.keys())
def test_the_rule_fails_closed_on_an_open_it_cannot_attribute(snippet: str) -> None:
    assert [f.line for f in unnamed_encodings(snippet + "\n", "snippet.py")] == [1]


#: Known blind spots, strict so that widening the rule makes them XPASS and forces this list (and
#: the docstring) to be edited in the same commit.
BLIND = {
    "getattr": "getattr(path, 'read_text')()",
    "config-parser": "configparser.ConfigParser().read(path)",
    "aliased-import": "from tempfile import NamedTemporaryFile as ntf\nntf('w')",
    "from-import-run": "from subprocess import run\nrun(argv, text=flag)",
    "subprocess-alias": "import subprocess as sp\nsp.run(argv, text=flag)",
    "runner-universal-newlines": "self._runner(argv, universal_newlines=flag)",
}


@pytest.mark.xfail(strict=True, reason="a documented blind spot of the AST rule")
@pytest.mark.parametrize("snippet", BLIND.values(), ids=BLIND.keys())
def test_the_rule_does_not_claim_to_see(snippet: str) -> None:
    assert unnamed_encodings(snippet + "\n", "snippet.py")


def test_a_kwargs_call_says_why_it_fails_closed() -> None:
    (finding,) = unnamed_encodings("open(p, **options)\n", "snippet.py")
    assert "**kwargs" in finding.what


def test_a_finding_names_the_file_the_line_and_the_fix() -> None:
    (finding,) = unnamed_encodings("x = 1\ny = p.read_text()\n", "pkg/mod.py")
    assert str(finding) == (
        'pkg/mod.py:2: .read_text() names no encoding: pass encoding="utf-8" (or open in binary)'
    )


# --------------------------------------------------------------------------- mutants ----------
# The corpus above is what the author thought of. This is what the tree contains: take every call
# that names its encoding TODAY, remove the keyword from that one call, and require the rule to
# notice. A call the rule cannot recognise is a site a future fix could "name" and a regression
# could un-name without anyone seeing it.


def _encoded_calls(tree: ast.AST) -> list[ast.Call]:
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and _keyword(n, "encoding")]


def _mutate_encodings(how: str) -> tuple[int, list[str]]:
    """(calls mutated, the ones the rule did not notice) when each named encoding in the tree is
    removed (``how == "remove"``) or replaced by ``"ascii"`` (``how == "ascii"``), one at a time."""
    missed: list[str] = []
    checked = 0
    for path in scan_paths():
        source = path.read_bytes().decode("utf-8")
        baseline = len(unnamed_encodings(source, "x"))
        for index in range(len(_encoded_calls(ast.parse(source)))):
            tree = ast.parse(source)
            call = _encoded_calls(tree)[index]
            if how == "remove":
                call.keywords = [k for k in call.keywords if k.arg != "encoding"]
            else:
                for keyword in call.keywords:
                    if keyword.arg == "encoding":
                        keyword.value = ast.Constant("ascii")
            checked += 1
            if len(unnamed_encodings(ast.unparse(tree), "x")) <= baseline:
                missed.append(f"{path.relative_to(REPO_ROOT)}:{call.lineno} {ast.unparse(call)}")
    return checked, missed


@pytest.mark.parametrize("how", ["remove", "ascii"])
def test_spoiling_any_named_encoding_in_the_tree_is_caught(how: str) -> None:
    checked, missed = _mutate_encodings(how)
    assert checked, "no call in the tree names an encoding: the mutant has nothing to spoil"
    assert not missed, "\n".join(missed)
