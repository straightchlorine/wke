"""The dossier page's title, description, JSON-LD and canonical path.

The examples are the ones frontend/app/src/lib/seo.test.ts, lede.test.ts and slug.test.ts
pin for the client's copy of the same rules. Change one side and its twin, or a test fails.
"""

from __future__ import annotations

import json

import pytest

from tests.factories.dossier import make_fixture_dossier
from wke.api.seo import (
    clip_description,
    dossier_description,
    dossier_json_ld,
    first_sentence,
    json_ld_text,
    lead_sentence,
    modified_time,
    sections_with_prose,
    slug_path,
)
from wke.core.models import Dossier

BASE = "https://seo.example.test"
FIXTURE = make_fixture_dossier()


def dossier(description: str | None, lead: str, rev: int = 42) -> Dossier:
    """Copy the fixture dossier with a short description, a lead text and one seed pin."""
    seed = FIXTURE.citations[0]
    lead_chunk_id = FIXTURE.sections[0].chunk_ids[0]
    return FIXTURE.model_copy(
        update={
            "topic": FIXTURE.topic.model_copy(update={"description": description}),
            "citations": [
                seed.model_copy(update={"pin": seed.pin.model_copy(update={"rev_id": rev})})
            ],
            "chunks": [
                c.model_copy(update={"text": lead}) if c.id == lead_chunk_id else c
                for c in FIXTURE.chunks
            ],
        }
    )


def test_clip_description_leaves_a_short_text_alone() -> None:
    assert clip_description("A short one.") == "A short one."


def test_clip_description_cuts_on_a_word_boundary_within_the_limit() -> None:
    clipped = clip_description("word " * 60)

    assert len(clipped) <= 155
    assert clipped.endswith("word...")


def test_description_prefers_the_wikipedia_short_description() -> None:
    assert (
        dossier_description(dossier("English mathematician", "Lead sentence. More."))
        == "English mathematician"
    )


def test_description_falls_back_to_the_first_lead_sentence() -> None:
    assert dossier_description(dossier(None, "Lead sentence. More.")) == "Lead sentence."


def test_description_falls_back_to_the_pinned_revision() -> None:
    assert (
        dossier_description(dossier(None, "no sentence end here"))
        == "Cited to Wikipedia revision 42."
    )


def test_description_uses_the_first_citation_when_none_is_the_seed() -> None:
    d = dossier(None, "no sentence end here", 77)
    first = d.citations[0]
    d = d.model_copy(update={"citations": [first.model_copy(update={"role": "related"})]})

    assert dossier_description(d) == "Cited to Wikipedia revision 77."


def test_description_names_no_revision_for_a_dossier_without_citations() -> None:
    d = dossier(None, "no sentence end here").model_copy(update={"citations": []})

    assert (
        dossier_description(d) == "A Wikipedia topic as a dossier: cited, pinned to one revision."
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Alan Turing (1912 - 1954) was a mathematician. He worked at Bletchley Park.",
            "Alan Turing (1912 - 1954) was a mathematician.",
        ),
        (
            "Dr. Smith moved to St. Louis with J. R. Ewing. Later he left.",
            "Dr. Smith moved to St. Louis with J. R. Ewing.",
        ),
        ("He was born c. 1500 in Rome. He died young.", "He was born c. 1500 in Rome."),
        (
            "Smith vs. Jones was filed in 1893. It ended.",
            "Smith vs. Jones was filed in 1893.",
        ),
        ("The U.S. Army grew. It shrank.", "The U.S. Army grew."),
        ("Some states, e.g. Ohio, agreed. Others did not.", "Some states, e.g. Ohio, agreed."),
        ("Acme Inc. Smith sued it. It lost.", "Acme Inc. Smith sued it."),
        (
            "She was born on July 19, 1860, in Fall River. She died in 1927.",
            "She was born on July 19, 1860, in Fall River.",
        ),
        ('He said "no." Then he left.', 'He said "no."'),
        ("A single sentence.", "A single sentence."),
        ("no end here", None),
    ],
)
def test_first_sentence_matches_the_client(text: str, expected: str | None) -> None:
    assert first_sentence(text) == expected


def test_lead_sentence_skips_a_first_section_without_prose() -> None:
    sections = list(FIXTURE.sections)
    sections[0] = sections[0].model_copy(update={"summary_state": "no_prose"})
    d = FIXTURE.model_copy(update={"sections": sections})

    assert lead_sentence(d) == first_sentence(FIXTURE.chunks[2].text)


def test_a_no_prose_section_stays_when_a_nested_section_has_prose() -> None:
    sections = list(FIXTURE.sections)
    sections[1] = sections[1].model_copy(update={"summary_state": "no_prose"})
    sections[2] = sections[2].model_copy(
        update={"heading_path": ["Early life, family, and profession", "Public ministry"]}
    )
    d = FIXTURE.model_copy(update={"sections": sections})

    assert [s.id for s in sections_with_prose(d)] == ["s0", "s1", "s2", "s3"]

    sections[3] = sections[3].model_copy(update={"summary_state": "no_prose"})
    sections[2] = sections[2].model_copy(update={"summary_state": "no_prose"})
    d = FIXTURE.model_copy(update={"sections": sections})

    assert [s.id for s in sections_with_prose(d)] == ["s0"]


@pytest.mark.parametrize(
    ("title", "path"),
    [
        ("Mary, mother of Jesus", "/t/Mary,_mother_of_Jesus"),
        ("AC/DC", "/t/AC%2FDC"),
        ("What? Me worry", "/t/What%3F_Me_worry"),
        ("Godel's theorems", "/t/Godel's_theorems"),
        ("Alan Turing", "/t/Alan_Turing"),
    ],
)
def test_slug_path_matches_the_clients_router(title: str, path: str) -> None:
    assert slug_path(title) == path


def test_json_ld_is_an_article_on_the_pinned_revision_and_a_three_step_breadcrumb() -> None:
    d = dossier("Short", "Lead.", 42)

    ld = dossier_json_ld(d, BASE, "/t/ada", "Ada", "Short")

    article, breadcrumb = ld["@graph"]
    assert article["@type"] == "Article"
    assert article["url"] == f"{BASE}/t/ada"
    assert article["isBasedOn"] == str(d.citations[0].pin.permalink)
    assert article["datePublished"] == article["dateModified"] == "2026-09-20T12:00:00Z"
    assert article["image"] == f"{BASE}/og.png"

    assert breadcrumb["@type"] == "BreadcrumbList"
    assert [item["name"] for item in breadcrumb["itemListElement"]] == ["Home", "Dossiers", "Ada"]


def test_modified_time_is_the_pinned_revision_time_as_the_api_writes_it() -> None:
    assert modified_time(FIXTURE) == "2026-09-20T12:00:00Z"
    assert modified_time(FIXTURE.model_copy(update={"citations": []})) is None


def test_json_ld_text_is_valid_json_that_cannot_end_its_script_block() -> None:
    hostile = '</script><script>alert(1)</script> & "quoted" \u2028\u2029'

    text = json_ld_text({"headline": hostile})

    assert "<" not in text and ">" not in text and "&" not in text
    assert "\u2028" not in text and "\u2029" not in text
    assert json.loads(text) == {"headline": hostile}
