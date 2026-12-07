"""``scripts/run_pipeline.py`` keeps a run's choices, and a restart neither changes them nor fills
in the example (readiness audit of 2026-12-04: B2, F5; the operator's answer to its question Q4).

Loaded with importlib, as the other script tests are, so ``main()`` and its helpers can be called
without promoting the script to a package module.
"""

from __future__ import annotations

import importlib.util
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
