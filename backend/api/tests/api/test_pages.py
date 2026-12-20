"""The app shell with a dossier's head and text written in: escaping, replacement, text size."""

from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser

from tests.factories.dossier import FACTORY_TITLE, make_fixture_dossier
from tests.support.web import SHELL_HTML
from wke.api.pages import (
    MAX_WORDS,
    MIN_WORDS,
    dossier_page,
    dossier_text_html,
    listing_page,
    unbuilt_page,
)
from wke.core.models import Chunk, Dossier, Section

BASE = "https://pages.example.test"
FIXTURE = make_fixture_dossier()
HOSTILE_TITLE = "</title><script>alert(1)</script>"
QUOTED_DESCRIPTION = "He said \"hi\" & 'bye' <b>now</b>"


class Page(HTMLParser):
    """Collect what a browser would make of a page: tags, scripts and the root's text."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.titles: list[str] = []
        self.metas: list[dict[str, str | None]] = []
        self.links: list[dict[str, str | None]] = []
        self.scripts: list[dict[str, str | None]] = []
        self.script_text: list[str] = []
        self.h1: list[str] = []
        self.root_text: list[str] = []
        self.noscript_h1 = 0
        self._stack: list[str] = []
        self._in_root = 0
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "meta":
            self.metas.append(values)
        elif tag == "link":
            self.links.append(values)
        elif tag == "script":
            self.scripts.append(values)
        elif tag == "div" and values.get("id") == "root":
            self._in_root = 1
        elif tag == "div" and self._in_root:
            self._in_root += 1

        if tag == "h1" and "noscript" in self._stack:
            self.noscript_h1 += 1
        if tag not in ("meta", "link", "br", "img"):
            self._stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == "div" and self._in_root:
            self._in_root -= 1
        if tag in self._stack:
            while self._stack.pop() != tag:
                pass

    def handle_data(self, data: str) -> None:
        current = self._stack[-1] if self._stack else ""
        if current == "title":
            self.titles.append(data)
        elif current == "script":
            self.script_text.append(data)
        elif current == "h1" and self._in_root:
            self.h1.append(data)

        if self._in_root and current != "script":
            self.root_text.append(data)

    def meta(self, key: str) -> list[str | None]:
        return [
            m.get("content") for m in self.metas if m.get("name") == key or m.get("property") == key
        ]

    @property
    def root_words(self) -> int:
        return len(" ".join(self.root_text).split())


def with_title(title: str, description: str | None = None) -> Dossier:
    topic = FIXTURE.topic.model_copy(update={"title": title, "description": description})
    return FIXTURE.model_copy(update={"topic": topic})


def long_dossier(chunk_words: int, chunk_count: int) -> Dossier:
    text = " ".join(f"w{i}" for i in range(chunk_words))
    chunks = [
        Chunk(
            id=f"x:{i}",
            citation_id="c1",
            heading_path=[],
            order=i,
            text=text,
            est_tokens=chunk_words,
            relevance=0.5,
        )
        for i in range(chunk_count)
    ]

    section = FIXTURE.sections[0].model_copy(update={"chunk_ids": [c.id for c in chunks]})
    return FIXTURE.model_copy(update={"sections": [section], "chunks": chunks})


def test_the_dossier_head_replaces_the_shells_and_keeps_the_rest() -> None:
    page = Page(dossier_page(SHELL_HTML, with_title("Ada Lovelace", "Mathematician"), BASE))

    assert page.titles == ["Ada Lovelace - WKE"]
    assert page.meta("description") == ["Mathematician"]
    assert page.meta("og:description") == ["Mathematician"]
    assert page.meta("twitter:description") == ["Mathematician"]
    assert page.meta("og:title") == ["Ada Lovelace - WKE"]
    assert page.meta("twitter:title") == ["Ada Lovelace - WKE"]
    assert page.meta("og:type") == ["article"]
    assert page.meta("robots") == ["index,follow"]
    assert page.meta("og:url") == [f"{BASE}/t/Ada_Lovelace"]
    assert page.meta("article:modified_time") == ["2026-09-20T12:00:00Z"]

    canonicals = [link["href"] for link in page.links if link.get("rel") == "canonical"]
    assert canonicals == [f"{BASE}/t/Ada_Lovelace"]

    assert page.meta("og:image") == ["https://shell.example.test/og.png"]
    assert page.meta("twitter:card") == ["summary_large_image"]
    assert any(s.get("src") == "/assets/index-abc123.js" for s in page.scripts)


def test_the_json_ld_is_one_parsable_article_and_breadcrumb() -> None:
    page = Page(dossier_page(SHELL_HTML, with_title("Ada Lovelace", "Mathematician"), BASE))

    scripts = [s for s in page.scripts if s.get("type") == "application/ld+json"]
    assert len(scripts) == 1 and scripts[0]["id"] == "ld-page"
    ld = json.loads("".join(page.script_text))
    assert [node["@type"] for node in ld["@graph"]] == ["Article", "BreadcrumbList"]
    assert ld["@graph"][0]["url"] == f"{BASE}/t/Ada_Lovelace"


def test_a_hostile_title_cannot_break_out_of_the_head_or_the_text() -> None:
    out = dossier_page(SHELL_HTML, with_title(HOSTILE_TITLE, QUOTED_DESCRIPTION), BASE)
    page = Page(out)

    assert "<script>alert(1)" not in out
    assert "alert(1)</script>" not in out
    assert page.titles == [f"{HOSTILE_TITLE} - WKE"]
    assert page.meta("og:title") == [f"{HOSTILE_TITLE} - WKE"]
    assert page.meta("description") == [QUOTED_DESCRIPTION]
    assert page.meta("twitter:description") == [QUOTED_DESCRIPTION]
    assert page.h1 == [HOSTILE_TITLE]

    ld = json.loads("".join(page.script_text))
    assert ld["@graph"][0]["headline"] == HOSTILE_TITLE
    assert ld["@graph"][0]["description"] == QUOTED_DESCRIPTION
    assert all("alert" not in (s.get("src") or "") for s in page.scripts)


def test_hostile_passage_text_and_headings_are_escaped_in_the_root() -> None:
    hostile = "<img src=x onerror=alert(1)> & </article><script>alert(2)</script>"
    chunks = [c.model_copy(update={"text": hostile}) for c in FIXTURE.chunks]
    sections = [s.model_copy(update={"label": hostile}) for s in FIXTURE.sections]
    d = FIXTURE.model_copy(update={"chunks": chunks, "sections": sections})

    out = dossier_page(SHELL_HTML, d, BASE)

    assert "<img" not in out and "<script>alert" not in out
    assert "&lt;img src=x onerror=alert(1)&gt; &amp; &lt;/article&gt;" in out


def test_the_root_holds_one_h1_and_the_noscript_heading_is_demoted() -> None:
    page = Page(dossier_page(SHELL_HTML, FIXTURE, BASE))

    assert page.h1 == [FACTORY_TITLE]
    assert page.noscript_h1 == 0
    assert "<strong>WKE: Wikipedia Knowledge Explorer</strong>" in dossier_page(
        SHELL_HTML, FIXTURE, BASE
    )


def test_the_text_has_the_headings_and_passages_but_no_model_summary() -> None:
    text = dossier_text_html(FIXTURE)

    assert "<h2>Early life, family, and profession</h2>" in text
    assert "Nazareth" in text
    assert "Jesus grew up in Nazareth in Galilee with his family" not in text
    assert "Born: c. 6 to 4 BC" not in text
    assert "Ministry settings" not in text
    assert "<script" not in text and "<style" not in text


def passage_words(text: str) -> int:
    """Count the words of the passages in the root, without the title and licence lines."""
    paragraphs = re.findall(r"<p>(.*?)</p>", text)
    return sum(len(p.split()) for p in paragraphs if not p.startswith("Text from Wikipedia"))


def test_the_text_stops_at_the_minimum_and_clips_the_last_passage_to_the_maximum() -> None:
    enough = dossier_text_html(long_dossier(60, 30))
    one_huge_passage = dossier_text_html(long_dossier(5000, 2))

    assert MIN_WORDS <= passage_words(enough) < MIN_WORDS + 60
    assert passage_words(one_huge_passage) == MAX_WORDS
    assert one_huge_passage.count("<p>w0 ") == 1
    assert "...</p>" in one_huge_passage


def test_the_text_credits_the_pinned_revision_and_links_to_it() -> None:
    text = dossier_text_html(FIXTURE)
    pin = FIXTURE.citations[0].pin

    assert f"revision {pin.rev_id}, under CC BY-SA 4.0" in text
    assert f'<a href="{html.escape(str(pin.permalink))}">Source revision</a>' in text
    assert "oldid=" in str(pin.permalink)


def test_a_dossier_without_citations_gets_its_head_but_no_uncredited_text() -> None:
    bare = FIXTURE.model_copy(update={"citations": []})
    out = dossier_page(SHELL_HTML, bare, BASE)
    page = Page(out)

    assert dossier_text_html(bare) == ""
    assert page.root_words == 0
    assert page.meta("article:modified_time") == []
    assert "isBasedOn" not in out


def section(label: str, path: list[str], chunk_ids: list[str], **update: object) -> Section:
    base = FIXTURE.sections[1]
    state = "done" if chunk_ids else "no_prose"
    fields = {"id": label, "label": label, "heading_path": path, "chunk_ids": chunk_ids}
    return base.model_copy(update={**fields, "summary_state": state, **update})


def outline(sections: list[Section], chunk_words: int = 10) -> list[str]:
    """Render sections over one shared passage and list the headings and passages in order."""
    chunk = long_dossier(chunk_words, 1).chunks[0]
    d = with_title(FACTORY_TITLE).model_copy(update={"sections": sections, "chunks": [chunk]})
    return re.findall(r"<(h[1-6]|p)>([^<]*)</", dossier_text_html(d))


def test_a_parent_heading_without_prose_stays_above_its_subsection() -> None:
    found = outline(
        [
            section("History", ["History"], ["x:0"]),
            section("Works", ["Works"], []),
            section("Novels", ["Works", "Novels"], ["x:0"]),
        ]
    )
    tags = [(tag, text) for tag, text in found if tag != "p"]

    assert tags[1:] == [("h2", "History"), ("h2", "Works"), ("h3", "Novels")]


def test_a_structural_section_gets_its_own_heading_and_depth_is_capped_at_h6() -> None:
    found = outline(
        [
            section("Overview", [], ["x:0"], label_source="structural"),
            section("Deep", ["a", "b", "c", "d", "e", "f"], ["x:0"]),
        ]
    )

    assert ("h2", "Overview") in found
    assert ("h6", "Deep") in found


def test_no_heading_is_left_without_a_passage_under_it() -> None:
    found = outline(
        [
            section("Long", ["Long"], ["x:0"]),
            section("Empty", ["Empty"], ["missing"]),
            section("A heading of several words", ["Next"], ["x:0"]),
        ],
        chunk_words=MIN_WORDS - 2,
    )

    assert found[-1][0] == "p"
    assert ("h2", "Empty") not in found


def test_an_unbuilt_page_is_the_generic_shell_with_noindex_and_no_canonical() -> None:
    page = Page(unbuilt_page(SHELL_HTML))

    assert page.meta("robots") == ["noindex,follow"]
    assert [link for link in page.links if link.get("rel") == "canonical"] == []
    assert page.meta("og:url") == []
    assert page.titles == ["WKE: Wikipedia Knowledge Explorer"]
    assert page.meta("description") == ["Shell description."]
    assert page.root_words == 0
    assert page.noscript_h1 == 1


def test_the_listing_page_has_its_own_head_and_an_empty_root() -> None:
    page = Page(listing_page(SHELL_HTML, BASE))

    assert page.titles == ["Dossiers - WKE"]
    assert page.meta("description")[0] and "last seven days" in (page.meta("description")[0] or "")
    assert page.meta("robots") == ["index,follow"]
    assert page.meta("og:url") == [f"{BASE}/t/"]
    assert page.meta("og:type") == ["website"]
    assert page.root_words == 0
    assert not any(s.get("type") == "application/ld+json" for s in page.scripts)
