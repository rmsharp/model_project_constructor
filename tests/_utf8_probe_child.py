"""Child half of ``test_utf8_text_io_under_a_hostile_locale.py``. Not a test; not collected.

Runs in a fresh interpreter whose environment the parent set to a non-UTF-8 default
(``PYTHONUTF8=0 PYTHONCOERCECLOCALE=0 LC_ALL=C``), exercises every shipped text-file I/O route
with a value that is not ASCII, and writes ONE json report to the path in ``argv[3]``.

ASCII-only on purpose: the source must read the same under any locale, and no non-ASCII
character is typed here -- each is built with ``chr()``. The report goes to a file rather than
stdout so that (a) a library ``print`` cannot corrupt it and (b) the child's own stdout encoding
(ascii, errors=surrogateescape here) is not part of what is measured. It is itself written with
``json.dumps`` (``ensure_ascii=True``) through an explicit ``encoding="ascii"``.

Oracle rule: no case judges a write by reading the file back with the same default it wrote
with, and no case feeds a read from a file the shipped writer made. Writes are judged by the
file's BYTES decoded as UTF-8; reads are fed UTF-8 bytes this module wrote with ``write_bytes``.
Under a locale such as cp1252 a write/read pair with the same wrong encoding round-trips
silently and would pass; the bytes check is what sees it. Each case therefore depends on
exactly one shipped site, so reverting one site turns exactly one case red.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import traceback
from collections.abc import Callable
from datetime import UTC
from pathlib import Path

ARROW = chr(0x2192)
EACUTE = chr(0xE9)
TEXT = "route " + ARROW + " caf" + EACUTE
WORD = "caf" + EACUTE + ARROW  # no spaces: survives a URL-shaped field

REPO = Path(sys.argv[1])
WORK = Path(sys.argv[2])
REPORT = Path(sys.argv[3])
FIXTURES = REPO / "tests" / "fixtures"

CASES: dict[str, Callable[[Path], None]] = {}


def case(name: str) -> Callable[[Callable[[Path], None]], Callable[[Path], None]]:
    def register(fn: Callable[[Path], None]) -> Callable[[Path], None]:
        CASES[name] = fn
        return fn

    return register


def utf8_bytes(obj: object) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")


def ascii_bytes(obj: object) -> bytes:
    return json.dumps(obj, indent=2).encode("ascii")


def fixture_json(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_bytes().decode("utf-8"))  # type: ignore[no-any-return]


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


# --------------------------------------------------------------------- canary


def hostile_now() -> tuple[bool, bool]:
    """(a write of TEXT is refused, a read of its UTF-8 bytes does not come back equal), by trying
    it with the default, no ``encoding=``. TEXT, not one character: a CJK code page encodes the
    arrow and still refuses the e-acute, and either refusal makes the cases below meaningful."""
    probe = WORK / "canary"
    probe.mkdir(exist_ok=True)
    try:
        (probe / "w.txt").write_text(TEXT)
        write_refused = False
    except UnicodeEncodeError:
        write_refused = True
    (probe / "r.txt").write_bytes(TEXT.encode("utf-8"))
    try:
        read_mangled = (probe / "r.txt").read_text() != TEXT
    except UnicodeDecodeError:
        read_mangled = True
    return write_refused, read_mangled


def canary() -> dict[str, object]:
    """What this interpreter's default really does, by trying it -- not by trusting a name."""
    probe = WORK / "canary"
    probe.mkdir(exist_ok=True)
    with open(probe / "enc.txt", "w") as handle:  # no encoding, on purpose: this IS the probe
        default_encoding = handle.encoding
    write_refused, read_mangled = hostile_now()
    import model_project_constructor_data_agent

    import model_project_constructor

    return {
        "origin": [
            str(model_project_constructor.__file__),
            str(model_project_constructor_data_agent.__file__),
        ],
        "default_encoding": default_encoding,
        "utf8_mode": sys.flags.utf8_mode,
        "version": sys.version.split()[0],
        "write_refused": write_refused,
        "read_mangled": read_mangled,
    }


# --------------------------------------------------------------- orchestrator


def _store(tag: str):  # type: ignore[no-untyped-def]
    from model_project_constructor.orchestrator.checkpoints import CheckpointStore

    return CheckpointStore(WORK / tag)


def _envelope():  # type: ignore[no-untyped-def]
    from datetime import datetime

    from model_project_constructor.schemas.envelope import HandoffEnvelope

    return HandoffEnvelope(
        run_id="r1",
        source_agent="intake",
        target_agent="data",
        payload_type="IntakeReport",
        payload_schema_version="1.0.0",
        payload={"text": TEXT},
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        correlation_id="c1",
    )


@case("checkpoints.save")
def _(_tmp: Path) -> None:
    path = _store("save").save(_envelope())
    written = json.loads(path.read_bytes().decode("utf-8"))
    check(written["payload"]["text"] == TEXT, "envelope bytes on disk are not UTF-8 of the value")


@case("checkpoints.save_result")
def _(_tmp: Path) -> None:
    from pydantic import BaseModel

    class Result(BaseModel):
        text: str

    path = _store("save_result").save_result("r1", "x", Result(text=TEXT))
    written = json.loads(path.read_bytes().decode("utf-8"))
    check(written["text"] == TEXT, "result bytes on disk are not UTF-8 of the value")


@case("checkpoints.load")
def _(_tmp: Path) -> None:
    store = _store("load")
    path = store._envelope_path("r1", "IntakeReport")  # noqa: SLF001
    path.parent.mkdir(parents=True)
    path.write_bytes(_envelope().model_dump_json().encode("utf-8"))
    check(store.load("r1", "IntakeReport").payload["text"] == TEXT, "payload text differs")


@case("adapters.load_curated_inventory")
def _(tmp: Path) -> None:
    from model_project_constructor.orchestrator.adapters import load_curated_inventory

    obj = fixture_json("sample_curated_inventory.json")
    obj["entries"][0]["description"] = TEXT  # type: ignore[index]
    path = tmp / "inv.json"
    path.write_bytes(utf8_bytes(obj))
    check(load_curated_inventory(path).entries[0].description == TEXT, "description differs")


# --------------------------------------------------------------------- intake


@case("intake.cli.fixture_read+report_write")
def _(tmp: Path) -> None:
    import yaml
    from typer.testing import CliRunner

    from model_project_constructor.agents.intake.cli import app

    # The repo's own fixture, with the one field the report carries through marked. It is
    # re-encoded as UTF-8 bytes here, so the only thing under test is how the CLI READS them.
    data = yaml.safe_load((FIXTURES / "subrogation.yaml").read_bytes().decode("utf-8"))
    data["draft"]["business_problem"] += " " + TEXT
    fixture = tmp / "subrogation.yaml"
    fixture.write_bytes(yaml.safe_dump(data, allow_unicode=True, sort_keys=False).encode("utf-8"))
    out = tmp / "report.json"
    done = CliRunner().invoke(app, ["--fixture", str(fixture), "--output", str(out)])
    check(done.exit_code == 0, "exit " + str(done.exit_code) + " " + repr(done.exception))
    report = json.loads(out.read_bytes().decode("ascii"))  # the writer's json.dumps is ASCII
    check(report["business_problem"].endswith(TEXT), "business_problem lost its non-ASCII")


# -------------------------------------------------------------------- website


def _website(tmp: Path, intake_bytes: bytes, data_bytes: bytes) -> None:
    from typer.testing import CliRunner

    from model_project_constructor.agents.website import cli
    from model_project_constructor.agents.website.fake_client import FakeRepoClient

    clients: list[FakeRepoClient] = []

    class Recording(FakeRepoClient):  # the CLI builds its own client; keep a handle on it
        def __init__(self) -> None:
            super().__init__()
            clients.append(self)

    cli.FakeRepoClient = Recording  # type: ignore[misc]
    (tmp / "intake.json").write_bytes(intake_bytes)
    (tmp / "data.json").write_bytes(data_bytes)
    out = tmp / "result.json"
    done = CliRunner().invoke(
        cli.app,
        ["--intake", str(tmp / "intake.json"), "--data", str(tmp / "data.json"),
         "--fake", "--output", str(out)],
    )  # fmt: skip
    check(done.exit_code == 0, "exit " + str(done.exit_code) + " " + repr(done.exception))
    check(json.loads(out.read_bytes().decode("ascii"))["status"] == "COMPLETE", "status")
    committed = [text for c in clients for p in c.projects.values() for text in p.files.values()]
    check(any(TEXT in text for text in committed), "no committed file carries the text")


def _website_pair() -> tuple[dict[str, object], dict[str, object]]:
    return fixture_json("subrogation_intake.json"), fixture_json("sample_datareport.json")


@case("website.cli.intake_read")  # only the intake file is non-ASCII (and carries TEXT)
def _(tmp: Path) -> None:
    intake, data = _website_pair()
    intake["business_problem"] = str(intake["business_problem"]) + " " + TEXT
    _website(tmp, utf8_bytes(intake), ascii_bytes(data))


@case("website.cli.data_read")  # only the data file is non-ASCII (and carries TEXT)
def _(tmp: Path) -> None:
    intake, data = _website_pair()
    data["summary"] = str(data["summary"]) + " " + TEXT
    _website(tmp, ascii_bytes(intake), utf8_bytes(data))


# ----------------------------------------------------------------- data agent


@case("data_agent.cli.run:request_read+report_write")
def _(tmp: Path) -> None:
    from model_project_constructor_data_agent.cli import app
    from typer.testing import CliRunner

    request = fixture_json("sample_request.json")
    request["population_filter"] = str(request["population_filter"]) + " " + TEXT
    (tmp / "req.json").write_bytes(utf8_bytes(request))
    out = tmp / "report.json"
    done = CliRunner().invoke(
        app, ["run", "--request", str(tmp / "req.json"), "--output", str(out), "--fake-llm"]
    )
    check(done.exit_code == 0, "exit " + str(done.exit_code) + " " + repr(done.exception))
    report = json.loads(out.read_bytes().decode("ascii"))  # the writer's json.dumps is ASCII
    check(report["request"]["population_filter"].endswith(TEXT), "request text lost")


@case("data_agent.cli.discover:inventory_write")
def _(tmp: Path) -> None:
    import sqlalchemy as sa
    from model_project_constructor_data_agent.cli import app
    from typer.testing import CliRunner

    db = tmp / "d.sqlite"
    engine = sa.create_engine("sqlite:///" + db.as_posix())
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE claims (claim_id INTEGER PRIMARY KEY, amount REAL)"))
    engine.dispose()
    out = tmp / "inv.json"
    done = CliRunner().invoke(
        app, ["discover", "--db-url", "sqlite:///" + db.as_posix(), "--output", str(out)]
    )
    check(done.exit_code == 0, "exit " + str(done.exit_code) + " " + repr(done.exception))
    json.loads(out.read_bytes().decode("ascii"))


# ------------------------------------------------------------ scripts/run_pipeline.py


def _run_pipeline_module():  # type: ignore[no-untyped-def]
    script = REPO / "scripts" / "run_pipeline.py"
    spec = importlib.util.spec_from_file_location("run_pipeline", script)
    check(spec is not None and spec.loader is not None, "cannot locate scripts/run_pipeline.py")
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


@case("run_pipeline.load_intake_fixture")
def _(tmp: Path) -> None:
    module = _run_pipeline_module()
    intake, _data = _website_pair()
    intake["business_problem"] = str(intake["business_problem"]) + " " + TEXT
    (tmp / "subrogation_intake.json").write_bytes(utf8_bytes(intake))
    module.FIXTURE_DIR = tmp
    check(TEXT in module.load_intake_fixture().business_problem, "business_problem differs")


@case("run_pipeline.load_data_fixture")
def _(tmp: Path) -> None:
    module = _run_pipeline_module()
    _intake, data = _website_pair()
    data["summary"] = str(data["summary"]) + " " + TEXT
    (tmp / "sample_datareport.json").write_bytes(utf8_bytes(data))
    module.FIXTURE_DIR = tmp
    check(TEXT in module.load_data_fixture().summary, "summary differs")


@case("run_pipeline._handle_already_complete")
def _(_tmp: Path) -> None:
    module = _run_pipeline_module()
    store = _store("resume")
    path = store._result_path("r1", "RepoProjectResult")  # noqa: SLF001
    path.parent.mkdir(parents=True)
    path.write_bytes(utf8_bytes({"status": "COMPLETE", "project_url": "https://h/" + WORD}))
    sink = io.StringIO()  # stdout encoding is out of scope; keep print() from deciding the case
    try:
        with contextlib.redirect_stdout(sink):
            module._handle_already_complete(store, "r1")  # noqa: SLF001
    except SystemExit as exit_:
        check(exit_.code == 0, "exit code " + repr(exit_.code))
    else:
        raise AssertionError("expected SystemExit(0)")
    check(WORD in sink.getvalue(), "completion notice lost the url text: " + ascii(sink.getvalue()))


# ---------------------------------------------------- the scaffold the website emits


@case("website.templates.data_loading.read_sql")
def _(tmp: Path) -> None:
    from model_project_constructor.agents.website.templates import render_data_loading

    module_path = tmp / "proj" / "src" / "pkg" / "data_loading.py"
    module_path.parent.mkdir(parents=True)
    module_path.write_bytes(
        render_data_loading(project_slug="pkg", primary_query_names=["q"]).encode("utf-8")
    )
    query = tmp / "proj" / "queries" / "primary" / "q.sql"
    query.parent.mkdir(parents=True)
    query.write_bytes(("-- " + TEXT + "\nSELECT 1;\n").encode("utf-8"))
    spec = importlib.util.spec_from_file_location("generated_data_loading", module_path)
    check(spec is not None and spec.loader is not None, "cannot load generated module")
    generated = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(generated)  # type: ignore[union-attr]
    check(generated.read_sql("q") == "-- " + TEXT + "\nSELECT 1;\n", "SQL text differs")


# ------------------------------------- a site the AST inventory cannot see: text=True


_GRANDCHILD = (
    "import sys, json\n"
    "prompt = sys.stdin.buffer.read().decode('utf-8')\n"
    "out = [{'type': 'text', 'part': {'text': prompt}},\n"
    "       {'type': 'step_finish', 'part': {'reason': 'stop'}}]\n"
    "sys.stdout.buffer.write('\\n'.join(json.dumps(e, ensure_ascii=False) for e in out)"
    ".encode('utf-8'))\n"
)


def _echo_runner(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
    # Keeps every kwarg the shipped call site passes (input=, text=True, capture_output=...);
    # only the program is swapped. The locale decides how Python encodes ``input`` and decodes
    # the answer, exactly as for a real ``opencode``, which speaks UTF-8 whatever the locale.
    return subprocess.run([sys.executable, "-c", _GRANDCHILD], **kwargs)  # type: ignore[call-overload,no-any-return]


@case("intake.opencode_client._run:text=True")
def _(_tmp: Path) -> None:
    from model_project_constructor.agents.intake.opencode_client import (
        SYSTEM_USER_SEPARATOR,
        OpenCodeLLMClient,
    )

    client = OpenCodeLLMClient(executable=sys.executable, runner=_echo_runner)
    try:
        answer = client._run("system " + ARROW, "user " + EACUTE)  # noqa: SLF001
    finally:
        client.close()
    # Exact, not containment: a BOM or any other byte the pipe added would fail it.
    expected = "system " + ARROW + SYSTEM_USER_SEPARATOR + "user " + EACUTE
    check(answer == expected, "prompt differs after the pipe: " + ascii(answer))


@case("data_agent.opencode_client._run:text=True")
def _(_tmp: Path) -> None:
    from model_project_constructor_data_agent.opencode_client import (
        SYSTEM_USER_SEPARATOR,
        OpenCodeLLMClient,
    )

    client = OpenCodeLLMClient(executable=sys.executable, runner=_echo_runner)
    try:
        answer = client._run("system " + ARROW, "user " + EACUTE)  # noqa: SLF001
    finally:
        client.close()
    expected = "system " + ARROW + SYSTEM_USER_SEPARATOR + "user " + EACUTE
    check(answer == expected, "prompt differs after the pipe: " + ascii(answer))


# ------------------------------------------------------------------------ main


def main() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    report: dict[str, object] = {"canary": canary(), "cases": {}}
    cases: dict[str, dict[str, object]] = {}
    only = os.environ.get("MPC_PROBE_ONLY")
    for name, fn in CASES.items():
        if only and name != only:
            continue
        tmp = WORK / ("case-" + str(len(cases)))
        tmp.mkdir()
        try:
            fn(tmp)
            cases[name] = {"ok": True, "error": None}
        except BaseException as exc:  # noqa: BLE001 -- a SystemExit or a typer Exit is a result too
            tail = "".join(traceback.format_exception_only(type(exc), exc)).strip()
            cases[name] = {"ok": False, "error": ascii(tail)[:400]}
        # open()'s default is read from the locale at CALL time: an import that calls
        # locale.setlocale(LC_CTYPE, a UTF-8 locale) would turn every later case into a UTF-8 run
        # while the start-up canary still says "hostile". Probe again after each case.
        refused, mangled = hostile_now()
        cases[name]["hostile_after"] = refused and mangled
    report["cases"] = cases
    with open(REPORT, "w", encoding="ascii") as handle:
        handle.write(json.dumps(report))


main()
