"""The generated GitHub workflow runs on the branch the host created (readiness audit, finding R3).

It used to say ``branches: [main]`` whatever the repository's default branch was called. An
organisation or a person can set the default branch name of new repositories, so a project made
on ``trunk`` or ``master`` got a workflow that never ran and said nothing about it.

The branch is also a value the HOST chose (it is read from the creation reply), so it is held to
the same standard as every other host value here: written into the file as a quoted scalar that no
name can climb out of.
"""

from __future__ import annotations

from typing import Any

import pytest
import yaml

from model_project_constructor.agents.website.agent import WebsiteAgent
from model_project_constructor.agents.website.fake_client import FakeRepoClient
from model_project_constructor.agents.website.governance_templates import (
    DEFAULT_BRANCH,
    CIHostConfig,
    build_governance_files,
    render_github_actions_ci,
    render_gitlab_ci,
)
from model_project_constructor.agents.website.protocol import ProjectInfo
from model_project_constructor.schemas.v1.repo import RepoTarget

WORKFLOW = ".github/workflows/ci.yml"
JOBS = {"lint", "test", "governance"}


def _triggers(text: str) -> dict[str, Any]:
    """The workflow's ``on:`` mapping. PyYAML reads the bare key ``on`` as the boolean ``True``
    (YAML 1.1), which is how the other tests in this package reach it as well."""
    document = yaml.safe_load(text)
    assert set(document["jobs"]) == JOBS
    triggers = document[True]
    assert isinstance(triggers, dict)
    return triggers


def test_the_branch_defaults_to_main_and_both_triggers_name_it() -> None:
    triggers = _triggers(render_github_actions_ci())
    assert DEFAULT_BRANCH == "main"
    assert triggers == {"push": {"branches": ["main"]}, "pull_request": {"branches": ["main"]}}


@pytest.mark.parametrize("branch", ["trunk", "master", "develop", "release/1.0_rc-2", "Main"])
def test_the_workflow_runs_on_the_branch_it_is_given(branch: str) -> None:
    triggers = _triggers(render_github_actions_ci(default_branch=branch))
    assert triggers["push"]["branches"] == [branch]
    assert triggers["pull_request"]["branches"] == [branch]


@pytest.mark.parametrize(
    "branch",
    [
        # Each would end the list, add a key, start a comment or change a type if written bare.
        "main]\njobs: {}\n#",
        "main], x: [y",
        "main\n  evil:\n    runs-on: attacker",
        "a: b",
        "x #y",
        "{a: b}",
        "*",
        "&anchor",
        'say "hi"',
        "back\\slash",
        "true",
        "null",
        "123",
        "1e3",
        "é-ü",
        "tab\there",
        "\x1b]0;title\x07",
        "del\x7fchar",
        "\U0001f600-branch",
        "line\x85break",
        "sep\u2028arator",
        "\ufeffbom",
    ],
)
def test_a_branch_name_cannot_climb_out_of_its_scalar(branch: str) -> None:
    """Whatever the name holds, the file is the same workflow, with that name and no other text as
    the filter, and the file is ASCII whatever the name is made of (a name outside the BMP written
    as ``json.dumps`` writes it is a surrogate pair, which YAML refuses)."""
    text = render_github_actions_ci(default_branch=branch)
    assert text.isascii()
    triggers = _triggers(text)
    assert triggers == {
        "push": {"branches": [branch]},
        "pull_request": {"branches": [branch]},
    }
    assert yaml.safe_load(text)["jobs"]["lint"]["runs-on"] == "ubuntu-latest"


@pytest.mark.parametrize(
    ("branch", "pattern"),
    [
        # ``+`` repeats the character before it in a branch filter and a leading ``!`` negates the
        # pattern; both may stand in a Git branch name, so each is escaped. Left bare, ``release+1``
        # matches ``releaseee1`` and never itself: CI that does not run and says nothing.
        ("release+1", "release\\+1"),
        ("a+b+c", "a\\+b\\+c"),
        ("c++", "c\\+\\+"),
        ("!tag", "\\!tag"),
        ("a!b", "a!b"),
        # A lone surrogate is not a character YAML can hold; a replacement character stands for it.
        ("\ud800", "\ufffd"),
        ("x\udc00y", "x\ufffdy"),
    ],
)
def test_what_a_branch_filter_reads_as_special_is_escaped_so_it_matches_the_name_only(
    branch: str, pattern: str
) -> None:
    text = render_github_actions_ci(default_branch=branch)
    assert text.isascii()
    assert _triggers(text) == {
        "push": {"branches": [pattern]},
        "pull_request": {"branches": [pattern]},
    }


def test_an_empty_branch_is_the_default_branch_and_not_a_filter_that_matches_nothing() -> None:
    assert _triggers(render_github_actions_ci(default_branch=""))["push"] == {"branches": ["main"]}


def test_the_rest_of_the_file_does_not_depend_on_the_branch() -> None:
    config = CIHostConfig(index_url="https://pypi.example/simple", action_prefix="mirror")
    main = render_github_actions_ci(ci_host_config=config)
    other = render_github_actions_ci(ci_host_config=config, default_branch="trunk")
    assert main.replace('"main"', '"trunk"') == other
    assert main != other


def test_the_governance_files_carry_the_branch_to_the_github_workflow_only(
    intake_report: Any, data_report: Any
) -> None:
    intake = intake_report.model_dump(mode="json")
    data = data_report.model_dump(mode="json")

    def build(platform: str, branch: str | None) -> dict[str, str]:
        extra = {} if branch is None else {"default_branch": branch}
        return build_governance_files(
            intake=intake,
            data=data,
            project_name="p",
            project_slug="p",
            ci_platform=platform,  # type: ignore[arg-type]
            **extra,
        )

    github = build("github", "trunk")
    assert _triggers(github[WORKFLOW])["push"] == {"branches": ["trunk"]}
    assert _triggers(build("github", None)[WORKFLOW])["push"] == {"branches": ["main"]}
    # GitLab's file has no branch filter, and the argument must not change it.
    assert build("gitlab", "trunk")[".gitlab-ci.yml"] == build("gitlab", None)[".gitlab-ci.yml"]
    assert build("gitlab", "trunk")[".gitlab-ci.yml"] == render_gitlab_ci()
    assert WORKFLOW not in build("gitlab", "trunk")


class _HostWithDefaultBranch(FakeRepoClient):
    """A host that creates every project on a branch of its own choosing."""

    def __init__(self, branch: str) -> None:
        super().__init__()
        self._branch = branch
        self.commit_branches: list[str] = []

    def create_project(self, *, namespace: str, name: str, visibility: str) -> ProjectInfo:
        info = super().create_project(namespace=namespace, name=name, visibility=visibility)
        self.projects[info.id].default_branch = self._branch
        return ProjectInfo(id=info.id, url=info.url, default_branch=self._branch)

    def commit_files(self, *, project_id: str, branch: str, files: dict[str, str], message: str):  # type: ignore[no-untyped-def]
        self.commit_branches.append(branch)
        return super().commit_files(
            project_id=project_id, branch=branch, files=files, message=message
        )


@pytest.mark.parametrize("branch", ["main", "trunk", "release/1.0"])
def test_a_project_made_by_the_agent_runs_its_checks_on_the_hosts_default_branch(
    intake_report: Any, data_report: Any, branch: str
) -> None:
    """Through the whole graph: the branch the host says in its creation reply is the one the
    commit goes to and the one the committed workflow names."""
    host = _HostWithDefaultBranch(branch)
    target = RepoTarget(
        host_url="https://api.github.com",
        namespace="acme",
        project_name_hint="Subrogation Recovery Model",
        visibility="private",
    )

    result = WebsiteAgent(host, ci_platform="github").run(intake_report, data_report, target)

    assert result.status == "COMPLETE", result.failure_reason
    assert host.commit_branches == [branch]
    workflow = host.get_files(result.project_id)[WORKFLOW]
    assert _triggers(workflow)["push"] == {"branches": [branch]}
