"""``scripts/run_pipeline.py`` keeps a run's choices, and a restart neither changes them nor fills
in the example (readiness audit of 2026-12-04: B2, F5; the operator's answer to its question Q4).

Loaded with importlib, as the other script tests are, so ``main()`` and its helpers can be called
without promoting the script to a package module.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "run_pipeline.py"


@pytest.fixture(scope="module")
def run_pipeline_module():
    spec = importlib.util.spec_from_file_location("_choices_run_pipeline_under_test", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch):
    """No exported setting of the developer's decides these tests (the host tests do the same)."""
    names = [v for v in os.environ if v.startswith(("MPC_", "ANTHROPIC_", "AWS_"))]
    for var in names + ["GITLAB_TOKEN", "GITHUB_TOKEN"]:
        monkeypatch.delenv(var, raising=False)


def _argv(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["run_pipeline.py", *args])


@pytest.fixture
def captured(monkeypatch, run_pipeline_module):
    """Replace ``run_pipeline`` with a stub that records its config and reports COMPLETE."""
    from model_project_constructor.orchestrator.pipeline import PipelineResult

    seen: dict = {}

    def _fake(config, **runners):
        seen["config"] = config
        seen["runners"] = runners
        return PipelineResult(
            run_id=config.run_id, status="COMPLETE", resume_point=config.resume_from
        )

    monkeypatch.setattr(run_pipeline_module, "run_pipeline", _fake)
    return seen


# --------------------------------------------------------------------------- F5 ----------------


def test_the_checkpoint_directory_follows_mpc_checkpoint_dir(run_pipeline_module, tmp_path):
    default = run_pipeline_module.default_checkpoint_dir
    assert default({}) == Path(".orchestrator/checkpoints")
    assert default({"MPC_CHECKPOINT_DIR": str(tmp_path)}) == tmp_path
    assert default({"MPC_CHECKPOINT_DIR": "  "}) == Path(".orchestrator/checkpoints")
    assert default({"MPC_CHECKPOINT_DIR": "~/runs"}) == Path.home() / "runs"


def test_main_saves_where_mpc_checkpoint_dir_says(
    run_pipeline_module, captured, monkeypatch, tmp_path
):
    """F5: the documented setting was read by ``OrchestratorSettings`` and ignored by the script."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MPC_CHECKPOINT_DIR", str(tmp_path / "runs"))
    _argv(monkeypatch, "--demo", "--run-id", "f5")

    with pytest.raises(SystemExit) as excinfo:
        run_pipeline_module.main()

    assert excinfo.value.code == 0
    assert captured["config"].checkpoint_dir == tmp_path / "runs"


def test_the_flag_still_wins_over_mpc_checkpoint_dir(
    run_pipeline_module, captured, monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MPC_CHECKPOINT_DIR", str(tmp_path / "runs"))
    _argv(monkeypatch, "--demo", "--run-id", "f5", "--checkpoint-dir", str(tmp_path / "mine"))

    with pytest.raises(SystemExit):
        run_pipeline_module.main()

    assert captured["config"].checkpoint_dir == tmp_path / "mine"


# --------------------------------------------------------------------------- B2 ----------------

SECRET = "hunter2-db-SECRET"


class _Crash(Exception):
    """Raised by a stub data runner: the run stops after its interview was saved."""


def _main(module, monkeypatch, *args: str) -> int:
    monkeypatch.setattr("sys.argv", ["run_pipeline.py", *args])
    with pytest.raises(SystemExit) as excinfo:
        module.main()
    return excinfo.value.code


def _saved_choices(run_dir: Path) -> dict:
    return json.loads((run_dir / "run.choices.json").read_text(encoding="utf-8"))


def _snapshot(directory: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(directory)): p.read_bytes() for p in directory.rglob("*") if p.is_file()
    }


@pytest.fixture
def built(monkeypatch, run_pipeline_module, tmp_path):
    """Record how the intake and data runners are built; both serve the example unless told not to.

    ``state["intake"]`` replaces the interview the intake runner returns; ``state["crash"]`` makes
    the data runner raise, so the run stops with its interview and data request saved.
    """
    mod = run_pipeline_module
    calls: dict = {"intake": [], "data": [], "state": {"intake": None, "crash": False}}

    def intake(**kwargs):
        calls["intake"].append(kwargs)
        return lambda: calls["state"]["intake"] or mod.load_intake_fixture()

    def data(**kwargs):
        calls["data"].append(kwargs)

        def run(_request):
            if calls["state"]["crash"]:
                raise _Crash
            return mod.load_data_fixture()

        return run

    monkeypatch.setattr(mod, "build_intake_runner", intake)
    monkeypatch.setattr(mod, "build_data_runner", data)
    monkeypatch.chdir(tmp_path)
    return calls


def _crash_after_intake(module, monkeypatch, built, *args: str) -> None:
    built["state"]["crash"] = True
    monkeypatch.setattr("sys.argv", ["run_pipeline.py", *args])
    with pytest.raises(_Crash):
        module.main()
    built["state"]["crash"] = False


def test_a_bare_command_is_refused_and_names_the_three_ways_to_run(
    run_pipeline_module, monkeypatch, capsys, tmp_path
):
    """Before Session 330 it ran the example and reported a finished project."""
    monkeypatch.chdir(tmp_path)
    assert _main(run_pipeline_module, monkeypatch, "--checkpoint-dir", "cp") == 2
    err = capsys.readouterr().err
    assert "--demo" in err and "--llm both --intake-fixture" in err and "--resume" in err
    assert not (tmp_path / "cp").exists()


@pytest.mark.parametrize(
    ("args", "words"),
    [
        (["--llm", "none"], "say --demo"),
        (["--llm", "data"], "say --demo"),
        (["--no-demo"], "say what to run"),
        (["--demo", "--llm", "both", "--intake-fixture", "x.yaml"], "choose one"),
        (["--demo", "--model", "m"], "--model: read only when a model is called"),
        (["--demo", "--provider", "bedrock", "--db-url", f"sqlite:///{SECRET}"], "Leave them out"),
        (["--demo", "--llm", "data", "--intake-fixture", "x.yaml"], "read only by --llm both"),
        (["--llm", "both"], "requires --intake-fixture"),
        (["--run-id", "a", "--resume", "b"], "name two runs"),
    ],
)
def test_a_new_run_refuses_what_it_would_not_do_as_asked(
    run_pipeline_module, monkeypatch, capsys, tmp_path, args, words
):
    monkeypatch.chdir(tmp_path)
    assert _main(run_pipeline_module, monkeypatch, *args, "--checkpoint-dir", "cp") == 2
    err = capsys.readouterr().err
    assert words in err
    assert SECRET not in err
    assert not (tmp_path / "cp").exists()


def test_a_demonstration_is_saved_as_one_and_says_so(
    run_pipeline_module, monkeypatch, capsys, tmp_path
):
    """The whole run, for real (the example stages and an in-memory host)."""
    monkeypatch.chdir(tmp_path)
    assert (
        _main(run_pipeline_module, monkeypatch, "--demo", "--run-id", "d", "--checkpoint-dir", "cp")
        == 0
    )
    out = capsys.readouterr().out
    assert "DEMONSTRATION: the built-in example interview and data" in out
    saved = _saved_choices(tmp_path / "cp" / "d")
    assert saved["demo"] is True and saved["llm"] == "none"
    assert saved["provider"] is None and saved["model"] is None and saved["database"] is None
    assert (saved["host"], saved["live"], saved["host_url"]) == (
        "gitlab",
        False,
        "https://gitlab.com",
    )
    assert saved["namespace"] == "data-science/model-drafts"

    # A new run never reuses a run's folder: it would mix two runs' steps.
    assert (
        _main(run_pipeline_module, monkeypatch, "--demo", "--run-id", "d", "--checkpoint-dir", "cp")
        == 2
    )
    assert "carry it on with --resume d" in capsys.readouterr().err

    # A finished run is reported as finished before its choices are compared.
    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--resume",
            "d",
            "--llm",
            "both",
            "--checkpoint-dir",
            "cp",
        )
        == 0
    )
    assert "already complete" in capsys.readouterr().out


def test_a_restart_keeps_the_model_service_and_the_database(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path
):
    """B2: a Bedrock run restarted without --provider went to Anthropic, and lost its database."""
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    _crash_after_intake(
        run_pipeline_module,
        monkeypatch,
        built,
        "--demo",
        "--llm",
        "data",
        "--provider",
        "bedrock",
        "--model",
        "m1",
        "--db-url",
        "sqlite:///warehouse.db",
        "--run-id",
        "r",
        "--checkpoint-dir",
        "cp",
    )
    capsys.readouterr()

    assert _main(run_pipeline_module, monkeypatch, "--resume", "r", "--checkpoint-dir", "cp") == 0

    assert built["data"][-1] == {
        "llm_mode": "data",
        "db_url": f"sqlite:///{tmp_path.resolve() / 'warehouse.db'}",
        "model": "m1",
        "provider": "bedrock",
    }
    assert len(built["intake"]) == 1  # the saved interview is loaded, not made again
    out = capsys.readouterr().out
    assert "RESUMED from: data" in out
    assert "--provider bedrock" in out and "--db-url sqlite:///" in out


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (["--provider", "anthropic"], "--provider is 'anthropic' now but was 'bedrock'"),
        (["--llm", "both"], "--llm is 'both' now but was 'data'"),
        (["--no-demo"], "--no-demo was given, but the run was made with --demo"),
        (["--live"], "--live was given, but the run was made without --live"),
        (["--db-url", "sqlite:///other.db"], "--db-url is"),
        (["--intake-fixture", "x.yaml"], "read only by --llm both"),
    ],
)
def test_a_restart_refuses_a_different_choice_and_changes_nothing(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path, change, words
):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    _crash_after_intake(
        run_pipeline_module,
        monkeypatch,
        built,
        "--demo",
        "--llm",
        "data",
        "--provider",
        "bedrock",
        "--db-url",
        "sqlite:///warehouse.db",
        "--run-id",
        "r",
        "--checkpoint-dir",
        "cp",
    )
    before = _snapshot(tmp_path / "cp")
    capsys.readouterr()

    assert (
        _main(run_pipeline_module, monkeypatch, "--resume", "r", *change, "--checkpoint-dir", "cp")
        == 2
    )

    assert words in capsys.readouterr().err
    assert _snapshot(tmp_path / "cp") == before
    assert len(built["data"]) == 1


def test_a_restart_in_another_region_is_refused_only_when_a_model_would_be_called(
    run_pipeline_module, built, monkeypatch, capsys
):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    _crash_after_intake(
        run_pipeline_module,
        monkeypatch,
        built,
        "--demo",
        "--llm",
        "data",
        "--provider",
        "bedrock",
        "--run-id",
        "r",
        "--checkpoint-dir",
        "cp",
    )
    capsys.readouterr()
    monkeypatch.setenv("AWS_REGION", "us-east-1")

    assert _main(run_pipeline_module, monkeypatch, "--resume", "r", "--checkpoint-dir", "cp") == 2
    assert "AWS_REGION" in capsys.readouterr().err and len(built["data"]) == 1

    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    assert _main(run_pipeline_module, monkeypatch, "--resume", "r", "--checkpoint-dir", "cp") == 0


def test_a_database_password_is_never_saved_and_is_asked_for_again(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path
):
    url = f"postgresql://reader:{SECRET}@db.internal:5432/claims"
    _crash_after_intake(
        run_pipeline_module,
        monkeypatch,
        built,
        "--demo",
        "--llm",
        "data",
        "--db-url",
        url,
        "--run-id",
        "r",
        "--checkpoint-dir",
        "cp",
    )
    saved = _saved_choices(tmp_path / "cp" / "r")
    assert SECRET not in json.dumps(saved)
    assert saved["database"]["withheld"] is True and saved["database"]["url"] is None

    assert _main(run_pipeline_module, monkeypatch, "--resume", "r", "--checkpoint-dir", "cp") == 2
    shown = capsys.readouterr()
    assert "needs --db-url again" in shown.err and SECRET not in shown.out + shown.err

    other = f"postgresql://reader:{SECRET}@db.elsewhere:5432/claims"
    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--resume",
            "r",
            "--db-url",
            other,
            "--checkpoint-dir",
            "cp",
        )
        == 2
    )
    shown = capsys.readouterr()
    assert "--db-url is" in shown.err and SECRET not in shown.out + shown.err

    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--resume",
            "r",
            "--db-url",
            url,
            "--checkpoint-dir",
            "cp",
        )
        == 0
    )
    assert built["data"][-1]["db_url"] == url
    shown = capsys.readouterr()
    assert SECRET not in shown.out + shown.err
    assert SECRET not in "".join(
        p.read_text(encoding="utf-8") for p in (tmp_path / "cp").rglob("*.json")
    )


def test_a_restart_keeps_where_the_project_goes(run_pipeline_module, built, monkeypatch, capsys):
    """The owner and the address were read from the shell each time; a restart in another shell
    created the project somewhere else."""
    website: list[dict] = []

    def _website(**kwargs):
        website.append(kwargs)
        return (lambda *_a: None), None

    targets: list = []

    def _run(config, **_runners):
        from model_project_constructor.orchestrator.pipeline import PipelineResult

        targets.append(config.repo_target)
        return PipelineResult(run_id=config.run_id, status="COMPLETE")

    monkeypatch.setattr(run_pipeline_module, "build_website_runner", _website)
    monkeypatch.setattr(run_pipeline_module, "run_pipeline", _run)
    monkeypatch.setenv("MPC_NAMESPACE", "acme")
    monkeypatch.setenv("MPC_HOST_URL", "https://github.corp/api/v3")
    args = ("--demo", "--live", "--host", "github", "--run-id", "g", "--checkpoint-dir", "cp")
    assert _main(run_pipeline_module, monkeypatch, *args) == 0

    monkeypatch.delenv("MPC_NAMESPACE")
    monkeypatch.delenv("MPC_HOST_URL")
    assert _main(run_pipeline_module, monkeypatch, "--resume", "g", "--checkpoint-dir", "cp") == 0
    assert (targets[-1].namespace, targets[-1].host_url) == ("acme", "https://github.corp/api/v3")
    assert website[-1] == {"host": "github", "live": True, "host_url": "https://github.corp/api/v3"}
    out = capsys.readouterr().out
    assert "--live" in out and "MPC_NAMESPACE=acme" in out

    for name, value in (
        ("MPC_NAMESPACE", "someone-else"),
        ("MPC_HOST_URL", "https://api.github.com"),
    ):
        monkeypatch.setenv(name, value)
        assert (
            _main(run_pipeline_module, monkeypatch, "--resume", "g", "--checkpoint-dir", "cp") == 2
        )
        assert f"{name} is {value!r} now" in capsys.readouterr().err
        monkeypatch.delenv(name)
    assert len(targets) == 2


def test_an_unfinished_interview_is_never_replaced_by_the_example(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path
):
    """B2's worst case: a restart without --llm both served the example interview over a real one
    that had stopped, and the run carried on to a project built from it."""
    script = tmp_path / "script.yaml"
    script.write_text("stakeholder_id: s\n", encoding="utf-8")
    built["state"]["intake"] = run_pipeline_module._draft_incomplete_from_exception(
        exc=RuntimeError(), stakeholder_id="s", session_id="x"
    )
    args = (
        "--llm",
        "both",
        "--intake-fixture",
        "script.yaml",
        "--run-id",
        "i",
        "--checkpoint-dir",
        "cp",
    )
    assert _main(run_pipeline_module, monkeypatch, *args) == 1
    capsys.readouterr()

    assert _main(run_pipeline_module, monkeypatch, "--resume", "i", "--checkpoint-dir", "cp") == 1
    assert built["intake"][-1]["llm_mode"] == "both"
    assert built["intake"][-1]["fixture_path"] == str(script.resolve())

    # The script is read again, so it must be the one the run was made with.
    script.write_text("stakeholder_id: t\n", encoding="utf-8")
    assert _main(run_pipeline_module, monkeypatch, "--resume", "i", "--checkpoint-dir", "cp") == 2
    assert "has changed since the run was made" in capsys.readouterr().err

    # A run made before runs kept their choices cannot say how its interview was made.
    (tmp_path / "cp" / "i" / "run.choices.json").unlink()
    assert (
        _main(run_pipeline_module, monkeypatch, "--resume", "i", "--demo", "--checkpoint-dir", "cp")
        == 2
    )
    assert "did not finish" in capsys.readouterr().err
    assert len(built["intake"]) == 2


def test_a_run_made_before_choices_were_kept_is_judged_by_what_it_holds(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path
):
    run_dir = tmp_path / "cp" / "old"
    _crash_after_intake(
        run_pipeline_module,
        monkeypatch,
        built,
        "--demo",
        "--llm",
        "data",
        "--run-id",
        "old",
        "--checkpoint-dir",
        "cp",
    )
    (run_dir / "run.choices.json").unlink()
    capsys.readouterr()

    # The saved interview is the example's, so carrying the run on is a demonstration.
    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--resume",
            "old",
            "--llm",
            "data",
            "--checkpoint-dir",
            "cp",
        )
        == 2
    )
    assert "holds the built-in example" in capsys.readouterr().err
    assert not (run_dir / "run.choices.json").exists()
    assert _main(run_pipeline_module, monkeypatch, "--resume", "old", "--checkpoint-dir", "cp") == 2
    assert "made before runs kept their choices" in capsys.readouterr().err

    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--resume",
            "old",
            "--demo",
            "--llm",
            "data",
            "--checkpoint-dir",
            "cp",
        )
        == 0
    )
    assert "the ones given now are saved" in capsys.readouterr().out
    assert _saved_choices(run_dir)["demo"] is True


def test_a_real_interview_is_never_finished_with_the_example_data(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path
):
    script = tmp_path / "script.yaml"
    script.write_text("stakeholder_id: s\n", encoding="utf-8")
    built["state"]["intake"] = run_pipeline_module.load_intake_fixture().model_copy(
        update={"business_problem": "A problem a stakeholder described."}
    )
    _crash_after_intake(
        run_pipeline_module,
        monkeypatch,
        built,
        "--llm",
        "both",
        "--intake-fixture",
        "script.yaml",
        "--run-id",
        "real",
        "--checkpoint-dir",
        "cp",
    )
    (tmp_path / "cp" / "real" / "run.choices.json").unlink()
    capsys.readouterr()

    assert (
        _main(
            run_pipeline_module, monkeypatch, "--resume", "real", "--demo", "--checkpoint-dir", "cp"
        )
        == 2
    )
    assert "holds a real interview" in capsys.readouterr().err

    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--resume",
            "real",
            "--llm",
            "data",
            "--checkpoint-dir",
            "cp",
        )
        == 0
    )
    assert built["data"][-1]["llm_mode"] == "data"


def test_saved_choices_that_cannot_be_read_are_refused_not_guessed(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path
):
    assert (
        _main(run_pipeline_module, monkeypatch, "--demo", "--run-id", "r", "--checkpoint-dir", "cp")
        == 0
    )
    (tmp_path / "cp" / "r" / "RepoProjectResult.result.json").unlink()
    (tmp_path / "cp" / "r" / "run.choices.json").write_text(
        '{"format_version": 1', encoding="utf-8"
    )
    capsys.readouterr()

    assert (
        _main(run_pipeline_module, monkeypatch, "--resume", "r", "--demo", "--checkpoint-dir", "cp")
        == 2
    )
    assert "cannot be read" in capsys.readouterr().err


def test_a_resume_builds_only_the_stages_it_runs(run_pipeline_module, built, monkeypatch, tmp_path):
    """A stage loaded from the saved steps needs no model client, key or database."""
    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--demo",
            "--llm",
            "data",
            "--run-id",
            "r",
            "--checkpoint-dir",
            "cp",
        )
        == 0
    )
    (tmp_path / "cp" / "r" / "RepoProjectResult.result.json").unlink()

    assert _main(run_pipeline_module, monkeypatch, "--resume", "r", "--checkpoint-dir", "cp") == 0
    assert (len(built["intake"]), len(built["data"])) == (1, 1)
