"""What a run of ``scripts/run_pipeline.py`` was told to do, saved beside its steps.

Until Session 330 nothing recorded a run's options, so ``--resume`` rebuilt every stage from
whatever was typed the second time. A restart without ``--llm`` filled the data stage with the
built-in example and reported success; a Bedrock run restarted without ``--provider`` sent the
interview to Anthropic's own service; the database address was lost; and an incomplete saved
interview was overwritten with the example one (readiness audit of 2026-12-04, finding B2). The
operator's ruling on that audit's question Q4: on restart, reuse the saved choices and refuse any
difference; and use the example only when a demonstration is asked for by name.

This module is the record and the pieces that need care; the script does the merging. Three
rules hold throughout:

- **No secret is ever saved.** A database address is kept as its parts: driver, user name, host,
  port and database, and its query string only as a salted scrypt digest. Rendering it with the
  password masked is not enough, because SQLAlchemy masks only the password between ``:`` and
  ``@``. A password written in the query string (``?password=``, ``?token=``, an ``odbc_connect``
  payload) would be saved as typed, and a password holding an unencoded ``@`` leaves its tail in
  the host. Both were measured. The query cannot be kept even as parameter names: an unencoded
  ``&`` in a value turns the rest of the value into a name. The digest is still compared, because
  the query can name the server (``?host=``, an ``odbc_connect`` payload). When anything was left
  out, a restart that needs the database must be given the address again, and it is compared
  part by part.
- **A file is its absolute path and its content.** A relative path names another file from another
  folder, and an edited file is a different choice under the same name.
- **What the model library reads by itself is compared, never reused.** The Anthropic client takes
  its address from ``ANTHROPIC_BASE_URL``; the Bedrock client its region from ``AWS_REGION`` or
  ``AWS_DEFAULT_REGION``, its address from ``ANTHROPIC_BEDROCK_MANTLE_BASE_URL`` and its account
  from ``AWS_PROFILE``. The script cannot hand a saved value to them, so a restart in a shell where
  any of these differs is refused. OpenCode keeps its routing in its own configuration, which this
  program cannot see; that gap is documented, not closed.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, ValidationError

from model_project_constructor.orchestrator.config import ConfigError

#: The format this program writes and reads. A file of another format is refused, not guessed at.
FORMAT_VERSION = 1

LlmMode = Literal["none", "data", "both"]


class ChoiceError(ConfigError):
    """A choice the script must refuse before anything runs. Its message is safe to print."""


def conflict(name: str, *, saved: object, given: object) -> ChoiceError:
    """The refusal for a resumed run told something other than what it was made with."""

    if saved is None:
        was = "was not given when the run was made"
    else:
        was = f"was {saved!r} when the run was made"
    return ChoiceError(
        f"{name} is {given!r} now but {was}. A resumed run keeps the choices it was made with: "
        f"leave {name} out to use the saved one, or start a new run (a new --run-id) to choose "
        f"again."
    )


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


# --------------------------------------------------------------------------- files -------------


class FileChoice(_Record):
    """A file the run reads: where it is, and what it held when the run was made."""

    path: str
    sha256: str

    def changed(self) -> str | None:
        """Why the file can no longer stand for this choice, or ``None`` when it still can."""

        try:
            digest = hashlib.sha256(Path(self.path).read_bytes()).hexdigest()
        except OSError:
            return f"{self.path} is no longer there"
        if digest != self.sha256:
            return f"{self.path} has changed since the run was made"
        return None


def file_choice(raw: str | os.PathLike[str], *, cwd: Path | None = None) -> FileChoice:
    """Record the file ``raw`` names, read from ``cwd`` (the current folder) when relative."""

    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = (cwd if cwd is not None else Path.cwd()) / path
    try:
        resolved = path.resolve(strict=True)
        content = resolved.read_bytes()
    except OSError as exc:
        reason = exc.strerror or type(exc).__name__
        raise ChoiceError(f"cannot read {os.fspath(raw)!r} ({reason})") from None
    return FileChoice(path=str(resolved), sha256=hashlib.sha256(content).hexdigest())


# --------------------------------------------------------------------------- databases ---------


#: The cost of the query digest (scrypt's ``n``): about 40 ms and 16 MiB a call, so a guess at a
#: password written in the query string costs the same.
_SCRYPT_N = 2**14


def _query_check(query: Mapping[str, str | tuple[str, ...]], salt: bytes) -> str:
    """``scrypt$<salt>$<digest>`` over the query's names and values, in a fixed order."""

    pairs = [
        [key, query[key] if isinstance(query[key], str) else list(query[key])]
        for key in sorted(query)
    ]
    text = json.dumps(pairs).encode("utf-8")
    digest = hashlib.scrypt(text, salt=salt, n=_SCRYPT_N, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


class DatabaseChoice(_Record):
    """Where the data agent's database is, without anything that would let someone else in.

    ``withheld`` is true when a password or a query string was left out: a restart that runs the
    data stage must then be given ``--db-url`` again. Otherwise ``url`` holds the whole address
    (a SQLite file made absolute), and a restart may reuse it. ``query_check`` stands for the
    query string (names and values) without holding it; ``None`` when there is none.
    """

    drivername: str
    username: str | None
    host: str | None
    port: int | None
    database: str | None
    query_check: str | None
    withheld: bool
    url: str | None

    @property
    def salt(self) -> bytes | None:
        """The salt of ``query_check``: an address given again is digested with it to compare."""

        if self.query_check is None:
            return None
        return bytes.fromhex(self.query_check.split("$")[1])

    def same_place(self, other: DatabaseChoice) -> bool:
        """Whether ``other`` names the same database the same way, whatever its password.

        ``other`` must be made with this choice's :attr:`salt` (``database_choice(..., salt=)``),
        or two equal query strings compare as different.
        """

        return self._place() == other._place()

    def _place(self) -> tuple[object, ...]:
        return (
            self.drivername,
            self.username,
            self.host,
            self.port,
            self.database,
            self.query_check,
        )

    def describe(self) -> str:
        """The address for a banner or a message: no password, and nothing of the query string."""

        user = f"{self.username}@" if self.username else ""
        port = f":{self.port}" if self.port is not None else ""
        text = f"{self.drivername}://{user}{self.host or ''}{port}/{self.database or ''}"
        if self.query_check is not None:
            text += "?…"
        if self.withheld:
            text += " (password and query string not saved)"
        return text


def _authority_has_two_ats(url: str) -> bool:
    """Whether the part between ``://`` and the next ``/`` holds more than one ``@``.

    A password with an unencoded ``@`` followed by ``?k=v`` passes the data agent's check, and
    SQLAlchemy then reads the password's tail as the host and a query parameter (measured).
    """

    _, sep, rest = url.partition("://")
    return bool(sep) and rest.split("/", 1)[0].count("@") > 1


def database_choice(
    url: str, *, cwd: Path | None = None, salt: bytes | None = None
) -> DatabaseChoice:
    """Record the database ``url`` names, or refuse an address that cannot be read reliably.

    Refused rather than saved: an address with an unencoded ``@`` in its user name or password
    (the data agent's own reading, and a second ``@`` before the path), and one SQLAlchemy cannot
    read (an unexpanded ``$VARIABLE`` in the port, for example). Not every wrong split can be
    seen: an unencoded ``:`` in a user name is read as the start of the password. The message
    never repeats the address. ``salt`` is the saved choice's, when an address given again is to
    be compared with it.
    """

    import sqlalchemy as sa
    from model_project_constructor_data_agent.db import _untrusted_userinfo

    if _untrusted_userinfo(url) is not None or _authority_has_two_ats(url):
        raise ChoiceError(
            "--db-url cannot be read reliably: write an @ or a : that is part of a user name or "
            "password as %40 or %3A, and expand any $VARIABLE first. (The address is not shown, "
            "because it may hold a password.)"
        )
    try:
        parsed = sa.make_url(url)
    except Exception:
        raise ChoiceError(
            "--db-url: SQLAlchemy cannot read this as a database address (the form is "
            "dialect+driver://user:password@host:port/database). (The address is not shown, "
            "because it may hold a password.)"
        ) from None
    database = parsed.database
    if parsed.get_backend_name() == "sqlite" and database and database != ":memory:":
        # As SQLAlchemy opens it: from the current folder, and a ``~`` is a folder named ``~``.
        path = Path(database)
        if not path.is_absolute():
            path = (cwd if cwd is not None else Path.cwd()) / path
        database = os.path.normpath(path)
        parsed = parsed.set(database=database)
    query = parsed.query
    withheld = parsed.password is not None or bool(query)
    return DatabaseChoice(
        drivername=parsed.drivername,
        username=parsed.username,
        host=parsed.host,
        port=parsed.port,
        database=database,
        query_check=(None if not query else _query_check(query, salt or secrets.token_bytes(16))),
        withheld=withheld,
        url=None if withheld else parsed.render_as_string(hide_password=False),
    )


# --------------------------------------------------------------------------- model endpoints ---


#: What a model-endpoint address that is not a plain http(s) address is recorded and shown as.
UNREADABLE_ADDRESS = "(an address that cannot be read)"


def _address_only(url: str | None) -> str | None:
    """``url``'s scheme, host, port and path; ``None`` when blank.

    A user name, password, query or fragment is left out, so a change in one of them is not seen;
    so is a path holding an ``@`` (it may hold a credential), which is kept as ``/…``. Anything
    that is not an http(s) address with a host (``oauth2:TOKEN@host`` has no ``//``, so its token
    reads as a path) is :data:`UNREADABLE_ADDRESS`: nothing of it is kept, and the model library
    cannot call such an address either.
    """

    if url is None or not url.strip():
        return None
    try:
        parts = urlsplit(url.strip())
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port is not None else ""
    except ValueError:
        return UNREADABLE_ADDRESS
    if parts.scheme not in ("http", "https") or not host:
        return UNREADABLE_ADDRESS
    if ":" in host:
        host = f"[{host}]"
    path = "/…" if "@" in parts.path else parts.path
    return urlunsplit((parts.scheme, host + port, path, "", ""))


#: What ``endpoint_differences`` adds for a variable the model library reads under another name too.
_ALSO_READ = {"AWS_REGION": " (or AWS_DEFAULT_REGION, when AWS_REGION is unset)"}


def model_endpoint(provider: str, env: Mapping[str, str]) -> dict[str, str | None]:
    """The settings that choose where ``provider``'s model calls go, as the library would read them.

    ``None`` stands for unset (a blank value counts as unset, as the libraries treat it). For
    ``opencode`` and any provider this program does not know, the answer is empty: the routing
    lives where it cannot be seen from here.
    """

    def plain(name: str) -> str | None:
        value = env.get(name)
        return value if value else None

    if provider == "anthropic":
        return {"ANTHROPIC_BASE_URL": _address_only(env.get("ANTHROPIC_BASE_URL"))}
    if provider == "bedrock":
        return {
            # The SDK reads ``AWS_REGION or AWS_DEFAULT_REGION``: a blank first one falls through.
            "AWS_REGION": plain("AWS_REGION") or plain("AWS_DEFAULT_REGION"),
            "ANTHROPIC_BEDROCK_MANTLE_BASE_URL": _address_only(
                env.get("ANTHROPIC_BEDROCK_MANTLE_BASE_URL")
            ),
            "AWS_PROFILE": plain("AWS_PROFILE"),
        }
    return {}


def endpoint_differences(
    saved: Mapping[str, str | None], current: Mapping[str, str | None]
) -> list[str]:
    """One refusal sentence for each model-endpoint setting that is not what it was."""

    def shown(value: str | None) -> str:
        return "unset" if value is None else repr(value)

    messages = []
    for name in sorted(set(saved) | set(current)):
        before, now = saved.get(name), current.get(name)
        if before != now:
            messages.append(
                f"{name}{_ALSO_READ.get(name, '')} was {shown(before)} when the run was made and "
                f"is {shown(now)} now. The model service reads it by itself, so a resumed run "
                f"cannot reuse the saved value: set it back, or start a new run."
            )
    return messages


# --------------------------------------------------------------------------- host address ------


def checked_host_url(url: str) -> str:
    """``MPC_HOST_URL`` stripped, refused when it carries more than an address.

    A user name, a password, a query or a fragment in it would be saved in the run's choices (and
    is already printed and saved in ``RepoTarget.json``), and a host's token belongs in
    ``GITLAB_TOKEN`` or ``GITHUB_TOKEN``, never in the address. The value is not echoed.
    """

    text = url.strip()
    try:
        parts = urlsplit(text)
        has_userinfo = parts.username is not None or parts.password is not None
        host = parts.hostname
    except ValueError:
        raise ChoiceError("MPC_HOST_URL cannot be read as an address.") from None
    if parts.scheme not in ("http", "https") or not host:
        raise ChoiceError(
            "MPC_HOST_URL must be an http or https address with a host, such as "
            "https://gitlab.example.com. (The value is not shown, because it may hold a "
            "credential.)"
        )
    if has_userinfo or "@" in text or parts.query or parts.fragment:
        raise ChoiceError(
            "MPC_HOST_URL must be an address only, with no user name, password, query or "
            "fragment: the host's token belongs in GITLAB_TOKEN or GITHUB_TOKEN. (The value is "
            "not shown here, because it may hold a credential.)"
        )
    return text


# --------------------------------------------------------------------------- the record --------


class RunChoices(_Record):
    """Everything a run was told to do that a restart must not change. Never a secret.

    ``provider``, ``model`` and ``model_endpoint`` are ``None`` when no model is called
    (``llm == "none"``); ``intake_fixture`` is set only for a scripted interview (``llm ==
    "both"``); ``database`` is ``None`` when none was given.
    """

    format_version: Literal[1]
    demo: bool
    llm: LlmMode
    provider: str | None
    model: str | None
    model_endpoint: dict[str, str | None] | None
    intake_fixture: FileChoice | None
    database: DatabaseChoice | None
    host: str
    live: bool
    host_url: str
    namespace: str
    inventory_from_intake: bool
    curated_inventory: FileChoice | None


def parse_choices(text: str) -> RunChoices:
    """Read a saved record, refusing (never guessing at) one this program cannot trust.

    The message names what is wrong and where, never a value from the file.
    """

    try:
        raw = json.loads(text)
    except ValueError:
        raise ChoiceError(
            "the run's saved choices cannot be read (the file is cut short or is not JSON)."
        ) from None
    if not isinstance(raw, dict):
        raise ChoiceError("the run's saved choices cannot be read (the file holds no record).")
    version = raw.get("format_version")
    if version != FORMAT_VERSION and isinstance(version, int):
        raise ChoiceError(
            f"the run's saved choices are in format {version}, and this program reads format "
            f"{FORMAT_VERSION}: resume the run with the program that made it, or start a new run."
        )
    try:
        return RunChoices.model_validate_json(text)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors(include_input=False)
        )
        raise ChoiceError(f"the run's saved choices cannot be used ({problems}).") from None


__all__ = [
    "FORMAT_VERSION",
    "UNREADABLE_ADDRESS",
    "ChoiceError",
    "DatabaseChoice",
    "FileChoice",
    "LlmMode",
    "RunChoices",
    "checked_host_url",
    "conflict",
    "database_choice",
    "endpoint_differences",
    "file_choice",
    "model_endpoint",
    "parse_choices",
]
