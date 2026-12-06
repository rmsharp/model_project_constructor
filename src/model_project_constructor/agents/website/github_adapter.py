"""Thin direct-``httpx`` adapter for :class:`RepoClient` (GitHub).

This is the production adapter for the Website Agent's GitHub path. It is
intentionally thin:

- The constructor builds an ``httpx.Client`` scoped to ``host_url``
  (default ``https://api.github.com``; pass a GitHub Enterprise API URL,
  e.g. ``https://github.example.com/api/v3``, for GHE) with a bearer-token
  ``Authorization`` header, after refusing a token that is not printable
  ASCII (:func:`validate_repo_token`). No network call happens at
  construction time.
- ``create_project`` resolves the target owner (organization first, then
  the authenticated user — GitHub's API only allows creating a repo under
  an organization or the token's own account, never an arbitrary
  third-party user) and creates a repo under it with ``auto_init`` so that
  it is not empty, translating name collisions to
  :class:`RepoNameConflictError` and every other error to
  :class:`RepoClientError`.
- ``commit_files`` issues a single atomic multi-file commit by walking the
  git data API: ref -> parent commit -> blobs -> tree -> commit -> ref
  update. This mirrors ``gitlab_adapter.commit_files``'s "one commit per
  call" contract so the RETRY_BACKOFF loop in the LangGraph sees identical
  semantics on both platforms. The walk starts from the default branch's
  tip, which only exists once the repository has a commit: GitHub refuses
  these calls on an empty one (409), which is why ``create_project`` asks
  for the first commit. That first commit is a one-line README, and the
  commit built here lays its files over its tree, so a file named
  ``README.md`` replaces it.

Per the Phase 4B handoff (architecture-plan §14): this module is **not**
unit-tested against a live GitHub. The test suite drives it against
``httpx.MockTransport`` and confirms it implements the protocol and maps
representative wire-level responses; anything stronger requires a test
GitHub account and is a Phase 5 concern.

Nested namespaces are **not** supported. GitLab allows arbitrary group
nesting ("org/sub/sub"); GitHub has a single owner level. If callers pass a
namespace containing ``"/"`` we fail loudly with :class:`RepoClientError`
rather than silently flattening.

Migrated off ``PyGithub`` (LGPL-3.0-only) to direct ``httpx`` calls per
``docs/planning/httpx-adapter-migration.md`` Phase 2 — the needed surface
is the standard git-database commit dance, so a full SDK adds licensing
weight without functional benefit.
"""

from __future__ import annotations

from typing import Any

import httpx

from model_project_constructor.agents.website._host_text import (
    reading_a_creation_reply,
    reply_json,
    reply_object,
    reply_string,
    response_text,
    scrubbed_errors,
    scrubbed_values,
)
from model_project_constructor.agents.website._http import RepoHttpClient
from model_project_constructor.agents.website.protocol import (
    CommitInfo,
    ProjectInfo,
    RepoClient,
    RepoClientError,
    RepoNameConflictError,
    validate_repo_token,
)


class GitHubAdapter(RepoClient):
    """``RepoClient`` implementation backed by direct calls to the GitHub
    REST API.

    Usage::

        from model_project_constructor.agents.website import (
            GitHubAdapter, WebsiteAgent,
        )
        client = GitHubAdapter(
            host_url="https://api.github.com",
            private_token=os.environ["GITHUB_TOKEN"],
        )
        agent = WebsiteAgent(client, ci_platform="github")

    For GitHub Enterprise, pass the enterprise API URL as ``host_url``
    (e.g. ``"https://github.example.com/api/v3"``).
    """

    def __init__(
        self,
        *,
        private_token: str,
        host_url: str = "https://api.github.com",
    ) -> None:
        validate_repo_token(private_token)
        # Kept so that an error leaving this adapter can have the token removed from its message
        # (``scrubbed_errors``): the host's own words reach that message, and a host that echoes
        # the request headers has put the token in them.
        self._secret = private_token
        self._client = RepoHttpClient(
            base_url=host_url.rstrip("/"),
            headers={
                "Authorization": f"Bearer {private_token}",
                "Accept": "application/vnd.github+json",
            },
        )

    # ------------------------------------------------------------------
    # RepoClient protocol
    # ------------------------------------------------------------------

    @scrubbed_errors
    @scrubbed_values
    def create_project(
        self,
        *,
        namespace: str,
        name: str,
        visibility: str,
    ) -> ProjectInfo:
        if "/" in namespace:
            raise RepoClientError(
                f"nested namespace {namespace!r} not supported by GitHub adapter "
                "— flatten before passing"
            )

        create_path = self._resolve_owner_create_path(namespace)

        private = visibility != "public"
        try:
            # ``auto_init`` makes GitHub create the first commit (a README) on the default branch.
            # Without it the repository is EMPTY, and the git database calls ``commit_files`` makes
            # are refused on an empty repository (409), so no real run could have worked.
            response = self._client.post(
                create_path, json={"name": name, "private": private, "auto_init": True}
            )
        except httpx.HTTPError as exc:
            raise RepoClientError(f"create_project failed for {name!r}: {exc}") from exc
        if not _is_2xx(response):
            if _is_name_conflict(response):
                raise RepoNameConflictError(name)
            raise RepoClientError(
                f"create_project failed for {name!r}: "
                f"{response.status_code} {response_text(response)}"
            )
        # The host answered 2xx: a project may exist, so a failure to read the reply says so.
        created = f"create_project failed for {name!r}"
        with reading_a_creation_reply():
            repo = reply_object(_parse_json(response, created), context=created)
            info = ProjectInfo(
                id=reply_string(repo, "full_name", context=created),
                url=reply_string(repo, "html_url", context=created),
                default_branch=str(repo.get("default_branch") or "main"),
            )
        return info

    def _resolve_owner_create_path(self, namespace: str) -> str:
        """Return the repo-creation path for ``namespace``.

        Tries organization first (``GET /orgs/{namespace}``); a 404 means
        ``namespace`` is not an organization, and the only other place GitHub
        creates a repository is the *authenticated* user's own account
        (``POST /user/repos``): there is no endpoint for anyone else's. So
        the personal route is used only when ``namespace`` IS that account,
        which ``GET /user`` says (logins are not case sensitive).

        This used to look the name up as ``/users/{namespace}`` and, finding
        any account, create via ``POST /user/repos``: a name that belonged to
        someone else created the project in the token owner's account, and
        the run reported success (readiness audit, finding R2). Now it is a
        :class:`RepoClientError` before anything is created. ``GET /user``
        needs no permission from a personal access token, but an installation
        token (and a workflow's ``GITHUB_TOKEN``) is refused it; that is the
        same ``owner lookup failed`` error, with the host's words.
        """

        try:
            response = self._client.get(f"/orgs/{namespace}")
        except httpx.HTTPError as exc:
            raise RepoClientError(
                f"owner lookup failed for {namespace!r}: {exc}"
            ) from exc
        if response.status_code == 200:
            return f"/orgs/{namespace}/repos"
        if response.status_code != 404:
            raise RepoClientError(
                f"owner lookup failed for {namespace!r}: "
                f"{response.status_code} {response_text(response)}"
            )

        context = f"owner lookup failed for {namespace!r}"
        try:
            response = self._client.get("/user")
        except httpx.HTTPError as exc:
            raise RepoClientError(f"{context}: {exc}") from exc
        _ok_or_raise(response, context)
        login = reply_string(_parse_json(response, context), "login", context=context)
        if login.casefold() != namespace.casefold():
            raise RepoClientError(
                f"{namespace!r} is not an organization this token can see, and it is not the "
                f"account the token belongs to ({login!r}). GitHub creates a repository only in "
                f"an organization or in the token owner's own account: name the organization, "
                f"or {login!r} to create the project in your personal account."
            )
        return "/user/repos"

    @scrubbed_errors
    @scrubbed_values
    def commit_files(
        self,
        *,
        project_id: str,
        branch: str,
        files: dict[str, str],
        message: str,
    ) -> CommitInfo:
        try:
            response = self._client.get(f"/repos/{project_id}")
        except httpx.HTTPError as exc:
            raise RepoClientError(
                f"project lookup failed for id={project_id!r}: {exc}"
            ) from exc
        _ok_or_raise(response, f"project lookup failed for id={project_id!r}")

        context = f"commit_files failed (project={project_id!r}, branch={branch!r})"

        try:
            response = self._client.get(f"/repos/{project_id}/git/ref/heads/{branch}")
        except httpx.HTTPError as exc:
            raise RepoClientError(f"{context}: {exc}") from exc
        _ok_or_raise(response, context)
        parent_sha = reply_string(_parse_json(response, context), "object", "sha", context=context)

        try:
            response = self._client.get(
                f"/repos/{project_id}/git/commits/{parent_sha}"
            )
        except httpx.HTTPError as exc:
            raise RepoClientError(f"{context}: {exc}") from exc
        _ok_or_raise(response, context)
        base_tree_sha = reply_string(_parse_json(response, context), "tree", "sha", context=context)

        sorted_items = sorted(files.items())
        tree_elements: list[dict[str, str]] = []
        for path, content in sorted_items:
            try:
                response = self._client.post(
                    f"/repos/{project_id}/git/blobs",
                    json={"content": content, "encoding": "utf-8"},
                )
            except httpx.HTTPError as exc:
                raise RepoClientError(f"{context}: {exc}") from exc
            _ok_or_raise(response, context)
            blob_sha = reply_string(_parse_json(response, context), "sha", context=context)
            tree_elements.append(
                {"path": path, "mode": "100644", "type": "blob", "sha": blob_sha}
            )

        try:
            response = self._client.post(
                f"/repos/{project_id}/git/trees",
                json={"base_tree": base_tree_sha, "tree": tree_elements},
            )
        except httpx.HTTPError as exc:
            raise RepoClientError(f"{context}: {exc}") from exc
        _ok_or_raise(response, context)
        new_tree_sha = reply_string(_parse_json(response, context), "sha", context=context)

        try:
            response = self._client.post(
                f"/repos/{project_id}/git/commits",
                json={
                    "message": message,
                    "tree": new_tree_sha,
                    "parents": [parent_sha],
                },
            )
        except httpx.HTTPError as exc:
            raise RepoClientError(f"{context}: {exc}") from exc
        _ok_or_raise(response, context)
        commit_sha = reply_string(_parse_json(response, context), "sha", context=context)

        try:
            response = self._client.patch(
                f"/repos/{project_id}/git/refs/heads/{branch}",
                json={"sha": commit_sha},
            )
        except httpx.HTTPError as exc:
            raise RepoClientError(f"{context}: {exc}") from exc
        _ok_or_raise(response, context)

        return CommitInfo(
            sha=commit_sha,
            files_committed=sorted(files),
        )


def _is_2xx(response: httpx.Response) -> bool:
    return 200 <= response.status_code < 300


def _ok_or_raise(response: httpx.Response, context: str) -> None:
    """Raise :class:`RepoClientError` if ``response`` is not a 2xx.

    Deliberately stricter than "not >= 400": ``httpx.Client`` does not
    follow redirects by default (unlike the ``requests``-based transport
    the old ``PyGithub`` adapter used), so a 3xx must also be treated as a
    failure rather than silently falling through to a body parse.
    """

    if not _is_2xx(response):
        raise RepoClientError(f"{context}: {response.status_code} {response_text(response)}")


def _parse_json(response: httpx.Response, context: str) -> object:
    """Parse a 2xx response body, raising :class:`RepoClientError` on
    malformed JSON, or JSON nested too deeply to use (:func:`reply_json`), instead of letting a
    raw ``ValueError`` or ``RecursionError`` escape.

    Returns whatever JSON the host sent, which is not necessarily an object, so it is typed
    ``object``: what is read from it goes through :func:`reply_object`, :func:`reply_string` or
    :func:`reply_id`, and a subscript is a type error (``test_host_reply_shape.py`` also holds it).
    """

    try:
        return reply_json(response)
    except ValueError as exc:
        raise RepoClientError(f"{context}: invalid JSON body: {exc}") from exc


def _is_name_conflict(response: httpx.Response) -> bool:
    """Detect a GitHub "name already exists" error from a create-repo response.

    GitHub returns a 422 Unprocessable Entity with a body of the form
    ``{"errors": [{"message": "name already exists on this account"}]}``.
    We match loosely (any 422 whose body mentions "already exists"
    anywhere, not just in the ``errors`` list) so minor wording changes
    don't break the adapter. The reply is the host's, so ``errors`` may
    hold anything: only a list is searched entry by entry (a number or
    ``true`` cannot be iterated), and the whole-body match below still
    sees every other shape.
    """

    if response.status_code != 422:
        return False
    try:
        body: Any = reply_json(response)
    except ValueError:
        body = None
    if isinstance(body, dict):
        errors = body.get("errors")
        if isinstance(errors, list):
            for err in errors:
                if isinstance(err, dict):
                    message = str(err.get("message", "")).lower()
                    if "already exists" in message:
                        return True
    text = str(body) if body is not None else response_text(response)
    return "already exists" in text.lower()


__all__ = ["GitHubAdapter"]
