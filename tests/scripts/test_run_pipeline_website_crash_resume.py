"""A crash in the website stage does not let ``--resume`` create a second project.

Session 275, closing the ``BACKLOG.md`` item *"A website stage that raises something other than a
``RepoClientError`` saves no result"* (see ``CHANGELOG.md``), measured by Session 274's review and
reproduced here before the fix: the host answers ``POST /projects`` with a ``201`` and then
something the adapter cannot read, run 1 dies with a traceback and saves nothing, and ``--resume``
prints ``RESUMED from: website`` and creates the project again. Every test drives the real script
as a subprocess at a real socket and counts the ``POST /api/v4/projects`` the host received;
``tests/orchestrator/test_pipeline_website_failure.py`` holds the same behaviour for every
exception kind without the socket.

Session 285 made the adapters read every shape of reply cleanly, so a host can no longer make the
website stage raise something that is not a ``RepoClientError``, which is what the net is FOR (a
bug). The net is still held: ``BUGGY_BOOT`` runs the script with an adapter that raises a bare
``KeyError`` or ``TypeError`` where it reads the creation or the commit reply, which is the shape
the host used to produce. What a host's wrong-shaped reply does now is held beside it.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tests.agents.website.loopback import serving_raw

TOKEN = "glpat-CRASHRESUME0123456789"
REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "run_pipeline.py"
RUN_ID = "crashed"

#: ``python -c`` runs the script with ``SIGINT`` set to Python's own handler, whatever the test
#: runner's parent left it as: a job started in the background inherits ``SIG_IGN``, and then
#: Ctrl-C would never raise ``KeyboardInterrupt`` and the test would prove nothing.
BOOT = (
    "import runpy, signal, sys; "
    "signal.signal(signal.SIGINT, signal.default_int_handler); "
    "sys.argv = sys.argv[1:]; "
    "runpy.run_path(sys.argv[0], run_name='__main__')"
)

#: The script with a bug in the adapter: ``_parse_json`` raises a bare exception for the reply to
#: the request ``ADAPTER_BUG_FOR_TEST`` names (``project:KeyError``, ``commit:TypeError``), AFTER
#: the host answered it, so the project exists exactly as it did when a wrong-shaped reply caused
#: this.
BUGGY_BOOT = """
import os, runpy, sys

# The script puts its own tree first on the path (``scripts/run_pipeline.py``); so does this, BEFORE
# the adapter is imported, or a copy of the repository sharing an environment with another
# checkout would run the other checkout's adapter and pipeline.
root = os.path.dirname(os.path.dirname(os.path.abspath(sys.argv[1])))
sys.path.insert(0, os.path.join(root, "src"))
sys.path.insert(0, os.path.join(root, "packages", "data-agent", "src"))
import model_project_constructor.agents.website.gitlab_adapter as gitlab

where, _, kind = os.environ["ADAPTER_BUG_FOR_TEST"].partition(":")
prefix = {"project": "create_project failed", "commit": "commit_files failed"}[where]
raises = {"KeyError": KeyError, "TypeError": TypeError}[kind]
real = gitlab._parse_json

def parse(response, context):
    if context.startswith(prefix):
        raise raises("id")
    return real(response, context)

gitlab._parse_json = parse
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def _http(status: int, reason: str, body: bytes, content_type: str = "application/json") -> bytes:
    head = (
        f"HTTP/1.1 {status} {reason}\r\nContent-Type: {content_type}\r\n"
        f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    )
    return head.encode() + body


@dataclass
class Host:
    """A GitLab-shaped host: every call is honest except the one named by ``fails_at``.

    ``fails_at`` is ``"project"`` (the reply to ``POST /projects``), ``"commit"`` (the reply to the
    commit) or ``""`` (all honest). ``how`` says what the failing reply is.
    """

    fails_at: str
    how: str
    base: str = ""
    requests: list[tuple[str, str]] = field(default_factory=list)
    commit_seen: threading.Event = field(default_factory=threading.Event)
    release: threading.Event = field(default_factory=threading.Event)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _next_id: int = 1001

    def posts_to_projects(self) -> int:
        return sum(1 for m, p in self.requests if (m, p) == ("POST", "/api/v4/projects"))

    def posts_to_commits(self) -> int:
        return sum(1 for m, p in self.requests if m == "POST" and p.endswith("/repository/commits"))

    def _failing(self) -> bytes:
        if self.how == "no-id":
            return _http(201, "Created", b"{}")
        if self.how == "deep-json":
            # Valid JSON, 100,000 levels deep: ``json`` raises ``RecursionError`` for it on CPython
            # 3.11 to 3.13 and parses it on 3.14, and the adapter refuses it either way.
            return _http(400, "Bad Request", b"[" * 100_000 + b"]" * 100_000)
        if self.how == "deep-json-created":
            # The same body as a ``201``: the host made the project and the reply cannot be used.
            return _http(201, "Created", b"[" * 100_000 + b"]" * 100_000)
        if self.how == "not-an-object":
            # A ``201`` whose body is valid JSON but not an object: the adapter refuses it as a
            # ``RepoClientError`` ("the reply is not a JSON object"); until Session 285 it
            # subscripted it and got a ``TypeError``. (This stood in, before that, for a project id
            # with a control code, whose ``InvalidURL`` was the crash here until BACKLOG route 8
            # scrubbed the id; ``test_host_success_end_to_end.py`` holds what that id does now.)
            return _http(201, "Created", b"[]")
        # ``hold``: the commit never gets an answer until the test lets go of it.
        self.commit_seen.set()
        self.release.wait(60)
        return _http(500, "Internal Server Error", b"released", "text/plain")

    def reply(self, request: bytes) -> bytes:
        method, path, _ = request.split(b"\r\n", 1)[0].decode().split(" ", 2)
        with self._lock:
            self.requests.append((method, path))
        if method == "GET" and path.startswith("/api/v4/groups/"):
            return _http(200, "OK", b'{"id": 7}')
        if (method, path) == ("POST", "/api/v4/projects"):
            if self.fails_at == "project":
                return self._failing()
            with self._lock:
                project_id = self._next_id
                self._next_id += 1
            created = {
                "id": project_id,
                "web_url": f"{self.base}/p/{project_id}",
                "default_branch": "main",
            }
            return _http(201, "Created", json.dumps(created).encode())
        if method == "GET" and path.startswith("/api/v4/projects/"):
            return _http(200, "OK", b'{"id": 1}')
        if method == "POST" and path.endswith("/repository/commits"):
            if self.fails_at == "commit":
                return self._failing()
            return _http(201, "Created", b'{"id": "0123456789abcdef0123456789abcdef01234567"}')
        return _http(404, "Not Found", b"{}")


@pytest.fixture
def serve() -> Iterator[Callable[[Host], Host]]:
    """Start the socket for the ``Host`` a test builds; stop it, and release a held reply, after."""
    hosts: list[Host] = []
    with ExitStack() as stack:

        def start(host: Host) -> Host:
            host.base = stack.enter_context(serving_raw(host.reply)).url
            hosts.append(host)
            return host

        try:
            yield start
        finally:
            for host in hosts:
                host.release.set()


def _env(host: Host) -> dict[str, str]:
    # ``serving_raw`` has already set the proxy variables aside in this process's environment.
    env = {k: v for k, v in os.environ.items() if not k.startswith("MPC_")}
    env.update(MPC_HOST="gitlab", MPC_HOST_URL=host.base, GITLAB_TOKEN=TOKEN, GITHUB_TOKEN=TOKEN)
    return env


def _argv(checkpoints: Path, *extra: str) -> list[str]:
    return ["--demo", "--live", "--host", "gitlab", "--checkpoint-dir", str(checkpoints), *extra]


def _run(host: Host, args: list[str], bug: str = "") -> subprocess.CompletedProcess[str]:
    command = (
        [sys.executable, "-c", BUGGY_BOOT, str(SCRIPT), *args]
        if bug
        else [sys.executable, str(SCRIPT), *args]
    )
    return subprocess.run(
        command,
        cwd=REPO_ROOT,
        env={**_env(host), **({"ADAPTER_BUG_FOR_TEST": bug} if bug else {})},
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        stdin=subprocess.DEVNULL,
        timeout=180,
    )


def _saved(checkpoints: Path) -> dict[str, object]:
    return json.loads((checkpoints / RUN_ID / "RepoProjectResult.result.json").read_text())


def _everything(directory: Path) -> str:
    return "".join(
        path.read_text(errors="replace") for path in sorted(directory.rglob("*")) if path.is_file()
    )


def _assert_resume_refuses(host: Host, checkpoints: Path, *, posts_before: int) -> None:
    resumed = _run(host, _argv(checkpoints, "--resume", RUN_ID))
    shown = resumed.stdout + resumed.stderr
    assert resumed.returncode == 2, shown
    assert "RESUMED from" not in shown
    assert "to retry the website stage" in resumed.stderr
    assert str(checkpoints / RUN_ID / "RepoProjectResult.result.json") in resumed.stderr
    assert host.posts_to_projects() == posts_before, host.requests


@pytest.mark.parametrize(
    ("bug", "error_class"),
    [
        pytest.param("commit:KeyError", "KeyError", id="commit-reply-read-with-a-bug"),
        pytest.param("project:KeyError", "KeyError", id="project-created-reply-read-with-a-bug"),
        pytest.param("project:TypeError", "TypeError", id="project-created-reply-type-bug"),
    ],
)
def test_a_crash_is_saved_and_resume_makes_no_second_project(
    serve: Callable[[Host], Host], tmp_path: Path, bug: str, error_class: str
) -> None:
    """Session 275's net, held with a bug and not a host: the host is honest and makes the project
    (or takes the commit), and the adapter then raises something that is not a repository error.
    Until Session 285 a host's reply with no ``id`` or that was an array made it; the adapters read
    those as repository errors now (the tests below)."""
    host = serve(Host("", ""))
    checkpoints = tmp_path / "checkpoints"

    crashed = _run(host, _argv(checkpoints, "--run-id", RUN_ID), bug=bug)

    shown = crashed.stdout + crashed.stderr
    assert crashed.returncode == 1, shown
    assert "Traceback" not in shown
    assert "Status:  FAILED_AT_WEBSITE" in crashed.stdout
    saved = _saved(checkpoints)
    assert saved["status"] == "FAILED"
    reason = saved["failure_reason"]
    assert isinstance(reason, str)
    assert reason.startswith(f"unexpected_error: {error_class} (")
    assert "may already have created a project" in reason
    printed = [line for line in crashed.stdout.splitlines() if line.strip().startswith("Failure:")]
    assert [line.split("Failure:", 1)[1].strip() for line in printed] == [reason]
    assert TOKEN not in shown + _everything(checkpoints)
    assert host.posts_to_projects() == 1

    _assert_resume_refuses(host, checkpoints, posts_before=1)


@pytest.mark.parametrize(
    ("how", "names"),
    [
        pytest.param("no-id", 'has no usable "id"', id="reply-without-an-id"),
        pytest.param("not-an-object", "is not a JSON object", id="reply-not-an-object"),
    ],
)
def test_a_created_project_whose_reply_has_the_wrong_shape_is_a_repository_error_that_says_so(
    serve: Callable[[Host], Host], tmp_path: Path, how: str, names: str
) -> None:
    """The two replies that used to be ``unexpected_error: KeyError`` and ``: TypeError``. The host
    made the project (``201``) and the reply cannot be used, so the failure is an ordinary
    ``repo_error`` that names the field and says a project may exist, and ``--resume`` refuses to
    make a second."""
    host = serve(Host("project", how))
    checkpoints = tmp_path / "checkpoints"

    failed = _run(host, _argv(checkpoints, "--run-id", RUN_ID))

    shown = failed.stdout + failed.stderr
    assert failed.returncode == 1, shown
    assert "Traceback" not in shown
    assert "Status:  FAILED_AT_WEBSITE" in failed.stdout
    saved = _saved(checkpoints)
    reason = saved["failure_reason"]
    assert saved["status"] == "FAILED"
    assert isinstance(reason, str)
    assert reason.startswith("repo_error: create_project failed"), reason
    assert names in reason and "a project may already exist" in reason, reason
    assert "unexpected_error" not in reason and "KeyError" not in shown and "TypeError" not in shown
    assert TOKEN not in shown + _everything(checkpoints)
    assert host.posts_to_projects() == 1

    _assert_resume_refuses(host, checkpoints, posts_before=1)


def test_a_commit_reply_of_the_wrong_shape_is_retried_and_then_a_repository_error(
    serve: Callable[[Host], Host], tmp_path: Path
) -> None:
    """The commit path, where the project is already known: the reply with no ``id`` takes the
    ordinary retry (three attempts, with the real waits of 1 s and 2 s), as a reply that is not
    JSON does, and ends as ``repo_error_retry_exhausted`` naming the field. The project is made
    once."""
    host = serve(Host("commit", "no-id"))
    checkpoints = tmp_path / "checkpoints"

    failed = _run(host, _argv(checkpoints, "--run-id", RUN_ID))

    shown = failed.stdout + failed.stderr
    assert failed.returncode == 1, shown
    assert "Traceback" not in shown
    saved = _saved(checkpoints)
    reason = saved["failure_reason"]
    assert saved["status"] == "FAILED"
    assert isinstance(reason, str)
    assert reason.startswith("repo_error_retry_exhausted: commit_files failed"), reason
    assert 'has no usable "id"' in reason and "(after 3 attempts)" in reason, reason
    assert "may already exist" not in reason
    assert TOKEN not in shown + _everything(checkpoints)
    assert host.posts_to_projects() == 1
    assert host.posts_to_commits() == 3

    _assert_resume_refuses(host, checkpoints, posts_before=1)


def test_a_reply_nested_100000_deep_is_a_repository_error_and_not_a_crash(
    serve: Callable[[Host], Host], tmp_path: Path
) -> None:
    """This was a ``RecursionError`` out of the adapter (``unexpected_error: RecursionError``, a
    case of ``test_a_crash_is_saved_and_resume_makes_no_second_project``,
    ``error-body-100000-deep``) until Session 283: the adapters' ``except ValueError`` did not
    catch it. It is an ordinary failed call now, ``repo_error``, so that net is not what holds it.
    The body is a ``400``, where no project exists; the next test is the ``201``.
    ``test_host_reply_nesting.py`` holds every place an adapter reads a reply."""
    host = serve(Host("project", "deep-json"))
    checkpoints = tmp_path / "checkpoints"

    failed = _run(host, _argv(checkpoints, "--run-id", RUN_ID))

    shown = failed.stdout + failed.stderr
    assert failed.returncode == 1, shown
    assert "Traceback" not in shown
    assert "Status:  FAILED_AT_WEBSITE" in failed.stdout
    reason = _saved(checkpoints)["failure_reason"]
    assert isinstance(reason, str)
    assert reason.startswith("repo_error: create_project failed"), reason
    assert "unexpected_error" not in reason and "RecursionError" not in shown
    assert len(reason) < 2_000
    assert TOKEN not in shown + _everything(checkpoints)
    assert host.posts_to_projects() == 1


def test_a_created_project_whose_reply_nests_too_deeply_is_a_repository_error_and_resume_refuses(
    serve: Callable[[Host], Host], tmp_path: Path
) -> None:
    """The variant where the host DID make the project (``201``) and the reply cannot be used. It
    used to be ``unexpected_error: RecursionError (the website stage may already have created a
    project ...)``; it is ``repo_error: ... invalid JSON body: the reply nests more than 64 levels
    deep``, the same class of failure a ``201`` with malformed JSON always was, and since Session
    285 it says that a project may exist, as the net did. One project was made, nothing was printed
    that the host wrote, and ``--resume`` refuses to make a second."""
    host = serve(Host("project", "deep-json-created"))
    checkpoints = tmp_path / "checkpoints"

    failed = _run(host, _argv(checkpoints, "--run-id", RUN_ID))

    shown = failed.stdout + failed.stderr
    assert failed.returncode == 1, shown
    assert "Traceback" not in shown
    assert "Status:  FAILED_AT_WEBSITE" in failed.stdout
    saved = _saved(checkpoints)
    reason = saved["failure_reason"]
    assert saved["status"] == "FAILED"
    assert isinstance(reason, str)
    assert reason.startswith("repo_error: create_project failed"), reason
    assert "invalid JSON body: the reply nests more than 64 levels deep" in reason, reason
    assert reason.endswith("so a project may already exist on it)"), reason
    assert TOKEN not in shown + _everything(checkpoints)
    assert host.posts_to_projects() == 1

    _assert_resume_refuses(host, checkpoints, posts_before=1)


def test_an_interrupt_during_the_commit_is_saved_and_resume_makes_no_second_project(
    serve: Callable[[Host], Host], tmp_path: Path
) -> None:
    """Ctrl-C while the host is holding the commit reply open: the run still stops, and the
    project the host already made is not made again by ``--resume`` against an honest host."""
    host = serve(Host("commit", "hold"))
    checkpoints = tmp_path / "checkpoints"
    process = subprocess.Popen(
        [sys.executable, "-c", BOOT, str(SCRIPT), *_argv(checkpoints, "--run-id", RUN_ID)],
        cwd=REPO_ROOT,
        env=_env(host),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        for _ in range(600):  # 120 s
            if host.commit_seen.wait(0.2):
                break
            if process.poll() is not None:
                out, err = process.communicate()
                pytest.fail(f"the script exited ({process.returncode}) first:\n{out}\n{err}")
        else:
            pytest.fail("the script never reached the commit")
        process.send_signal(signal.SIGINT)
        out, err = process.communicate(timeout=120)
    finally:
        host.release.set()
        if process.poll() is None:
            process.kill()
            process.communicate()

    assert process.returncode != 0, out + err
    assert "KeyboardInterrupt" in err
    saved = _saved(checkpoints)
    assert saved["status"] == "FAILED"
    assert str(saved["failure_reason"]).startswith("interrupted: KeyboardInterrupt (")
    assert TOKEN not in out + err + _everything(checkpoints)
    assert host.posts_to_projects() == 1

    host.fails_at = ""  # the host recovered: an honest resume would have built a second project
    _assert_resume_refuses(host, checkpoints, posts_before=1)


def _github_host(creation: bytes) -> Callable[[bytes], bytes]:
    """A GitHub-shaped host: an organisation owner, and the creation answered with ``creation``;
    nothing else it is asked for exists (this is about the creation only)."""

    def reply(request: bytes) -> bytes:
        method, path, _ = request.split(b"\r\n", 1)[0].decode().split(" ", 2)
        if method == "GET" and path.startswith("/orgs/") and path.count("/") == 2:
            return _http(200, "OK", b"{}")
        if method == "POST" and path.startswith("/orgs/") and path.endswith("/repos"):
            return _http(201, "Created", creation)
        return _http(404, "Not Found", b"{}")

    return reply


@pytest.mark.parametrize(
    ("creation", "names"),
    [
        pytest.param(b"{}", 'has no usable "full_name"', id="reply-without-a-full-name"),
        pytest.param(b"[]", "is not a JSON object", id="reply-not-an-object"),
        pytest.param(b"not json", "invalid JSON body", id="reply-not-json"),
    ],
)
def test_a_github_creation_reply_of_the_wrong_shape_is_a_repository_error_and_resume_refuses(
    tmp_path: Path, creation: bytes, names: str
) -> None:
    """Every other test here drives a GitLab-shaped host. This is the same property at a GitHub
    one, through the real script's ``--host github`` path: one project ``POST``, an ordinary
    ``repo_error`` that names the field and says a project may exist, and a ``--resume`` that
    refuses (and so makes no second)."""
    posts: list[tuple[str, str]] = []
    handler = _github_host(creation)

    def reply(request: bytes) -> bytes:
        method, path, _ = request.split(b"\r\n", 1)[0].decode().split(" ", 2)
        posts.append((method, path))
        return handler(request)

    checkpoints = tmp_path / "checkpoints"
    with serving_raw(reply) as server:
        env = {k: v for k, v in os.environ.items() if not k.startswith("MPC_")}
        # A live GitHub run names its owner (it has no default); this host answers any organisation.
        env.update(
            MPC_HOST="github", MPC_HOST_URL=server.url, GITHUB_TOKEN=TOKEN, MPC_NAMESPACE="acme"
        )
        base = [sys.executable, str(SCRIPT), "--demo", "--live", "--host", "github"]
        base += ["--checkpoint-dir", str(checkpoints)]
        failed = subprocess.run(
            [*base, "--run-id", RUN_ID], cwd=REPO_ROOT, env=env, capture_output=True,
            encoding="utf-8", errors="replace", check=False, stdin=subprocess.DEVNULL, timeout=180,
        )
        shown = failed.stdout + failed.stderr
        assert failed.returncode == 1, shown
        assert "Traceback" not in shown
        saved = _saved(checkpoints)
        reason = saved["failure_reason"]
        assert saved["status"] == "FAILED" and isinstance(reason, str)
        assert reason.startswith("repo_error: create_project failed"), reason
        assert names in reason and "a project may already exist" in reason, reason
        assert "unexpected_error" not in reason and TOKEN not in shown + _everything(checkpoints)
        creations = [1 for m, p in posts if m == "POST" and p.endswith("/repos")]
        assert len(creations) == 1

        resumed = subprocess.run(
            [*base, "--resume", RUN_ID], cwd=REPO_ROOT, env=env, capture_output=True,
            encoding="utf-8", errors="replace", check=False, stdin=subprocess.DEVNULL, timeout=180,
        )
        assert resumed.returncode == 2, resumed.stdout + resumed.stderr
        assert "RESUMED from" not in resumed.stdout + resumed.stderr
        # Refused for the saved FAILED result, not for any other reason a resume can be refused.
        assert "to retry the website stage" in resumed.stderr
        assert len([1 for m, p in posts if m == "POST" and p.endswith("/repos")]) == 1
