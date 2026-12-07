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
  port, database and the *names* of its query parameters. Rendering it with the password masked is
  not enough, because SQLAlchemy masks only the password between ``:`` and ``@``. A password
  written in the query string (``?password=``, ``?token=``, an ``odbc_connect`` payload) would be
  saved as typed, and a password holding an unencoded ``@`` leaves its tail in the host. Both were
  measured. When anything was left out, a restart that needs the database must be given the address
  again, and it is compared part by part.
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


class DatabaseChoice(_Record):
    """Where the data agent's database is, without anything that would let someone else in.

    ``withheld`` is true when a password or a query value was left out: a restart that runs the
    data stage must then be given ``--db-url`` again. Otherwise ``url`` holds the whole address
    (a SQLite file made absolute), and a restart may reuse it.
    """

    drivername: str
    username: str | None
    host: str | None
    port: int | None
    database: str | None
    query_keys: list[str]
    withheld: bool
    url: str | None

    def same_place(self, other: DatabaseChoice) -> bool:
        """Whether ``other`` names the same database the same way, whatever its secrets."""

        return self._place() == other._place()

    def _place(self) -> tuple[object, ...]:
        return (
            self.drivername,
            self.username,
            self.host,
            self.port,
            self.database,
            self.query_keys,
        )

    def describe(self) -> str:
        """The address for a banner or a message: no password, and no query value."""

        user = f"{self.username}@" if self.username else ""
        port = f":{self.port}" if self.port is not None else ""
        text = f"{self.drivername}://{user}{self.host or ''}{port}/{self.database or ''}"
        if self.query_keys:
            text += "?" + "&".join(f"{key}=…" for key in self.query_keys)
        if self.withheld:
            text += " (password and query values not saved)"
        return text


def database_choice(url: str, *, cwd: Path | None = None) -> DatabaseChoice:
    """Record the database ``url`` names, or refuse an address that cannot be read reliably.

    An address SQLAlchemy would split in the wrong place is refused rather than saved: one with an
    unencoded ``@`` or ``:`` in a user name or password, or an unexpanded ``$VARIABLE``. The data
    agent's own reading decides which those are, and its masking is what the message shows.
    """

    import sqlalchemy as sa
    from model_project_constructor_data_agent.db import _untrusted_userinfo, redact_db_url

    if _untrusted_userinfo(url) is not None:
        raise ChoiceError(
            f"--db-url {redact_db_url(url)!r} cannot be read reliably: write an @ or a : that is "
            f"part of a user name or password as %40 or %3A, and expand any $VARIABLE first."
        )
    try:
        parsed = sa.make_url(url)
    except Exception:
        raise ChoiceError(
            f"--db-url {redact_db_url(url)!r}: SQLAlchemy cannot read this as a database "
            f"address (the form is dialect+driver://user:password@host:port/database)."
        ) from None
    database = parsed.database
    if parsed.get_backend_name() == "sqlite" and database and database != ":memory:":
        path = Path(database).expanduser()
        if not path.is_absolute():
            path = (cwd if cwd is not None else Path.cwd()) / path
        database = os.path.normpath(path)
        parsed = parsed.set(database=database)
    withheld = parsed.password is not None or bool(parsed.query)
    return DatabaseChoice(
        drivername=parsed.drivername,
        username=parsed.username,
        host=parsed.host,
        port=parsed.port,
        database=database,
        query_keys=sorted(parsed.query),
        withheld=withheld,
        url=None if withheld else parsed.render_as_string(hide_password=False),
    )


# --------------------------------------------------------------------------- model endpoints ---


def _address_only(url: str | None) -> str | None:
    """``url`` without a user name, password, query or fragment; ``None`` when blank."""

    if url is None or not url.strip():
        return None
    try:
        parts = urlsplit(url.strip())
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port is not None else ""
    except ValueError:
        return "(an address that cannot be read)"
    if ":" in host:
        host = f"[{host}]"
    return urlunsplit((parts.scheme, host + port, parts.path, "", ""))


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
    except ValueError:
        raise ChoiceError("MPC_HOST_URL cannot be read as an address.") from None
    if has_userinfo or parts.query or parts.fragment:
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
