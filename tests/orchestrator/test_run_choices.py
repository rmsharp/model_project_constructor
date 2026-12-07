"""Tests for ``orchestrator.run_choices``: what a run of ``scripts/run_pipeline.py`` saves about
itself so that ``--resume`` reuses it (readiness audit of 2026-12-04, finding B2).

The record must never hold a secret. A database address is saved as its parts, never rendered with
the password masked: SQLAlchemy's ``render_as_string(hide_password=True)`` leaves a password that is
written in the query string, and a password holding an unencoded ``@`` leaves its tail in the host
(both measured in Session 330's scouting). So the tests below dump each record whole and look for
the secret anywhere in it.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from model_project_constructor.orchestrator.config import ConfigError
from model_project_constructor.orchestrator.run_choices import (
    FORMAT_VERSION,
    ChoiceError,
    DatabaseChoice,
    FileChoice,
    RunChoices,
    checked_host_url,
    conflict,
    database_choice,
    endpoint_differences,
    file_choice,
    model_endpoint,
    parse_choices,
)

SECRET = "hunter2"


def _choices(**overrides: object) -> RunChoices:
    fields: dict[str, object] = {
        "format_version": FORMAT_VERSION,
        "demo": False,
        "llm": "both",
        "provider": "anthropic",
        "model": "claude-opus-4-7",
        "model_endpoint": {"ANTHROPIC_BASE_URL": None},
        "intake_fixture": FileChoice(path="/abs/answers.yaml", sha256="0" * 64),
        "database": None,
        "host": "gitlab",
        "live": False,
        "host_url": "https://gitlab.com/api/v4",
        "namespace": "data-science/model-drafts",
        "inventory_from_intake": False,
        "curated_inventory": None,
    }
    fields.update(overrides)
    return RunChoices.model_validate(fields)


# --------------------------------------------------------------------------- errors ------------


def test_a_choice_error_is_a_config_error() -> None:
    """The script turns a ``ConfigError`` into a usage error (exit 2); a refusal must be one."""
    assert issubclass(ChoiceError, ConfigError)


def test_a_conflict_names_the_choice_both_values_and_the_two_ways_out() -> None:
    message = str(conflict("--provider", saved="bedrock", given="anthropic"))
    assert "--provider" in message
    assert "'bedrock'" in message
    assert "'anthropic'" in message
    assert "leave --provider out" in message
    assert "new run" in message


def test_a_conflict_with_a_choice_the_run_did_not_make_says_so() -> None:
    message = str(conflict("--db-url", saved=None, given="sqlite:////tmp/x.db"))
    assert "not given when the run was made" in message


# --------------------------------------------------------------------------- files -------------


def test_a_file_is_saved_by_its_absolute_path_and_its_content(tmp_path: Path) -> None:
    (tmp_path / "answers.yaml").write_bytes(b"stakeholder_id: s\n")
    choice = file_choice("answers.yaml", cwd=tmp_path)
    assert choice.path == str((tmp_path / "answers.yaml").resolve())
    assert choice.sha256 == hashlib.sha256(b"stakeholder_id: s\n").hexdigest()
    assert choice.changed() is None


def test_a_file_that_is_missing_is_refused_by_name(tmp_path: Path) -> None:
    with pytest.raises(ChoiceError, match="nowhere.yaml"):
        file_choice(tmp_path / "nowhere.yaml")


def test_an_edited_or_deleted_file_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "inventory.json"
    path.write_bytes(b"{}")
    choice = file_choice(path)
    path.write_bytes(b'{"sources": []}')
    assert "changed since the run was made" in (choice.changed() or "")
    path.unlink()
    assert "no longer there" in (choice.changed() or "")


# --------------------------------------------------------------------------- databases ---------


@pytest.mark.parametrize(
    "url",
    [
        f"postgresql://ann:{SECRET}@db.corp:5432/claims",
        f"postgresql://db.corp/claims?password={SECRET}&sslmode=require",
        f"snowflake://ann:p@acct/db?token={SECRET}",
        f"mssql+pyodbc:///?odbc_connect=DRIVER%3D%7BX%7D%3BUID%3Dann%3BPWD%3D{SECRET}",
        f"trino://ann@trino.corp/cat?sig=abc{SECRET}",
        # An unencoded ``&`` turns the rest of a value into a parameter NAME (review, Session 330).
        f"sqlite:///x.db?password=Tr0ub&{SECRET}=x",
        f"mssql+pyodbc:///?odbc_connect=DRIVER={{X}};UID=u;PWD=Tr0ub&{SECRET};Encrypt=yes",
    ],
    ids=[
        "userinfo",
        "query-password",
        "query-token",
        "odbc-connect",
        "query-signature",
        "ampersand-in-a-value",
        "unencoded-odbc-connect",
    ],
)
def test_no_secret_of_a_database_address_is_saved(url: str) -> None:
    choice = database_choice(url)
    assert choice.withheld is True
    assert choice.url is None
    assert SECRET not in choice.model_dump_json()
    assert SECRET not in choice.describe()


def test_a_description_of_an_address_with_no_user_or_port_has_neither() -> None:
    assert database_choice("sqlite:////tmp/x.db").describe() == "sqlite:////tmp/x.db"


def test_a_password_free_address_is_saved_whole_so_a_restart_can_reuse_it() -> None:
    choice = database_choice("postgresql://ann@db.corp:5432/claims?")
    assert choice == DatabaseChoice(
        drivername="postgresql",
        username="ann",
        host="db.corp",
        port=5432,
        database="claims",
        query_check=None,
        withheld=False,
        url="postgresql://ann@db.corp:5432/claims",
    )
    assert choice.salt is None


def test_the_query_string_is_kept_only_as_a_salted_digest() -> None:
    choice = database_choice("postgresql://h/d?sslmode=require&application_name=mpc")
    saved = choice.model_dump_json()
    assert "require" not in saved and "sslmode" not in saved and "application_name" not in saved
    assert choice.withheld is True
    assert choice.query_check is not None and choice.query_check.startswith("scrypt$")
    # A fresh salt each time, so the same query string gives a different digest in two records.
    assert database_choice("postgresql://h/d?sslmode=require").query_check != (
        database_choice("postgresql://h/d?sslmode=require").query_check
    )


def test_the_order_of_the_query_parameters_does_not_matter() -> None:
    saved = database_choice("postgresql://h/d?a=1&b=2")
    assert saved.same_place(database_choice("postgresql://h/d?b=2&a=1", salt=saved.salt))


def test_a_relative_sqlite_file_is_saved_by_its_absolute_path(tmp_path: Path) -> None:
    choice = database_choice("sqlite:///claims.db", cwd=tmp_path)
    assert choice.database == str(tmp_path / "claims.db")
    assert choice.url == f"sqlite:///{tmp_path / 'claims.db'}"
    assert choice.withheld is False


def test_a_sqlite_tilde_is_saved_as_sqlalchemy_opens_it(tmp_path: Path, monkeypatch) -> None:
    """SQLAlchemy does not expand ``~``: the run opens a folder named ``~`` in the current one,
    so a resume that reuses the saved address must open that same file (review, Session 330)."""
    import os

    import sqlalchemy as sa

    monkeypatch.chdir(tmp_path)
    url = "sqlite:///~/claims.db"
    choice = database_choice(url)
    opened = sa.create_engine(url).dialect.create_connect_args(sa.make_url(url))[0][0]
    assert choice.database is not None
    assert os.path.realpath(choice.database) == os.path.realpath(opened)
    assert os.path.realpath(choice.database) == os.path.realpath(tmp_path / "~" / "claims.db")


@pytest.mark.parametrize("url", ["sqlite://", "sqlite:///:memory:"])
def test_an_in_memory_sqlite_database_has_no_path_to_make_absolute(url: str) -> None:
    assert database_choice(url).withheld is False


@pytest.mark.parametrize(
    "url",
    [
        f"postgresql://ann:pa@{SECRET}@db.corp/claims",
        f"postgresql://ann:{SECRET}@db.corp:$DB_PORT/claims",
        # A second ``@`` followed by ``?k=v`` passes the data agent's check (review, Session 330).
        f"postgresql://ann:Sunset@{SECRET}?k=Q9@dbhost:5432/claims",
    ],
    ids=["unencoded-at-in-password", "unexpanded-variable", "second-at-before-a-query"],
)
def test_an_address_that_cannot_be_read_reliably_is_refused_without_its_secret(url: str) -> None:
    with pytest.raises(ChoiceError) as caught:
        database_choice(url)
    assert SECRET not in str(caught.value)
    assert "%40" in str(caught.value)


def test_an_address_that_is_not_one_is_refused_without_being_repeated() -> None:
    url = f"postgresql://reporting:$DB_PORT/claims?jwt={SECRET}"
    with pytest.raises(ChoiceError, match="cannot read") as caught:
        database_choice(url)
    assert SECRET not in str(caught.value)


def test_two_addresses_name_the_same_place_whatever_their_password() -> None:
    saved = database_choice("postgresql://ann:old@db.corp/claims?sslmode=require")

    def given(url: str) -> DatabaseChoice:
        return database_choice(url, salt=saved.salt)

    assert saved.same_place(given("postgresql://ann:new@db.corp/claims?sslmode=require"))
    assert not saved.same_place(given("postgresql://ann:old@db.corp/claims?sslmode=verify"))
    assert not saved.same_place(given("postgresql://ann:old@db.prod/claims?sslmode=require"))
    assert not saved.same_place(given("postgresql://ann:old@db.corp/claims"))
    assert not saved.same_place(given("postgresql+psycopg://ann:o@db.corp/claims?sslmode=require"))


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("postgresql://ann:pw@/claims?host=db.prod", "postgresql://ann:pw@/claims?host=db.other"),
        (
            "mssql+pyodbc:///?odbc_connect=SERVER%3Dprod%3BDATABASE%3Dclaims",
            "mssql+pyodbc:///?odbc_connect=SERVER%3Dtest%3BDATABASE%3Dscratch",
        ),
    ],
    ids=["host-in-the-query", "odbc-connect"],
)
def test_a_server_named_in_the_query_string_is_compared(first: str, second: str) -> None:
    """Review, Session 330: comparing only the parameter names let a resume switch servers."""
    saved = database_choice(first)
    assert saved.same_place(database_choice(first, salt=saved.salt))
    assert not saved.same_place(database_choice(second, salt=saved.salt))


def test_a_description_shows_the_place_and_says_what_was_left_out() -> None:
    text = database_choice(f"postgresql://ann:{SECRET}@db.corp:5432/claims?sslmode=x").describe()
    assert text.startswith("postgresql://ann@db.corp:5432/claims?…")
    assert "not saved" in text and "sslmode" not in text


# --------------------------------------------------------------------------- model endpoints ---


def test_the_anthropic_endpoint_is_its_base_url_without_credentials() -> None:
    env = {"ANTHROPIC_BASE_URL": f"https://ann:{SECRET}@gw.corp:8443/anthropic?key={SECRET}#x"}
    assert model_endpoint("anthropic", env) == {
        "ANTHROPIC_BASE_URL": "https://gw.corp:8443/anthropic"
    }
    assert model_endpoint("anthropic", {}) == {"ANTHROPIC_BASE_URL": None}
    assert model_endpoint("anthropic", {"ANTHROPIC_BASE_URL": "  "}) == {"ANTHROPIC_BASE_URL": None}


def test_the_bedrock_endpoint_is_its_region_its_address_and_its_profile() -> None:
    env = {"AWS_REGION": "", "AWS_DEFAULT_REGION": "eu-west-1", "AWS_PROFILE": "claims"}
    assert model_endpoint("bedrock", env) == {
        "AWS_REGION": "eu-west-1",
        "ANTHROPIC_BEDROCK_MANTLE_BASE_URL": None,
        "AWS_PROFILE": "claims",
    }
    assert (
        model_endpoint("bedrock", {"AWS_REGION": "us-east-1", "AWS_DEFAULT_REGION": "x"})[
            "AWS_REGION"
        ]
        == "us-east-1"
    )


@pytest.mark.parametrize(
    ("raw", "kept"),
    [
        ("https://[::1]:8443/v1", "https://[::1]:8443/v1"),
        ("https://gw.corp:notaport/v1", "(an address that cannot be read)"),
        # A credential written without ``//`` is in the path, not the user name (review, S330).
        (f"oauth2:{SECRET}@gw.corp", "(an address that cannot be read)"),
        (f"https:/oauth2:{SECRET}@gw.corp", "(an address that cannot be read)"),
        (f"https://gw.corp/oauth2:{SECRET}@x", "(an address that cannot be read)"),
    ],
    ids=["ipv6", "unreadable", "no-slashes", "one-slash", "at-in-the-path"],
)
def test_an_endpoint_address_is_kept_as_an_address(raw: str, kept: str) -> None:
    assert model_endpoint("anthropic", {"ANTHROPIC_BASE_URL": raw}) == {"ANTHROPIC_BASE_URL": kept}


def test_opencode_has_no_endpoint_this_program_can_see() -> None:
    assert model_endpoint("opencode", {"ANTHROPIC_BASE_URL": "https://gw"}) == {}


def test_an_endpoint_difference_names_the_variable_and_both_values() -> None:
    saved = {"AWS_REGION": "us-east-1", "AWS_PROFILE": None}
    assert endpoint_differences(saved, dict(saved)) == []
    [message] = endpoint_differences(saved, {"AWS_REGION": "eu-west-1", "AWS_PROFILE": None})
    assert "AWS_REGION" in message
    assert "'us-east-1'" in message
    assert "'eu-west-1'" in message
    assert "AWS_DEFAULT_REGION" in message
    [unset] = endpoint_differences({"AWS_PROFILE": "claims"}, {"AWS_PROFILE": None})
    assert "unset" in unset


# --------------------------------------------------------------------------- host address ------


def test_a_host_address_that_cannot_be_read_is_refused() -> None:
    with pytest.raises(ChoiceError, match="cannot be read"):
        checked_host_url("https://[gitlab.corp/api/v4")


def test_a_plain_host_address_is_kept() -> None:
    assert checked_host_url(" https://gitlab.corp/api/v4 ") == "https://gitlab.corp/api/v4"


@pytest.mark.parametrize(
    "url",
    [
        f"https://ann:{SECRET}@gitlab.corp/api/v4",
        f"https://gitlab.corp/api/v4?private_token={SECRET}",
        f"oauth2:{SECRET}@gitlab.corp",
        f"https:/oauth2:{SECRET}@gitlab.corp",
        f"https://gitlab.corp/oauth2:{SECRET}@x",
        f"gitlab.corp/{SECRET}",
    ],
    ids=["userinfo", "query", "no-slashes", "one-slash", "at-in-the-path", "no-scheme"],
)
def test_a_host_address_carrying_more_than_an_address_is_refused_unechoed(url: str) -> None:
    with pytest.raises(ChoiceError) as caught:
        checked_host_url(url)
    assert SECRET not in str(caught.value)
    assert "MPC_HOST_URL" in str(caught.value)


# --------------------------------------------------------------------------- the record --------


def test_the_record_round_trips_through_its_text() -> None:
    choices = _choices(database=database_choice("sqlite:////tmp/claims.db"))
    assert parse_choices(choices.model_dump_json(indent=2)) == choices


def test_a_file_cut_short_is_refused_not_treated_as_absent() -> None:
    text = _choices().model_dump_json()
    with pytest.raises(ChoiceError, match="cannot be read"):
        parse_choices(text[: len(text) // 2])


def test_a_field_the_program_does_not_know_is_refused_by_name() -> None:
    data = json.loads(_choices().model_dump_json())
    data["temperature"] = 0.2
    with pytest.raises(ChoiceError, match="temperature"):
        parse_choices(json.dumps(data))


def test_a_missing_field_or_a_wrong_type_is_refused_without_echoing_the_value() -> None:
    data = json.loads(_choices().model_dump_json())
    data["live"] = "yes-please-UNIQUE"
    del data["namespace"]
    with pytest.raises(ChoiceError) as caught:
        parse_choices(json.dumps(data))
    assert "live" in str(caught.value)
    assert "namespace" in str(caught.value)
    assert "UNIQUE" not in str(caught.value)


def test_another_format_is_named_as_one() -> None:
    data = json.loads(_choices().model_dump_json())
    data["format_version"] = 2
    with pytest.raises(ChoiceError, match="format 2"):
        parse_choices(json.dumps(data))


def test_text_that_is_not_an_object_is_refused() -> None:
    with pytest.raises(ChoiceError, match="cannot be read"):
        parse_choices("[1, 2]")
