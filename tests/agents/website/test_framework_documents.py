"""The model card names the documents a framework asks for and the project lacks; the EU file says
where it applies (Session 313, the operator's rulings (i) and (ii) of Session 311).

``BACKLOG.md``'s item "What the scaffold still gets wrong after Larkspur point (2)" has both
rulings. Session 310 made the two documents cite only files the project has, but a declared
framework whose map entry names a file the risk tier or the consumer flag leaves out was still
dropped without a word (26 of the 64 cells of 4 tiers x ``affects_consumers`` x 8 framework sets
lose a mapped file; 20 of the 40 with exactly one of the five known frameworks):

* (i) ``render_model_card`` prints one line, in ``Ethical Considerations``, naming for each such
  framework the *titles* of the documents it lacks (titles are not paths, so the citation guard in
  ``test_citations_resolve.py`` is untouched). The line says the scaffold's map names them, not the
  regulation. A call with an empty set must not list the card itself;
* (ii) the EU file keeps its ``affects_consumers`` trigger and says in its header that it is
  written for every consumer-facing project and applies only if the model or its output is used in
  the EU, and it prints a yes/no line for whether an EU framework is declared. The line is derived
  and echoes no declared name, so no report text reaches the file.

The titles, and each framework's line for a call with an empty set, are typed here and not read
from the generator: a test that computed its expectation with the generator's own table would pass
whatever the table held. The 64-cell oracle reads which documents each framework's entry names
from the map, and holds them against the files the build really writes.
"""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

import pytest

from model_project_constructor.agents.website import governance_templates
from model_project_constructor.agents.website.governance_templates import (
    build_governance_files,
    render_eu_ai_act_compliance,
    render_model_card,
)
from model_project_constructor.schemas.v1.data import DataReport
from model_project_constructor.schemas.v1.intake import IntakeReport

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
CARD = "governance/model_card.md"
EU_FILE = "governance/eu_ai_act_compliance.md"

# The `# ` heading each governance document prints, typed here.
TITLES = {
    "governance/model_card.md": "Model Card",
    "governance/change_log.md": "Change Log",
    "governance/three_pillar_validation.md": "Three-Pillar Validation Plan",
    "governance/ongoing_monitoring.md": "Ongoing Monitoring Plan",
    "governance/deployment_gates.md": "Deployment Gates",
    "governance/impact_assessment.md": "Pre-Deployment Impact Assessment",
    "governance/regulatory_mapping.md": "Regulatory Mapping",
    "governance/lcp_integration.md": "Life Cycle Process Integration",
    "governance/audit_log/README.md": "Audit Log",
    "governance/eu_ai_act_compliance.md": "EU AI Act Compliance Mapping",
}

LINE_START = "- Documents the scaffold's framework map names that this project does not have"
LINE_PREFIX = f"{LINE_START} (the map is the scaffold's, not the regulation's): "
EU_LABEL = "- **EU framework declared (`EU_AI_ACT_ART_9` or `GDPR_ART_22`):** "

TIERS = ["tier_1_critical", "tier_2_high", "tier_3_moderate", "tier_4_low"]
ALL_FIVE = ["SR_26_2", "NAIC_AIS", "EU_AI_ACT_ART_9", "GDPR_ART_22", "ASOP_56"]
FRAMEWORK_SETS = [
    [],
    ["SR_26_2"],
    ["NAIC_AIS"],
    ["EU_AI_ACT_ART_9"],
    ["GDPR_ART_22"],
    ["ASOP_56"],
    ALL_FIVE,
    ["NOT_A_FRAMEWORK"],
]
CELLS = list(itertools.product(TIERS, [True, False], range(len(FRAMEWORK_SETS))))
IDS = [f"{tier}-consumers={c}-set{n}" for tier, c, n in CELLS]


def _reports() -> tuple[dict[str, Any], dict[str, Any]]:
    intake = IntakeReport.model_validate_json((FIXTURES / "tier1_intake.json").read_text())
    data = DataReport.model_validate_json((FIXTURES / "sample_datareport.json").read_text())
    return intake.model_dump(mode="json"), data.model_dump(mode="json")


def _build(
    tier: str, consumers: bool, frameworks: list[str], *, queries: bool = True
) -> dict[str, str]:
    intake, data = _reports()
    intake["governance"] = {
        **intake["governance"],
        "risk_tier": tier,
        "affects_consumers": consumers,
        "regulatory_frameworks": frameworks,
    }
    if not queries:
        data["primary_queries"] = []
    return build_governance_files(
        intake=intake, data=data, project_name="Documents Check", project_slug="documents_check"
    )


def _intake(frameworks: list[str]) -> dict[str, Any]:
    intake, _ = _reports()
    intake["governance"] = {**intake["governance"], "regulatory_frameworks": frameworks}
    return intake


def _expected_line(frameworks: list[str], files: Any) -> str | None:
    """The line the card must carry: each declared framework the map knows, once and in declared
    order, with the titles of the documents its entry names that ``files`` lacks (never the
    card)."""

    named: list[str] = []
    parts: list[str] = []
    for framework in frameworks:
        entry = governance_templates._FRAMEWORK_ARTIFACTS.get(framework)
        if entry is None or framework in named:
            continue
        named.append(framework)
        lacking = [TITLES[path] for path in entry if path not in files and path != CARD]
        if lacking:
            parts.append(f"{framework} ({', '.join(lacking)})")
    return f"{LINE_PREFIX}{'; '.join(parts)}\n" if parts else None


def _line(card: str) -> list[str]:
    return [line for line in card.splitlines(keepends=True) if line.startswith(LINE_START)]


@pytest.mark.parametrize(("tier", "consumers", "n"), CELLS, ids=IDS)
def test_the_card_names_exactly_the_documents_the_map_asks_for_and_the_project_lacks(
    tier: str, consumers: bool, n: int
) -> None:
    frameworks = FRAMEWORK_SETS[n]
    files = _build(tier, consumers, frameworks)
    expected = _expected_line(frameworks, files)
    assert _line(files[CARD]) == ([] if expected is None else [expected])


def test_the_line_follows_the_declared_frameworks_in_the_ethical_considerations() -> None:
    files = _build("tier_3_moderate", True, ["NAIC_AIS"])
    lines = files[CARD].splitlines(keepends=True)
    at = next(i for i, line in enumerate(lines) if line.startswith("- Regulatory frameworks:"))
    assert lines[at + 1] == (
        f"{LINE_PREFIX}NAIC_AIS (Pre-Deployment Impact Assessment, Regulatory Mapping)\n"
    )
    assert lines[at - 4] == "## Ethical Considerations\n"


def test_26_of_the_64_cells_lose_a_mapped_file_and_each_says_so() -> None:
    """The ruling's measurement: 4 tiers x the consumer flag x 8 framework sets, 26 cells lose a
    mapped file, 20 of the 40 with exactly one of the five known frameworks; and the card says so
    in exactly those cells."""

    lost = 0
    single = 0
    for tier, consumers, n in CELLS:
        frameworks = FRAMEWORK_SETS[n]
        files = _build(tier, consumers, frameworks)
        loses = any(
            path not in files
            for framework in frameworks
            for path in governance_templates._FRAMEWORK_ARTIFACTS.get(framework, [])
            if path != CARD
        )
        assert bool(_line(files[CARD])) == loses, (tier, consumers, frameworks)
        lost += loses
        single += loses and len(frameworks) == 1 and frameworks[0] in ALL_FIVE
    assert (lost, single) == (26, 20)


def test_a_project_that_has_every_mapped_file_says_nothing() -> None:
    files = _build("tier_1_critical", True, ALL_FIVE)
    assert _line(files[CARD]) == []


def test_the_line_names_titles_and_never_a_path() -> None:
    line = _line(_build("tier_4_low", True, ALL_FIVE)[CARD])[0]
    assert ".md" not in line and "/" not in line and "datasheet" not in line.lower()


def test_the_line_does_not_depend_on_the_datasheets() -> None:
    with_queries = _line(_build("tier_3_moderate", True, ["NAIC_AIS"])[CARD])
    without = _line(_build("tier_3_moderate", True, ["NAIC_AIS"], queries=False)[CARD])
    assert with_queries == without != []


# Typed, for a call with an empty set: each framework's map entry without the card, in the map's
# order, titled. Nothing here is read from the generator, so a document dropped from or reordered
# in an entry fails here even where the build's own set would still lack it.
EMPTY_SET_LINE = {
    "SR_26_2": "SR_26_2 (Three-Pillar Validation Plan, Ongoing Monitoring Plan, Change Log)",
    "NAIC_AIS": "NAIC_AIS (Pre-Deployment Impact Assessment, Regulatory Mapping, Change Log)",
    "EU_AI_ACT_ART_9": (
        "EU_AI_ACT_ART_9 (EU AI Act Compliance Mapping, Pre-Deployment Impact Assessment, "
        "Regulatory Mapping)"
    ),
    "GDPR_ART_22": (
        "GDPR_ART_22 (EU AI Act Compliance Mapping, Pre-Deployment Impact Assessment, "
        "Regulatory Mapping)"
    ),
    "ASOP_56": "ASOP_56 (Three-Pillar Validation Plan)",
}


@pytest.mark.parametrize("framework", list(EMPTY_SET_LINE))
def test_a_call_with_an_empty_set_does_not_list_the_card_itself(framework: str) -> None:
    """One framework at a time, so the rule is held for each entry that names the card (SR_26_2,
    NAIC_AIS, ASOP_56) and the two that do not."""

    card = render_model_card(
        intake=_intake([framework]), project_name="p", emitted_paths=frozenset()
    )
    assert _line(card) == [f"{LINE_PREFIX}{EMPTY_SET_LINE[framework]}\n"]


def test_two_frameworks_with_an_empty_set_are_joined_by_a_semicolon_in_declared_order() -> None:
    card = render_model_card(
        intake=_intake(["SR_26_2", "ASOP_56"]), project_name="p", emitted_paths=frozenset()
    )
    assert _line(card) == [
        f"{LINE_PREFIX}{EMPTY_SET_LINE['SR_26_2']}; {EMPTY_SET_LINE['ASOP_56']}\n"
    ]


def test_a_set_that_holds_other_files_but_not_the_card_still_does_not_list_it() -> None:
    card = render_model_card(
        intake=_intake(["SR_26_2", "NAIC_AIS"]),
        project_name="p",
        emitted_paths=frozenset({"governance/three_pillar_validation.md"}),
    )
    assert _line(card) == [
        f"{LINE_PREFIX}SR_26_2 (Ongoing Monitoring Plan, Change Log); "
        "NAIC_AIS (Pre-Deployment Impact Assessment, Regulatory Mapping, Change Log)\n"
    ]


@pytest.mark.parametrize("kind", [list, tuple, frozenset, set])
def test_any_collection_of_paths_is_read_the_same_way(kind: type) -> None:
    """``emitted_paths`` is a ``Collection[str]``; the build passes a frozenset."""

    held = kind(
        [
            CARD,
            "governance/change_log.md",
            "governance/three_pillar_validation.md",
            "governance/ongoing_monitoring.md",
        ]
    )
    card = render_model_card(intake=_intake(["SR_26_2"]), project_name="p", emitted_paths=held)
    assert _line(card) == []


def test_the_blank_lines_around_the_two_new_lines_are_kept() -> None:
    card = _build("tier_3_moderate", True, ["NAIC_AIS"])[CARD]
    assert (
        f"{LINE_PREFIX}NAIC_AIS (Pre-Deployment Impact Assessment, Regulatory Mapping)\n"
        "\n## Caveats and Recommendations\n"
    ) in card
    bare = _build("tier_1_critical", True, [])[CARD]
    assert "- Regulatory frameworks: (none)\n\n## Caveats and Recommendations\n" in bare
    assert f"{EU_LABEL}`yes`\n\n## Article 9" in _eu(["GDPR_ART_22"])


def test_a_framework_declared_twice_is_named_once_in_declared_order() -> None:
    """Declared order, not alphabetical: SR_26_2 sorts after NAIC_AIS and is named first."""

    card = render_model_card(
        intake=_intake(["SR_26_2", "NAIC_AIS", "SR_26_2"]),
        project_name="p",
        emitted_paths=frozenset({CARD}),
    )
    [line] = _line(card)
    assert line.count("SR_26_2 (") == 1
    assert line.index("SR_26_2 (") < line.index("NAIC_AIS (")


def test_a_name_the_map_does_not_know_is_not_named() -> None:
    hostile = "{{< env HOME >}}"
    card = render_model_card(
        intake=_intake([hostile, "NOT_A_FRAMEWORK", "ASOP_56"]),
        project_name="p",
        emitted_paths=frozenset(),
    )
    [line] = _line(card)
    assert line == f"{LINE_PREFIX}ASOP_56 (Three-Pillar Validation Plan)\n"


def test_every_governance_document_has_a_title_and_it_is_the_heading_it_prints() -> None:
    """The table covers all ten documents, not only the seven the map names, and each title is
    the first heading the generator prints for that path. A document added tomorrow fails here
    until it has a title."""

    files = _build("tier_1_critical", True, ALL_FIVE)
    written = {p for p in files if p.startswith("governance/") and p.endswith(".md")}
    assert written == set(TITLES)
    assert governance_templates._DOCUMENT_TITLES == TITLES
    for path, title in TITLES.items():
        first = files[path].splitlines()[0]
        assert first == f"# {title}" or (path == CARD and first.startswith(f"# {title} — ")), path
    mapped = {p for entry in governance_templates._FRAMEWORK_ARTIFACTS.values() for p in entry}
    assert mapped <= set(governance_templates._DOCUMENT_TITLES)


# --- (ii) the EU AI Act file says where it applies -----------------------------------------


def _eu(frameworks: list[str], tier: str = "tier_3_moderate") -> str:
    return _build(tier, True, frameworks)[EU_FILE]


def test_the_header_says_who_the_file_is_written_for_and_where_it_applies() -> None:
    header = _eu([]).split("\n\n")[1]
    assert header == (
        "> Written for every consumer-facing project (`affects_consumers=true` in the\n"
        "> intake governance block). It applies only if the model or its output is used\n"
        "> in the EU. Maps the model to EU AI Act Articles 9–15."
    )


@pytest.mark.parametrize(
    ("frameworks", "answer"),
    [
        ([], "no"),
        (["SR_26_2", "NAIC_AIS", "ASOP_56"], "no"),
        (["NOT_A_FRAMEWORK"], "no"),
        (["EU_AI_ACT_ART_9"], "yes"),
        (["GDPR_ART_22"], "yes"),
        (["SR_26_2", "GDPR_ART_22"], "yes"),
        (ALL_FIVE, "yes"),
    ],
)
@pytest.mark.parametrize("tier", TIERS)
def test_the_file_says_yes_or_no_to_whether_an_eu_framework_is_declared(
    tier: str, frameworks: list[str], answer: str
) -> None:
    text = _eu(frameworks, tier)
    assert text.count(EU_LABEL) == 1
    assert f"{EU_LABEL}`{answer}`\n" in text


def test_the_eu_line_follows_the_two_flags() -> None:
    lines = _eu(["GDPR_ART_22"]).splitlines()
    at = next(i for i, line in enumerate(lines) if line.startswith("- **Uses protected"))
    assert lines[at + 1] == f"{EU_LABEL}`yes`"


def test_the_names_in_the_label_are_the_two_frameworks_whose_entries_name_the_file() -> None:
    naming = sorted(
        fw for fw, entry in governance_templates._FRAMEWORK_ARTIFACTS.items() if EU_FILE in entry
    )
    assert naming == ["EU_AI_ACT_ART_9", "GDPR_ART_22"]


def test_the_file_echoes_no_declared_name() -> None:
    """The answer is derived: a declared name, a made-up one or a payload never reaches the file
    (``test_quarto_markup`` plants text in every string and expects this file to stay clean)."""

    text = _eu(["SR_26_2", "NAIC_AIS", "ZZ9ZZ", "{{< env HOME >}}"])
    for name in ("SR_26_2", "NAIC_AIS", "ZZ9ZZ", "{{<"):
        assert name not in text, name


@pytest.mark.parametrize(
    ("name", "entry"),
    [
        ("A_FUTURE_ONE", [EU_FILE]),
        ("A_FUTURE_TWO", ["governance/impact_assessment.md", EU_FILE]),
    ],
    ids=["names-it-alone", "names-it-second"],
)
def test_a_later_entry_that_names_the_file_counts_as_an_eu_framework(
    monkeypatch: pytest.MonkeyPatch, name: str, entry: list[str]
) -> None:
    """The answer and the label read the map, so an entry added tomorrow that names the file,
    first or not, is an EU framework without anyone editing the renderer."""

    monkeypatch.setitem(governance_templates._FRAMEWORK_ARTIFACTS, name, entry)
    label = f"- **EU framework declared (`{name}` or `EU_AI_ACT_ART_9` or `GDPR_ART_22`):** "
    assert f"{label}`yes`\n" in _eu([name])


def test_a_framework_entry_that_is_not_text_is_ignored_by_the_eu_file() -> None:
    """A hand-built report can hold anything in the list; the schema allows text only. The EU
    file did not read the list before Session 313, so a name the map cannot look up must not be a
    new way for it to raise. (The model card joins the list as it always did and raises on a
    non-text entry; that is not new and is not changed here.)"""

    intake = _intake([["x"], 3, None, "GDPR_ART_22"])  # type: ignore[list-item]
    eu = render_eu_ai_act_compliance(intake=intake, emitted_paths=frozenset())
    assert f"{EU_LABEL}`yes`\n" in eu
    intake["governance"]["regulatory_frameworks"] = [["x"], 3, None]
    eu = render_eu_ai_act_compliance(intake=intake, emitted_paths=frozenset())
    assert f"{EU_LABEL}`no`\n" in eu


@pytest.mark.parametrize("value", [5, True, 1.5, "GDPR_ART_22", {"GDPR_ART_22": 1}])
def test_a_list_that_is_not_a_list_is_read_as_none_by_the_eu_file(value: Any) -> None:
    """The old renderer never read the field, so a hand-built report with a number, a bare string
    or a mapping there rendered; it still renders, and says no EU framework is declared."""

    intake = _intake([])
    intake["governance"]["regulatory_frameworks"] = value
    eu = render_eu_ai_act_compliance(intake=intake, emitted_paths=frozenset())
    assert f"{EU_LABEL}`no`\n" in eu


@pytest.mark.parametrize("kind", [tuple, set, frozenset])
def test_a_tuple_or_a_set_of_names_is_read_like_a_list(kind: type) -> None:
    intake = _intake([])
    intake["governance"]["regulatory_frameworks"] = kind(["GDPR_ART_22"])
    eu = render_eu_ai_act_compliance(intake=intake, emitted_paths=frozenset())
    assert f"{EU_LABEL}`yes`\n" in eu


def test_a_missing_framework_list_is_none_for_both_documents() -> None:
    intake = _intake([])
    intake["governance"]["regulatory_frameworks"] = None
    card = render_model_card(intake=intake, project_name="p", emitted_paths=frozenset())
    assert _line(card) == []
    eu = render_eu_ai_act_compliance(intake=intake, emitted_paths=frozenset())
    assert f"{EU_LABEL}`no`\n" in eu
    del intake["governance"]["regulatory_frameworks"]
    assert _line(render_model_card(intake=intake, project_name="p", emitted_paths=set())) == []
    assert f"{EU_LABEL}`no`\n" in render_eu_ai_act_compliance(intake=intake, emitted_paths=set())


@pytest.mark.parametrize("name", ["sr_26_2", "SR_26_2 ", " SR_26_2", "Sr_26_2", "gdpr_art_22"])
def test_a_near_miss_spelling_is_not_a_framework(name: str) -> None:
    """The names are looked up exactly: a lowercase or padded name is one the map does not know,
    so it is named by neither document and answers no."""

    card = render_model_card(intake=_intake([name]), project_name="p", emitted_paths=frozenset())
    assert _line(card) == []
    eu = render_eu_ai_act_compliance(intake=_intake([name]), emitted_paths=frozenset())
    assert f"{EU_LABEL}`no`\n" in eu


@pytest.mark.parametrize("flag", [True, False, None])
def test_the_answer_depends_on_the_declared_frameworks_and_not_on_the_consumer_flag(
    flag: bool | None,
) -> None:
    """The file is written only for a consumer-facing project, but the answer is about the
    frameworks: a direct call with the flag false or absent still answers from the list."""

    intake = _intake(["GDPR_ART_22"])
    intake["governance"]["affects_consumers"] = flag
    eu = render_eu_ai_act_compliance(intake=intake, emitted_paths=frozenset())
    assert f"{EU_LABEL}`yes`\n" in eu


def test_a_direct_call_answers_from_the_intake_it_is_given() -> None:
    yes = render_eu_ai_act_compliance(intake=_intake(["EU_AI_ACT_ART_9"]), emitted_paths=set())
    no = render_eu_ai_act_compliance(intake=_intake(["SR_26_2"]), emitted_paths=set())
    assert f"{EU_LABEL}`yes`\n" in yes and f"{EU_LABEL}`no`\n" in no
