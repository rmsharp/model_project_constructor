"""A repository the GitHub adapter creates can be committed to (readiness audit, finding B3).

``create_project`` sent only a name and a visibility, so GitHub made an EMPTY repository, and
``commit_files`` then used the git database API, which GitHub refuses on an empty repository. Every
real run should have failed, and the 148 connector tests passed regardless because no stand-in
modelled an empty repository.

These tests run the real adapter, and the whole agent, against ``github_host.FakeGitHub``, which
refuses the git database calls on a repository with no commit as GitHub's guide says it does. The
first group holds the stand-in to that rule: a stand-in that stopped refusing would let every
test below pass for the wrong reason.

Not tested, because it cannot be here: a real GitHub. Whether ``auto_init`` makes the first commit
visible to the git database API at once is not documented (``BACKLOG.md``, audit §6.4 R7), which is
why a failed first attempt is retried by the graph (``test_retry.py``).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from model_project_constructor.agents.website.agent import WebsiteAgent
from model_project_constructor.agents.website.graph import build_website_graph
from model_project_constructor.agents.website.protocol import RepoClientError
from model_project_constructor.agents.website.state import MAX_COMMIT_ATTEMPTS
from model_project_constructor.schemas.v1.repo import RepoTarget
from tests.agents.website.github_host import TOKEN, FakeGitHub, adapter_on
from tests.agents.website.loopback import serving_raw

REPO_ROOT = Path(__file__).resolve().parents[3]
FILES = {
    "README.md": "# generated\n",
    "src/model.py": "x = 1\n",
    ".github/workflows/ci.yml": "name: ci\n",
}
NEW_REPO = {"name": "foo", "private": True}  # what the adapter sent before this fix
PROJECT = "acme/subrogation-recovery-model"


def _target() -> RepoTarget:
    return RepoTarget(
        host_url="https://api.github.com",
        namespace="acme",
        project_name_hint="Subrogation Recovery Model",
        visibility="private",
    )


def _agent(host: FakeGitHub) -> WebsiteAgent:
    agent = WebsiteAgent(adapter_on(host), ci_platform="github")
    # A refused commit is retried after a real 1 s and 2 s sleep; skip them.
    agent.graph = build_website_graph(adapter_on(host), sleep=lambda _seconds: None)
    return agent


# ---------------------------------------------------------------------------
# The stand-in refuses what GitHub refuses
# ---------------------------------------------------------------------------

GIT_CALLS = [
    ("GET", "/repos/acme/foo/git/ref/heads/main", None),
    ("GET", "/repos/acme/foo/git/commits/abc", None),
    ("POST", "/repos/acme/foo/git/blobs", {"content": "x", "encoding": "utf-8"}),
    ("POST", "/repos/acme/foo/git/trees", {"tree": []}),
    ("POST", "/repos/acme/foo/git/commits", {"message": "m", "tree": "t", "parents": []}),
]


@pytest.mark.parametrize(("method", "path", "body"), GIT_CALLS)
def test_the_host_answers_409_to_each_git_call_the_adapter_makes_on_a_repository_with_no_commit(
    method: str, path: str, body: object
) -> None:
    host = FakeGitHub()
    assert host.handle("POST", "/orgs/acme/repos", NEW_REPO)[0] == 201
    assert host.repo("acme/foo").empty

    status, payload = host.handle(method, path, body)

    assert status == 409
    assert isinstance(payload, dict) and payload["message"] == "Git Repository is empty."


def test_the_host_makes_a_first_commit_only_when_it_is_asked_to() -> None:
    host = FakeGitHub()
    host.handle("POST", "/orgs/acme/repos", {**NEW_REPO, "auto_init": False})
    host.handle("POST", "/orgs/acme/repos", {"name": "bar", "private": True, "auto_init": True})
    assert host.repo("acme/foo").empty
    assert not host.repo("acme/bar").empty
    assert host.files("acme/bar") == {"README.md": "# bar\n"}


def test_what_the_adapter_used_to_do_fails_at_the_first_commit_with_the_hosts_409() -> None:
    """The audit's finding in one test: a repository made as the adapter used to make it."""
    host = FakeGitHub()
    host.handle("POST", "/orgs/acme/repos", NEW_REPO)

    with pytest.raises(RepoClientError, match=r"409.*Git Repository is empty"):
        adapter_on(host).commit_files(
            project_id="acme/foo", branch="main", files=FILES, message="scaffold"
        )

    assert host.repo("acme/foo").empty


# ---------------------------------------------------------------------------
# The fix: ask for the first commit
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("visibility", "private"), [("private", True), ("internal", True), ("public", False)]
)
def test_create_project_asks_for_a_first_commit(visibility: str, private: bool) -> None:
    host = FakeGitHub()

    adapter_on(host).create_project(namespace="acme", name="foo", visibility=visibility)

    assert host.bodies("POST", "/orgs/acme/repos") == [
        {"name": "foo", "private": private, "auto_init": True}
    ]
    assert not host.repo("acme/foo").empty


@pytest.mark.parametrize("branch", ["main", "trunk", "master"])
def test_the_files_land_on_the_branch_the_host_created(branch: str) -> None:
    host = FakeGitHub(default_branch=branch)
    adapter = adapter_on(host)

    info = adapter.create_project(namespace="acme", name="foo", visibility="private")
    commit = adapter.commit_files(
        project_id=info.id, branch=info.default_branch, files=FILES, message="scaffold"
    )

    assert info.id == "acme/foo" and info.default_branch == branch
    assert host.files("acme/foo", branch) == FILES
    assert host.repo("acme/foo").refs[f"heads/{branch}"] == commit.sha
    assert host.messages("acme/foo") == ["scaffold", "Initial commit"]


def test_a_file_set_with_no_readme_keeps_the_stub_the_host_made() -> None:
    """The first commit holds a one-line README. The scaffold always writes its own, which
    replaces it (above); a caller that does not would find the stub beside its files."""
    host = FakeGitHub()
    adapter = adapter_on(host)
    info = adapter.create_project(namespace="acme", name="foo", visibility="private")
    only = {"src/model.py": "x = 1\n"}

    adapter.commit_files(project_id=info.id, branch="main", files=only, message="m")

    assert host.files("acme/foo") == {"README.md": "# foo\n", **only}


# ---------------------------------------------------------------------------
# The whole agent, and the real script, against the same host
# ---------------------------------------------------------------------------


def test_a_whole_run_completes_against_a_host_that_refuses_an_empty_repository(
    intake_report: Any, data_report: Any
) -> None:
    host = FakeGitHub()

    result = _agent(host).run(intake_report, data_report, _target())

    assert result.status == "COMPLETE", result.failure_reason
    assert result.project_url == f"https://github.com/{PROJECT}"
    files = host.files(PROJECT)
    assert ".github/workflows/ci.yml" in files
    assert files["README.md"] != "# subrogation-recovery-model\n"  # the scaffold's, not the stub
    assert host.messages(PROJECT) == [
        "feat: scaffold model project (intake + data + governance)",
        "Initial commit",
    ]
    assert sorted(result.files_created) == sorted(set(files) - set())


def test_a_host_that_leaves_the_repository_empty_is_a_loud_failure_that_says_why(
    intake_report: Any, data_report: Any
) -> None:
    """An organisation whose rules block the initial push leaves an ``auto_init`` repository empty
    (reported on GitHub's community pages, not documented). The run must say so, and not report
    success for a project with nothing in it."""
    host = FakeGitHub(honours_auto_init=False)

    result = _agent(host).run(intake_report, data_report, _target())

    assert result.status == "FAILED"
    reason = result.failure_reason or ""
    assert reason.startswith("repo_error_retry_exhausted:"), reason
    assert "409" in reason and "Git Repository is empty" in reason
    assert f"after {MAX_COMMIT_ATTEMPTS} attempts" in reason
    assert host.repo(PROJECT).empty
    lookups = host.bodies("GET", f"/repos/{PROJECT}/git/ref/heads/main")
    assert len(lookups) == MAX_COMMIT_ATTEMPTS


def test_the_pipeline_script_completes_a_live_github_run(tmp_path: Path) -> None:
    """The real script as a subprocess, at a real socket in front of the same host: the command
    line, the configuration, the adapter, the graph and the checkpoints are all the shipped ones."""
    host = FakeGitHub(token=TOKEN)
    with serving_raw(host.raw_reply) as server:
        env = dict(os.environ)
        env.update(
            MPC_HOST="github", MPC_HOST_URL=server.url, MPC_NAMESPACE="acme", GITHUB_TOKEN=TOKEN
        )
        done = subprocess.run(
            [
                sys.executable,
                "scripts/run_pipeline.py",
                "--demo",
                "--live",
                "--host",
                "github",
                "--run-id",
                "b3",
                "--checkpoint-dir",
                str(tmp_path / "checkpoints"),
            ],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            stdin=subprocess.DEVNULL,
            timeout=300,
        )

    shown = done.stdout + done.stderr
    assert done.returncode == 0, shown
    assert "Traceback" not in shown and TOKEN not in shown
    (name,) = host.repos
    files = host.files(name)
    assert ".github/workflows/ci.yml" in files and "pyproject.toml" in files
    assert len(host.messages(name)) == 2
