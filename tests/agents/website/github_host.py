"""A GitHub that refuses what GitHub refuses, for the tests that must know a real run would work.

Every other GitHub stand-in in this package answers a request with a canned reply chosen in advance,
so none of them can notice a request that GitHub would turn down. That is how the audit of
2026-12-04 found (finding B3) that no real GitHub run could ever have worked while 148 connector
tests passed: the repository the adapter created had no commit, and the adapter then used the git
database API, which GitHub documents as refusing an empty repository. No stand-in modelled an empty
repository, so none could say so.

This one keeps state: accounts, repositories, and per repository its blobs, trees, commits and
branches. It models these rules, each from GitHub's own documentation unless noted:

* ``POST /orgs/{org}/repos`` creates a repository in an organisation, ``POST /user/repos`` creates
  one for the AUTHENTICATED user and nobody else (there is no endpoint for another person's
  account), and a new repository has no commit, and so no branch, unless the request says
  ``auto_init`` (default false), which makes an initial commit with a README on the default branch.
* A repository with no branch is empty, and the git database calls the adapter makes on it
  (read a ref, read a commit, create a blob, a tree, a commit) answer ``409 Conflict`` (https://docs.github.com/en/rest/guides/using-the-rest-api-to-interact-with-your-git-database:
  "The REST API will return a 409 Conflict if the Git repository is empty or unavailable").
  The body ``{"message": "Git Repository is empty."}`` is as third parties report it, not as the
  documentation words it, and which of the calls refuse is the guide's word for all of them; the
  reference pages list 409 for each. Calls the adapter does not make (creating a ref, listing
  matching refs, reading a tree or a blob) are not modelled: here a ref update on an empty
  repository is answered ``422 Reference does not exist``, and the others ``404``.
* A tree with a ``base_tree`` is that tree with the entries on top, a path named again is replaced;
  a branch moves forward only to a commit that descends from its tip (``force`` is not used).
* Names of accounts and repositories are not case sensitive.

What it is NOT: GitHub. It is as faithful as the sentences above and no more, which is the same
limit every stand-in here has (``BACKLOG.md``; audit §6.4 R7: no run has ever been made against a
real GitHub). Where it was written from a documented rule the tests that use it say so.

``handle`` is the whole host; ``transport`` puts it behind ``httpx.MockTransport`` for the adapter's
own tests and ``raw_reply`` behind ``loopback.serving_raw`` for the tests that run the real script
as a subprocess.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit

import httpx

from model_project_constructor.agents.website import GitHubAdapter

#: A token the adapter accepts (printable ASCII, no whitespace); the host checks it when it is told
#: to, so a test also learns that the adapter sends the one it was given.
TOKEN = "ghp_STANDINTOKEN0123456789abcdefghijklmn"

Reply = tuple[int, object]

DOCS = "https://docs.github.com/rest"
_NAME = re.compile(r"[A-Za-z0-9._-]+")
_REASONS = {
    200: "OK",
    201: "Created",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    409: "Conflict",
    422: "Unprocessable Entity",
}


def _sha(*parts: str) -> str:
    return hashlib.sha1("\0".join(parts).encode("utf-8", "surrogatepass")).hexdigest()


def _error(status: int, message: str, **more: object) -> Reply:
    return status, {"message": message, "documentation_url": DOCS, "status": str(status), **more}


def _empty() -> Reply:
    return _error(409, "Git Repository is empty.")


@dataclass
class Commit:
    sha: str
    tree: str
    parents: list[str]
    message: str


@dataclass
class Repo:
    owner: str
    name: str
    private: bool
    default_branch: str
    blobs: dict[str, str] = field(default_factory=dict)
    trees: dict[str, dict[str, str]] = field(default_factory=dict)
    commits: dict[str, Commit] = field(default_factory=dict)
    #: ``heads/main`` to the sha of the commit at its tip.
    refs: dict[str, str] = field(default_factory=dict)

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def empty(self) -> bool:
        """GitHub calls a repository without branches empty."""
        return not self.refs


@dataclass(frozen=True)
class Seen:
    """One request the host received: what the test can assert about what was sent."""

    method: str
    path: str
    body: object


class FakeGitHub:
    """An in-memory GitHub. ``login`` is the account the token belongs to.

    ``organisations`` are organisations the token's owner can create repositories in; ``people``
    are other users' accounts, which exist but are nobody's to create a repository in.
    ``honours_auto_init=False`` models an organisation whose rules block the initial push, which
    GitHub's community reports as leaving a new repository empty whatever the request asked for.
    ``token``, when given, must be the bearer token of every request.
    """

    def __init__(
        self,
        *,
        login: str = "octocat",
        organisations: tuple[str, ...] = ("acme",),
        people: tuple[str, ...] = ("someone-else",),
        default_branch: str = "main",
        honours_auto_init: bool = True,
        token: str | None = None,
    ) -> None:
        self.login = login
        self.organisations = {name.lower(): name for name in organisations}
        self.people = {name.lower(): name for name in people}
        self.default_branch = default_branch
        self.honours_auto_init = honours_auto_init
        self.token = token
        self.repos: dict[str, Repo] = {}
        self.requests: list[Seen] = []

    # ------------------------------------------------------------------ the host

    def handle(
        self, method: str, path: str, body: object = None, authorization: str | None = None
    ) -> Reply:
        self.requests.append(Seen(method, path, body))
        if self.token is not None and authorization != f"Bearer {self.token}":
            return _error(401, "Bad credentials")
        parts = [unquote(part) for part in path.strip("/").split("/")]
        match (method, *parts):
            case ("GET", "user"):
                return 200, {"login": self.login, "type": "User"}
            case ("GET", "orgs", name):
                found = self.organisations.get(name.lower())
                return (
                    (200, {"login": found, "type": "Organization"})
                    if found
                    else _error(404, "Not Found")
                )
            case ("GET", "users", name):
                found = self._account(name)
                return (200, {"login": found}) if found else _error(404, "Not Found")
            case ("POST", "orgs", name, "repos"):
                found = self.organisations.get(name.lower())
                return self._create(found, body) if found else _error(404, "Not Found")
            case ("POST", "user", "repos"):
                return self._create(self.login, body)
            case ("GET", "repos", owner, name):
                repo = self._repo(owner, name)
                return (200, self._shape(repo)) if repo else _error(404, "Not Found")
            case _ if len(parts) > 4 and parts[0] == "repos" and parts[3] == "git":
                repo = self._repo(parts[1], parts[2])
                if repo is None:
                    return _error(404, "Not Found")
                return self._git(method, repo, parts[4:], body)
            case _:
                return _error(404, "Not Found")

    def _account(self, name: str) -> str | None:
        if name.lower() == self.login.lower():
            return self.login
        return self.people.get(name.lower()) or self.organisations.get(name.lower())

    def _repo(self, owner: str, name: str) -> Repo | None:
        return self.repos.get(f"{owner}/{name}".lower())

    @staticmethod
    def _shape(repo: Repo) -> dict[str, object]:
        return {
            "full_name": repo.full_name,
            "html_url": f"https://github.com/{repo.full_name}",
            "default_branch": repo.default_branch,
            "private": repo.private,
        }

    def _create(self, owner: str, body: object) -> Reply:
        if not isinstance(body, dict) or not isinstance(body.get("name"), str):
            return _error(
                422,
                "Repository creation failed.",
                errors=[{"resource": "Repository", "code": "missing_field", "field": "name"}],
            )
        name = body["name"]
        if not _NAME.fullmatch(name):
            return _error(
                422,
                "Repository creation failed.",
                errors=[{"resource": "Repository", "code": "invalid", "field": "name"}],
            )
        if f"{owner}/{name}".lower() in self.repos:
            return _error(
                422,
                "Repository creation failed.",
                errors=[
                    {
                        "resource": "Repository",
                        "code": "custom",
                        "field": "name",
                        "message": "name already exists on this account",
                    }
                ],
            )
        repo = Repo(
            owner=owner,
            name=name,
            private=bool(body.get("private", False)),
            default_branch=self.default_branch,
        )
        self.repos[f"{owner}/{name}".lower()] = repo
        if body.get("auto_init") is True and self.honours_auto_init:
            blob = _sha("blob", "README.md")
            repo.blobs[blob] = f"# {name}\n"
            tree = _sha("tree", blob)
            repo.trees[tree] = {"README.md": blob}
            commit = Commit(_sha("commit", tree), tree, [], "Initial commit")
            repo.commits[commit.sha] = commit
            repo.refs[f"heads/{repo.default_branch}"] = commit.sha
        return 201, self._shape(repo)

    # --------------------------------------------------------------- git database

    def _git(self, method: str, repo: Repo, rest: list[str], body: object) -> Reply:
        data = body if isinstance(body, dict) else {}
        match (method, *rest):
            case ("GET", "ref", *ref):
                if repo.empty:
                    return _empty()
                sha = repo.refs.get("/".join(ref))
                if sha is None:
                    return _error(404, "Not Found")
                name = "/".join(ref)
                return 200, {"ref": f"refs/{name}", "object": {"type": "commit", "sha": sha}}
            case ("GET", "commits", sha):
                if repo.empty:
                    return _empty()
                commit = repo.commits.get(sha)
                if commit is None:
                    return _error(404, "Not Found")
                return 200, {
                    "sha": commit.sha,
                    "message": commit.message,
                    "tree": {"sha": commit.tree},
                    "parents": [{"sha": parent} for parent in commit.parents],
                }
            case ("POST", "blobs"):
                if repo.empty:
                    return _empty()
                content, encoding = data.get("content"), data.get("encoding", "utf-8")
                if not isinstance(content, str) or encoding != "utf-8":
                    return _error(422, "Invalid request.")
                sha = _sha("blob", content)
                repo.blobs[sha] = content
                return 201, {"sha": sha}
            case ("POST", "trees"):
                if repo.empty:
                    return _empty()
                return self._tree(repo, data)
            case ("POST", "commits"):
                if repo.empty:
                    return _empty()
                return self._commit(repo, data)
            case ("PATCH", "refs", *ref):
                return self._move(repo, "/".join(ref), data)
            case _:
                return _error(404, "Not Found")

    def _tree(self, repo: Repo, data: dict[str, object]) -> Reply:
        entries = data.get("tree")
        if not isinstance(entries, list):
            return _error(422, "Invalid request.")
        base = data.get("base_tree")
        if base is not None and (not isinstance(base, str) or base not in repo.trees):
            return _error(422, "GitRPC::BadObjectState")
        tree = dict(repo.trees[base]) if isinstance(base, str) else {}
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("sha") not in repo.blobs:
                return _error(422, "GitRPC::BadObjectState")
            tree[str(entry["path"])] = str(entry["sha"])
        sha = _sha("tree", *[f"{path}={blob}" for path, blob in sorted(tree.items())])
        repo.trees[sha] = tree
        return 201, {"sha": sha}

    def _commit(self, repo: Repo, data: dict[str, object]) -> Reply:
        tree, parents = data.get("tree"), data.get("parents", [])
        if not isinstance(tree, str) or tree not in repo.trees:
            return _error(422, "Tree SHA does not exist")
        if not isinstance(parents, list) or any(p not in repo.commits for p in parents):
            return _error(422, "Parent SHA does not exist")
        message = str(data.get("message", ""))
        sha = _sha("commit", tree, *map(str, parents), message)
        commit = Commit(sha, tree, list(parents), message)
        repo.commits[commit.sha] = commit
        return 201, {"sha": commit.sha, "tree": {"sha": tree}}

    def _move(self, repo: Repo, ref: str, data: dict[str, object]) -> Reply:
        tip = repo.refs.get(ref)
        if tip is None:
            return _error(422, "Reference does not exist")
        sha = data.get("sha")
        if not isinstance(sha, str) or sha not in repo.commits:
            return _error(422, "Object does not exist")
        if not self._descends(repo, sha, tip):
            return _error(422, "Update is not a fast forward")
        repo.refs[ref] = sha
        return 200, {"ref": f"refs/{ref}", "object": {"type": "commit", "sha": sha}}

    @staticmethod
    def _descends(repo: Repo, sha: str, ancestor: str) -> bool:
        pending, seen = [sha], set()
        while pending:
            current = pending.pop()
            if current == ancestor:
                return True
            if current not in seen:
                seen.add(current)
                pending.extend(repo.commits[current].parents)
        return False

    # ----------------------------------------------------------------- inspection

    def repo(self, full_name: str) -> Repo:
        found = self.repos.get(full_name.lower())
        assert found is not None, f"no repository {full_name!r}; there are {sorted(self.repos)}"
        return found

    def files(self, full_name: str, branch: str | None = None) -> dict[str, str]:
        """Path to text at the tip of ``branch`` (the default branch if not given)."""
        repo = self.repo(full_name)
        tip = repo.refs[f"heads/{branch or repo.default_branch}"]
        tree = repo.trees[repo.commits[tip].tree]
        return {path: repo.blobs[blob] for path, blob in tree.items()}

    def messages(self, full_name: str) -> list[str]:
        """The commit messages on the default branch, newest first."""
        repo = self.repo(full_name)
        out, current = [], repo.refs.get(f"heads/{repo.default_branch}")
        while current is not None:
            commit = repo.commits[current]
            out.append(commit.message)
            current = commit.parents[0] if commit.parents else None
        return out

    def bodies(self, method: str, path: str) -> list[object]:
        return [seen.body for seen in self.requests if (seen.method, seen.path) == (method, path)]

    # ------------------------------------------------------------------- wiring

    def transport(self) -> Callable[[httpx.Request], httpx.Response]:
        """The handler for ``httpx.MockTransport``."""

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content) if request.content else None
            status, payload = self.handle(
                request.method,
                request.url.path,
                body,
                request.headers.get("authorization"),
            )
            return httpx.Response(status, json=payload)

        return handler

    def raw_reply(self, request: bytes) -> bytes:
        """The reply function ``loopback.serving_raw`` takes: one raw request, one raw response."""
        head, _, raw_body = request.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        method, target, _ = lines[0].split(" ", 2)
        headers = {
            name.strip().lower(): value.strip()
            for name, _, value in (line.partition(":") for line in lines[1:])
        }
        body = json.loads(raw_body) if raw_body.strip() else None
        status, payload = self.handle(
            method, urlsplit(target).path, body, headers.get("authorization")
        )
        data = json.dumps(payload).encode()
        return (
            f"HTTP/1.1 {status} {_REASONS.get(status, 'Status')}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n"
            "Connection: close\r\n\r\n"
        ).encode() + data


def adapter_on(host: FakeGitHub) -> GitHubAdapter:
    """The real adapter, its HTTP client swapped (as ``test_github_adapter.py`` does) for one that
    talks to ``host`` in memory."""
    adapter = GitHubAdapter(host_url="https://api.github.com", private_token=host.token or TOKEN)
    adapter._client = httpx.Client(
        base_url=adapter._client.base_url,
        headers=adapter._client.headers,
        transport=httpx.MockTransport(host.transport()),
    )
    return adapter
