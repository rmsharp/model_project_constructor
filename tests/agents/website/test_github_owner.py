"""A GitHub project is created where the operator said, or not at all (readiness audit, finding R2).

GitHub creates a repository in an organisation (``POST /orgs/{org}/repos``) or for the token's own
user (``POST /user/repos``), and nowhere else: there is no endpoint for another person's account.
The adapter treated any name that was not an organisation as a user and used the personal route, so
a name that belonged to someone else created the project in the TOKEN OWNER's account and the run
reported success. The ``my-org`` the pipeline script used to fall back to made that likely.

The adapter now asks ``GET /user`` whose token it holds and uses the personal route only when the
operator named that account, and the script no longer has a default for a live run
(``tests/scripts/test_run_pipeline_host.py``). These tests run both through ``FakeGitHub``, in which
``someone-else`` is a real account that is nobody's to create in, and ``acme`` an organisation.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from model_project_constructor.agents.website.agent import WebsiteAgent
from model_project_constructor.agents.website.graph import build_website_graph
from model_project_constructor.agents.website.protocol import RepoClientError
from model_project_constructor.schemas.v1.repo import RepoTarget
from tests.agents.website.github_host import TOKEN, FakeGitHub, adapter_on
from tests.agents.website.loopback import serving_raw
from tests.agents.website.success_hosts import is_clean

REPO_ROOT = Path(__file__).resolve().parents[3]
SLUG = "subrogation-recovery-model"


def _target(namespace: str) -> RepoTarget:
    return RepoTarget(
        host_url="https://api.github.com",
        namespace=namespace,
        project_name_hint="Subrogation Recovery Model",
        visibility="private",
    )


def _agent(host: FakeGitHub) -> WebsiteAgent:
    agent = WebsiteAgent(adapter_on(host), ci_platform="github")
    agent.graph = build_website_graph(adapter_on(host), sleep=lambda _seconds: None)
    return agent


def _posts(host: FakeGitHub) -> list[str]:
    return [seen.path for seen in host.requests if seen.method == "POST"]


# ---------------------------------------------------------------------------
# The adapter
# ---------------------------------------------------------------------------


def test_an_organisation_gets_the_organisation_route() -> None:
    host = FakeGitHub()

    info = adapter_on(host).create_project(namespace="acme", name="foo", visibility="private")

    assert info.id == "acme/foo"
    assert _posts(host) == ["/orgs/acme/repos"]
    assert [seen.path for seen in host.requests if seen.method == "GET"] == ["/orgs/acme"]


@pytest.mark.parametrize("named", ["octocat", "OctoCat", "OCTOCAT"])
def test_the_token_owners_own_name_gets_the_personal_route_whatever_its_case(named: str) -> None:
    """Logins are not case sensitive; the project is made under the name GitHub gives it."""
    host = FakeGitHub(login="octocat")

    info = adapter_on(host).create_project(namespace=named, name="foo", visibility="private")

    assert info.id == "octocat/foo"
    assert _posts(host) == ["/user/repos"]
    assert host.repo("octocat/foo").owner == "octocat"


@pytest.mark.parametrize(
    "named", ["someone-else", "Someone-Else", "no-such-account", "octocat-fan", "oct"]
)
def test_a_name_that_is_not_an_organisation_or_the_token_owner_creates_nothing(named: str) -> None:
    """The audit's R2: used to create ``octocat/foo`` and say it had been made for ``named``."""
    host = FakeGitHub(login="octocat")

    with pytest.raises(RepoClientError) as caught:
        adapter_on(host).create_project(namespace=named, name="foo", visibility="private")

    message = str(caught.value)
    assert named in message and "octocat" in message and "organization" in message
    assert _posts(host) == []
    assert host.repos == {}


def test_a_person_the_token_does_not_belong_to_is_refused_even_though_the_account_exists() -> None:
    """``GET /users/someone-else`` is a 200, which the old lookup took for permission."""
    host = FakeGitHub(login="octocat", people=("someone-else",))
    assert host.handle("GET", "/users/someone-else")[0] == 200

    with pytest.raises(RepoClientError, match="someone-else"):
        adapter_on(host).create_project(namespace="someone-else", name="foo", visibility="private")

    assert host.repos == {}


@pytest.mark.parametrize("status", [401, 403, 404, 500])
def test_a_token_that_cannot_say_whose_it_is_creates_nothing(status: int) -> None:
    """An installation token (and the ``GITHUB_TOKEN`` of a workflow) is refused ``GET /user``."""
    host = FakeGitHub()
    ordinary = host.transport()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/user":
            return httpx.Response(
                status, json={"message": "Resource not accessible by integration"}
            )
        return ordinary(request)

    adapter = adapter_on(host)
    adapter._client = httpx.Client(
        base_url=adapter._client.base_url,
        headers=adapter._client.headers,
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(RepoClientError, match=rf"owner lookup failed for 'octocat': {status} "):
        adapter.create_project(namespace="octocat", name="foo", visibility="private")

    assert host.repos == {}


def test_what_the_host_says_the_account_is_called_cannot_put_a_control_code_in_the_message() -> (
    None
):
    host = FakeGitHub(login="octo\x1b]0;PWNED\x07cat")

    with pytest.raises(RepoClientError) as caught:
        adapter_on(host).create_project(namespace="someone-else", name="foo", visibility="private")

    assert is_clean(str(caught.value))
    assert "PWNED" in str(caught.value)  # the words stay; the codes that act on a terminal do not


# ---------------------------------------------------------------------------
# The whole agent and the real script
# ---------------------------------------------------------------------------


def test_the_agent_fails_for_a_name_that_is_not_the_operators_and_leaves_nothing_behind(
    intake_report: Any, data_report: Any
) -> None:
    host = FakeGitHub(login="octocat")

    result = _agent(host).run(intake_report, data_report, _target("someone-else"))

    assert result.status == "FAILED"
    assert (result.failure_reason or "").startswith("repo_error: ")
    assert "someone-else" in (result.failure_reason or "")
    assert host.repos == {}


def test_the_agent_completes_a_project_in_the_operators_own_account(
    intake_report: Any, data_report: Any
) -> None:
    host = FakeGitHub(login="octocat")

    result = _agent(host).run(intake_report, data_report, _target("octocat"))

    assert result.status == "COMPLETE", result.failure_reason
    assert result.project_url == f"https://github.com/octocat/{SLUG}"
    assert ".github/workflows/ci.yml" in host.files(f"octocat/{SLUG}")


def _run_script(
    host: FakeGitHub, namespace: str | None, tmp_path: Path
) -> subprocess.CompletedProcess[str]:
    with serving_raw(host.raw_reply) as server:
        env = dict(os.environ)
        env.update(MPC_HOST="github", MPC_HOST_URL=server.url, GITHUB_TOKEN=TOKEN)
        env.pop("MPC_NAMESPACE", None)
        if namespace is not None:
            env["MPC_NAMESPACE"] = namespace
        return subprocess.run(
            [
                sys.executable,
                "scripts/run_pipeline.py",
                "--demo",
                "--live",
                "--host",
                "github",
                "--run-id",
                "r2",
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


def test_the_pipeline_script_makes_a_project_in_the_operators_own_account(tmp_path: Path) -> None:
    host = FakeGitHub(login="octocat", token=TOKEN)

    done = _run_script(host, "octocat", tmp_path)

    assert done.returncode == 0, done.stdout + done.stderr
    (name,) = host.repos
    assert name.startswith("octocat/")


def test_the_pipeline_script_creates_nothing_for_someone_elses_name(tmp_path: Path) -> None:
    """The audit's scenario end to end: a name that is a person, a live run, and a token whose
    owner is somebody else. It used to exit 0 with the project in the token owner's account."""
    host = FakeGitHub(login="octocat", token=TOKEN)

    done = _run_script(host, "someone-else", tmp_path)

    shown = done.stdout + done.stderr
    assert done.returncode == 1, shown
    assert "Traceback" not in shown
    # The refusal is the owner rule's, not some other reason the creation might fail.
    assert "'someone-else' is not an organization this token can see" in shown, shown
    assert "not the account the token belongs to ('octocat')" in shown, shown
    # The host was asked who owns the name and whose token it is, and nothing was created.
    assert [(seen.method, seen.path) for seen in host.requests] == [
        ("GET", "/orgs/someone-else"),
        ("GET", "/user"),
    ]
    assert host.repos == {}


def test_the_pipeline_script_refuses_a_live_run_with_no_owner_before_any_request(
    tmp_path: Path,
) -> None:
    host = FakeGitHub(login="octocat", token=TOKEN)

    done = _run_script(host, None, tmp_path)

    assert done.returncode == 2, done.stdout + done.stderr
    assert "MPC_NAMESPACE" in done.stderr and "Traceback" not in done.stderr
    assert host.requests == [] and host.repos == {}
