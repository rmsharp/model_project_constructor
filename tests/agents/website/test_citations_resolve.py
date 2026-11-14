"""Every file a generated project's documents name is a file it has (Session 309's ruling).

The model card and the EU AI Act file used to name the validation plan, the monitoring plan, the
deployment gates, a datasheet and an audit log that a lower risk tier, or a report with no primary
queries, never writes. Six files cited a section of this repository's architecture plan, a
concept-era archive no generated project has, and the EDA notebook named a module a reader cannot
import. Nothing saw it: the generated check reads no prose. This runs the real ``WebsiteAgent``
for every risk tier, with and without ``affects_consumers`` and with and without primary queries
(16 projects) and holds the three rules the operator ruled:

* every backticked path in every generated ``.md`` and ``.qmd`` is a file, a directory or a glob
  with a match (a token with ``<`` is a placeholder and is skipped; a bare file name may be any
  directory's, because ``deployment_gates.md`` cites ``ongoing_monitoring.md`` without a path);
* no generated file names this repository's architecture plan;
* ``analysis/03_eda.qmd`` names the module that loads the data by its importable name.
"""

from __future__ import annotations

import fnmatch
import itertools
import json
import re
from pathlib import Path, PurePosixPath

import pytest

from model_project_constructor.agents.website.agent import WebsiteAgent
from model_project_constructor.agents.website.fake_client import FakeRepoClient
from model_project_constructor.agents.website.templates import (
    derive_project_name,
    derive_project_slug,
)
from model_project_constructor.schemas.v1.data import DataReport
from model_project_constructor.schemas.v1.intake import IntakeReport
from model_project_constructor.schemas.v1.repo import RepoTarget

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
HINT = "Citations Check"
SLUG = derive_project_slug(derive_project_name(HINT))
TIERS = ["tier_1_critical", "tier_2_high", "tier_3_moderate", "tier_4_low"]
CELLS = list(itertools.product(TIERS, [True, False], [True, False]))
IDS = [f"{tier}-consumers={c}-queries={q}" for tier, c, q in CELLS]

# What a backticked token must look like to be read as a path: no space, and a slash or one of
# these suffixes (so ``data_loading.load_primary`` and ``risk_tier`` are not paths).
SUFFIXES = {".md", ".py", ".sql", ".json", ".yaml", ".yml", ".qmd", ".toml", ".txt"}

# Named by design and not files of the project (file, token): the README tells the reader to
# write ``_quarto.yml``; the audit-log README describes what each dated review directory holds.
ALLOWED = {
    ("README.md", "_quarto.yml"),
    ("governance/audit_log/README.md", "review.md"),
    ("governance/audit_log/README.md", "artifacts/"),
    ("governance/audit_log/README.md", "signoffs.yaml"),
}

FENCE = re.compile(r"^```.*?^```", flags=re.DOTALL | re.MULTILINE)
BACKTICKED = re.compile(r"`([^`\n]+)`")


def unresolved(files: dict[str, str]) -> tuple[list[tuple[str, str]], int]:
    """The (document, token) pairs naming no file, directory or glob match, and how many it read."""

    names = {PurePosixPath(path).name for path in files}
    missing: list[tuple[str, str]] = []
    checked = 0
    for path, text in files.items():
        if not path.endswith((".md", ".qmd")):
            continue
        for token in BACKTICKED.findall(FENCE.sub("", text)):
            looks_like_a_path = " " not in token and (
                "/" in token or PurePosixPath(token).suffix in SUFFIXES
            )
            if not looks_like_a_path or "<" in token or (path, token) in ALLOWED:
                continue
            checked += 1
            bare = token.rstrip("/")
            found = (
                bare in files
                or any(p.startswith(bare + "/") for p in files)
                or ("*" in token and any(fnmatch.fnmatchcase(p, token) for p in files))
                or ("/" not in token and token in names)
            )
            if not found:
                missing.append((path, token))
    return missing, checked


@pytest.fixture(scope="module", params=CELLS, ids=IDS)
def project(request: pytest.FixtureRequest) -> dict[str, str]:
    tier, affects_consumers, has_queries = request.param
    intake = json.loads((FIXTURES / "tier1_intake.json").read_text())
    intake["governance"].update(risk_tier=tier, affects_consumers=affects_consumers)
    data = json.loads((FIXTURES / "sample_datareport.json").read_text())
    if not has_queries:
        data["primary_queries"] = []
    client = FakeRepoClient()
    target = RepoTarget(
        host_url="https://gitlab.example.com",
        namespace="data-science/model-drafts",
        project_name_hint=HINT,
        visibility="private",
    )
    result = WebsiteAgent(client, ci_platform="gitlab").run(
        IntakeReport.model_validate(intake), DataReport.model_validate(data), target
    )
    assert result.status == "COMPLETE", result.failure_reason
    return client.get_files(result.project_id)


def test_every_path_a_document_names_is_a_path_the_project_has(project: dict[str, str]) -> None:
    missing, checked = unresolved(project)
    assert missing == []
    # Measured: 15 to 48 tokens a project. An emptied extraction would pass every cell.
    assert checked >= 10


def test_no_generated_file_names_the_architecture_plan(project: dict[str, str]) -> None:
    assert [path for path, text in project.items() if "architecture-plan" in text] == []


def test_the_eda_notebook_names_the_module_by_its_importable_name(project: dict[str, str]) -> None:
    assert f"``{SLUG}.data_loading.load_primary``" in project["analysis/03_eda.qmd"]
    assert "def load_primary(" in project[f"src/{SLUG}/data_loading.py"]


class TestTheCheckerCanFail:
    """The three rules above are worth what this can catch, so it is shown to catch each."""

    FILES: dict[str, str] = {
        "governance/model_card.md": "See `governance/plan.md`.\n",
        "data/datasheet_a.md": "x\n",
        "data/README.md": "`data/datasheet_*.md` `data/` `deploy.md` `data/datasheet_<q>.md`\n",
        "governance/deploy.md": "x\n",
    }

    def test_a_path_with_no_file_is_reported(self) -> None:
        missing, _ = unresolved(self.FILES)
        assert missing == [("governance/model_card.md", "governance/plan.md")]

    def test_a_glob_a_directory_a_bare_name_and_a_placeholder_pass(self) -> None:
        files = {k: v for k, v in self.FILES.items() if k != "governance/model_card.md"}
        assert unresolved(files) == ([], 3)

    def test_a_glob_with_no_match_is_reported(self) -> None:
        files = {**self.FILES, "data/README.md": "`data/sheet_*.md`\n"}
        assert ("data/README.md", "data/sheet_*.md") in unresolved(files)[0]

    def test_an_allowed_pair_passes_only_in_its_own_file(self) -> None:
        assert unresolved({"README.md": "`_quarto.yml`\n"}) == ([], 0)
        assert unresolved({"data/README.md": "`_quarto.yml`\n"})[0] == [
            ("data/README.md", "_quarto.yml")
        ]

    def test_a_token_in_a_code_fence_is_not_read(self) -> None:
        text = "```\n`missing/file.md`\n```\n"
        assert unresolved({"README.md": text}) == ([], 0)
