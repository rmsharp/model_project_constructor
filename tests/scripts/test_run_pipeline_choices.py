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
    calls: dict = {
        "intake": [],
        "data": [],
        "state": {"intake": None, "crash": False, "intake_crash": False},
    }

    def intake(**kwargs):
        calls["intake"].append(kwargs)

        def run():
            if calls["state"]["intake_crash"]:
                raise _Crash
            return calls["state"]["intake"] or mod.load_intake_fixture()

        return run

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
        # A saved address with no secret can be reused, so leaving it out is a way back.
        (["--db-url", "sqlite:///other.db"], "give the address it was made with, or leave it out"),
        (["--intake-fixture", "x.yaml"], "read only by --llm both"),
        (["--model", "m2"], "--model is 'm2' now but was 'claude-opus-4-7'"),
        (["--host", "github"], "--host is 'github' now but was 'gitlab'"),
        (["--inventory-from-intake"], "--inventory-from-intake was given, but the run was made "),
        (["--curated-inventory", "inv.json"], "--curated-inventory is '"),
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
    assert "leave it out" not in shown.err  # the withheld address is not saved to fall back on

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


# ------------------------------------------------- the review of Session 330's first version ----


def _finish_then_reopen_website(module, monkeypatch, cp: Path, run_id: str, *args: str) -> None:
    """Run to the end, then remove the result so a resume runs the website stage alone."""
    assert _main(module, monkeypatch, *args, "--run-id", run_id, "--checkpoint-dir", str(cp)) == 0
    (cp / run_id / "RepoProjectResult.result.json").unlink()


def test_a_database_server_named_in_the_query_string_is_held_to(
    run_pipeline_module, built, monkeypatch, capsys
):
    """The first version compared only the parameter NAMES, so a resume could switch servers."""
    url = f"postgresql://reader:{SECRET}@/claims?host=db.prod.internal"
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
        "q",
        "--checkpoint-dir",
        "cp",
    )
    capsys.readouterr()

    other = url.replace("db.prod.internal", "db.other.internal")
    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--resume",
            "q",
            "--db-url",
            other,
            "--checkpoint-dir",
            "cp",
        )
        == 2
    )
    shown = capsys.readouterr()
    assert "its query string differs" in shown.err and SECRET not in shown.out + shown.err
    assert "db.prod.internal" not in shown.out + shown.err  # the query string is never shown
    # Leaving --db-url out is no way back for an address that was withheld.
    assert "give the address it was made with; or start a new run" in shown.err

    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--resume",
            "q",
            "--db-url",
            url,
            "--checkpoint-dir",
            "cp",
        )
        == 0
    )
    assert built["data"][-1]["db_url"] == url


def test_a_namespace_holding_a_credential_is_refused_without_being_shown(
    run_pipeline_module, monkeypatch, capsys, tmp_path
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MPC_NAMESPACE", f"https://oauth2:{SECRET}@gitlab.example.com/grp")
    assert _main(run_pipeline_module, monkeypatch, "--demo", "--checkpoint-dir", "cp") == 2
    shown = capsys.readouterr()
    assert "MPC_NAMESPACE must be a group path" in shown.err
    assert SECRET not in shown.out + shown.err
    assert not (tmp_path / "cp").exists()


def test_a_live_resume_still_refuses_an_mpc_host_naming_another_host(
    run_pipeline_module, built, monkeypatch, capsys
):
    monkeypatch.setattr(
        run_pipeline_module, "build_website_runner", lambda **_k: ((lambda *_a: None), None)
    )
    monkeypatch.setattr(
        run_pipeline_module,
        "run_pipeline",
        lambda config, **_r: __import__(
            "model_project_constructor.orchestrator.pipeline", fromlist=["PipelineResult"]
        ).PipelineResult(run_id=config.run_id, status="COMPLETE"),
    )
    monkeypatch.setenv("MPC_NAMESPACE", "acme")
    args = ("--demo", "--live", "--host", "github", "--run-id", "g", "--checkpoint-dir", "cp")
    assert _main(run_pipeline_module, monkeypatch, *args) == 0
    capsys.readouterr()

    monkeypatch.setenv("MPC_HOST", "gitlab")
    assert _main(run_pipeline_module, monkeypatch, "--resume", "g", "--checkpoint-dir", "cp") == 2
    assert "disagrees with MPC_HOST=gitlab" in capsys.readouterr().err


def test_a_scripted_interview_is_held_to_its_script_path(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path
):
    (tmp_path / "script.yaml").write_text("stakeholder_id: s\n", encoding="utf-8")
    (tmp_path / "other.yaml").write_text("stakeholder_id: s\n", encoding="utf-8")
    _crash_after_intake(
        run_pipeline_module,
        monkeypatch,
        built,
        "--llm",
        "both",
        "--intake-fixture",
        "script.yaml",
        "--run-id",
        "s",
        "--checkpoint-dir",
        "cp",
    )
    capsys.readouterr()

    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--resume",
            "s",
            "--intake-fixture",
            "other.yaml",
            "--checkpoint-dir",
            "cp",
        )
        == 2
    )
    assert "--intake-fixture is '" in capsys.readouterr().err

    # The data stage is what runs again: the script is not read, so an edit to it is no reason
    # to refuse (only the stage that reads a file has its content checked).
    (tmp_path / "script.yaml").write_text("stakeholder_id: edited\n", encoding="utf-8")
    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--resume",
            "s",
            "--intake-fixture",
            "script.yaml",
            "--checkpoint-dir",
            "cp",
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "DEMONSTRATION" not in out
    assert f"--model {run_pipeline_module.PILOT_DEFAULT_MODEL}" in out
    assert len(built["intake"]) == 1


def test_a_curated_inventory_is_checked_when_the_adapter_reads_it_again(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path
):
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "sample_curated_inventory.json"
    inventory = tmp_path / "inv.json"
    inventory.write_bytes(fixture.read_bytes())
    built["state"]["intake_crash"] = True
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_pipeline.py",
            "--demo",
            "--curated-inventory",
            "inv.json",
            "--run-id",
            "c",
            "--checkpoint-dir",
            "cp",
        ],
    )
    with pytest.raises(_Crash):
        run_pipeline_module.main()
    built["state"]["intake_crash"] = False
    capsys.readouterr()

    inventory.write_bytes(fixture.read_bytes() + b"\n")
    assert _main(run_pipeline_module, monkeypatch, "--resume", "c", "--checkpoint-dir", "cp") == 2
    assert "--curated-inventory: " in capsys.readouterr().err

    inventory.write_bytes(fixture.read_bytes())
    assert _main(run_pipeline_module, monkeypatch, "--resume", "c", "--checkpoint-dir", "cp") == 0
    assert f"--curated-inventory {inventory.resolve()}" in capsys.readouterr().out


def test_what_is_used_only_by_a_stage_is_not_asked_for_when_that_stage_is_loaded(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path
):
    """The model settings, a withheld database and a blank variable, at a website-only resume."""
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    url = f"postgresql://reader:{SECRET}@db.internal/claims"
    _finish_then_reopen_website(
        run_pipeline_module,
        monkeypatch,
        tmp_path / "cp",
        "w",
        "--demo",
        "--llm",
        "data",
        "--provider",
        "bedrock",
        "--db-url",
        url,
    )
    capsys.readouterr()
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("MPC_NAMESPACE", "  ")

    assert _main(run_pipeline_module, monkeypatch, "--resume", "w", "--checkpoint-dir", "cp") == 0
    assert len(built["data"]) == 1


def test_a_run_made_before_choices_were_kept_is_refused_by_what_it_holds(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path
):
    """A real interview beside the example's data; and --demo where nothing is the example."""
    (tmp_path / "script.yaml").write_text("stakeholder_id: s\n", encoding="utf-8")
    built["state"]["intake"] = run_pipeline_module.load_intake_fixture().model_copy(
        update={"business_problem": "A problem a stakeholder described."}
    )
    mixed = ("--llm", "both", "--intake-fixture", "script.yaml")
    _finish_then_reopen_website(run_pipeline_module, monkeypatch, tmp_path / "cp", "m", *mixed)
    (tmp_path / "cp" / "m" / "run.choices.json").unlink()
    capsys.readouterr()
    assert (
        _main(run_pipeline_module, monkeypatch, "--resume", "m", "--demo", "--checkpoint-dir", "cp")
        == 2
    )
    assert "holds a real interview" in capsys.readouterr().err

    _crash_after_intake(
        run_pipeline_module, monkeypatch, built, *mixed, "--run-id", "r", "--checkpoint-dir", "cp"
    )
    (tmp_path / "cp" / "r" / "run.choices.json").unlink()
    capsys.readouterr()
    assert (
        _main(
            run_pipeline_module,
            monkeypatch,
            "--resume",
            "r",
            "--demo",
            "--llm",
            "data",
            "--checkpoint-dir",
            "cp",
        )
        == 2
    )
    assert "nothing in this run is the built-in example" in capsys.readouterr().err


def test_a_run_whose_runners_cannot_be_built_leaves_no_folder(
    run_pipeline_module, monkeypatch, tmp_path
):
    """The choices are saved after the runners are built, so a retry is not 'already exists'."""
    from model_project_constructor.orchestrator.config import ConfigError

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_pipeline.py",
            "--demo",
            "--live",
            "--host",
            "gitlab",
            "--run-id",
            "nobuild",
            "--checkpoint-dir",
            "cp",
        ],
    )
    with pytest.raises(ConfigError, match="GITLAB_TOKEN"):
        run_pipeline_module.main()
    assert not (tmp_path / "cp" / "nobuild").exists()


def test_a_run_started_elsewhere_meanwhile_is_reported_not_overwritten(
    run_pipeline_module, monkeypatch, capsys, tmp_path
):
    def _taken(*_args, **_kwargs):
        raise FileExistsError

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(run_pipeline_module.CheckpointStore, "save_choices", _taken)
    assert (
        _main(run_pipeline_module, monkeypatch, "--demo", "--run-id", "x", "--checkpoint-dir", "cp")
        == 2
    )
    assert "started by something else" in capsys.readouterr().err


def test_the_banner_marks_a_demonstration_and_lists_what_a_resume_reused(
    run_pipeline_module, built, monkeypatch, capsys, tmp_path
):
    monkeypatch.setenv("MPC_HOST_URL", "https://gitlab.corp")
    _crash_after_intake(
        run_pipeline_module,
        monkeypatch,
        built,
        "--demo",
        "--llm",
        "data",
        "--model",
        "m1",
        "--run-id",
        "b",
        "--checkpoint-dir",
        "cp",
    )
    assert (
        "DEMONSTRATION: the built-in example interview, not a real one" in capsys.readouterr().out
    )
    monkeypatch.delenv("MPC_HOST_URL")

    assert _main(run_pipeline_module, monkeypatch, "--resume", "b", "--checkpoint-dir", "cp") == 0
    out = capsys.readouterr().out
    assert "    --model m1\n" in out and "    MPC_HOST_URL=https://gitlab.corp\n" in out
