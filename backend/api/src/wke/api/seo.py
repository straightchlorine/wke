"""Title, description, canonical path and JSON-LD of a dossier page.

These rules are the Python copy of `frontend/app/src/lib/seo.ts`, `lede.ts`,
`proseSections.ts` and `slug.ts`: the page the server sends and the head the
client writes after it loads must agree. `tests/api/test_seo.py` and the client's
`seo.test.ts`, `lede.test.ts` and `slug.test.ts` pin the same examples, so a
change to one side without the other fails a test.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

from wke.core.citations import seed_pin
from wke.core.models import Dossier, RevisionPin, Section

SITE_NAME = "WKE"
DESCRIPTION_MAX = 155
LISTING_TITLE = "Dossiers"
LISTING_DESCRIPTION = (
    "Every dossier built in the last seven days, each pinned to the Wikipedia revision "
    "it was built from."
)

# A period after one of these does not end a sentence.
_ABBREVIATIONS = frozenset(
    "st mr mrs ms dr jr sr vs mt ca fl inc ltd co u.s e.g i.e approx".split()
)
_SENTENCE_END = re.compile(r"""[.!?]["')\]]*(?=\s+["'(]*[A-Z0-9]|\s*$)""")

# Characters a /t/{slug} path keeps as they are, besides the ones encodeURIComponent keeps.
_PATH_SAFE = "-_.!~*'()" + ",:;@$"


def slug_path(title: str) -> str:
    """Write the `/t/{slug}` path of a title the way the client's router does.

    Args:
        title: article title; only spaces change, to underscores, before percent-encoding.

    Returns:
        str: the path, such as "/t/Alan_Turing".
    """
    return "/t/" + quote(title.replace(" ", "_"), safe=_PATH_SAFE)


def clip_description(text: str, max_length: int = DESCRIPTION_MAX) -> str:
    """Shorten text to at most `max_length` characters, ending in "..." when it was cut.

    Args:
        text: the text; runs of whitespace become one space.
        max_length: the longest result.

    Returns:
        str: the text, cut at a word boundary when it is too long.
    """
    flat = re.sub(r"\s+", " ", text).strip()
    if len(flat) <= max_length:
        return flat

    room = flat[: max_length - 3]
    cut = room.rfind(" ")
    kept = room[:cut] if cut > 0 else room

    return re.sub(r"[\s,;:.\-]+$", "", kept) + "..."


def first_sentence(text: str) -> str | None:
    """Return the first sentence of a passage exactly as written.

    Args:
        text: the passage.

    Returns:
        str | None: the sentence, or None when the passage has no sentence end.
    """
    for match in _SENTENCE_END.finditer(text):
        before = re.split(r"\s+", text[: match.start()])[-1]
        word = re.sub(r"""^[("']+""", "", before).lower()
        is_initial = re.fullmatch(r"[a-z]", word, re.IGNORECASE) is not None
        if match[0].startswith(".") and (word in _ABBREVIATIONS or is_initial):
            continue

        return text[: match.end()].strip()

    return None


def depth(section: Section) -> int:
    """Return the nesting depth of a section: its heading path length, at least 1."""
    return max(1, len(section.heading_path))


def sections_with_prose(dossier: Dossier) -> list[Section]:
    """List the sections the page shows: those without prose are left out.

    A section with no prose stays when a section nested under it has prose, as the
    page keeps its heading as the parent.

    Args:
        dossier: the stored dossier.

    Returns:
        list[Section]: the sections to show, in article order.
    """
    sections = dossier.sections
    keep = [section.summary_state != "no_prose" for section in sections]
    for index, section in enumerate(sections):
        if keep[index]:
            continue

        for later in sections[index + 1 :]:
            if depth(later) <= depth(section):
                break
            if later.summary_state != "no_prose":
                keep[index] = True
                break

    return [section for section, kept in zip(sections, keep, strict=True) if kept]


def lead_sentence(dossier: Dossier) -> str | None:
    """Return the first sentence of the first shown section's first passage.

    Args:
        dossier: the stored dossier.

    Returns:
        str | None: the sentence, or None when there is none.
    """
    shown = sections_with_prose(dossier)
    if not shown or not shown[0].chunk_ids:
        return None

    chunk_id = shown[0].chunk_ids[0]
    chunk = next((c for c in dossier.chunks if c.id == chunk_id), None)
    return first_sentence(chunk.text) if chunk else None


def pin_or_none(dossier: Dossier) -> RevisionPin | None:
    """Return the seed pin, the first citation's pin, or None without citations."""
    return seed_pin(dossier) if dossier.citations else None


def dossier_description(dossier: Dossier) -> str:
    """Write the meta description of a dossier page.

    Args:
        dossier: the stored dossier.

    Returns:
        str: the Wikipedia short description, else the lead's first sentence, else a
        fixed line that names the pinned revision when there is one; at most
        DESCRIPTION_MAX characters.
    """
    short = (dossier.topic.description or "").strip()
    if short:
        return clip_description(short)

    lead = lead_sentence(dossier)
    if lead:
        return clip_description(lead)

    pin = pin_or_none(dossier)
    if pin is None:
        return "A Wikipedia topic as a dossier: cited, pinned to one revision."
    return f"Cited to Wikipedia revision {pin.rev_id}."


def _timestamp(pin: RevisionPin) -> str:
    """Write a pin's revision time as the API's JSON does, such as 2026-11-12T03:36:46Z."""
    value: Any = pin.model_dump(mode="json")["rev_timestamp"]
    return str(value)


def modified_time(dossier: Dossier) -> str | None:
    """Return the pinned revision's timestamp for article:modified_time.

    Args:
        dossier: the stored dossier.

    Returns:
        str | None: the timestamp in the API's JSON form, or None without citations.
    """
    pin = pin_or_none(dossier)
    return _timestamp(pin) if pin else None


def dossier_json_ld(
    dossier: Dossier, base_url: str, path: str, headline: str, description: str
) -> dict[str, Any]:
    """Build a dossier's JSON-LD: an Article on the pinned revision and a breadcrumb.

    Args:
        dossier: the stored dossier.
        base_url: the public scheme and host every URL is rooted at.
        path: the canonical path of the page.
        headline: the article headline, the topic title.
        description: the page's meta description.

    Returns:
        dict[str, Any]: the schema.org graph of Home, Dossiers and the title, with
        the Article first.
    """
    url = f"{base_url}{path}"
    pin = pin_or_none(dossier)
    pinned: dict[str, Any] = {}
    if pin is not None:
        stamp = _timestamp(pin)
        pinned = {
            "datePublished": stamp,
            "dateModified": stamp,
            "isBasedOn": str(pin.permalink),
        }

    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Article",
                "@id": f"{url}#article",
                "headline": headline,
                "description": description,
                "url": url,
                "mainEntityOfPage": url,
                "inLanguage": "en",
                "image": f"{base_url}/og.png",
                **pinned,
                "license": "https://creativecommons.org/licenses/by-sa/4.0/",
                "isAccessibleForFree": True,
                "publisher": {"@type": "Organization", "name": SITE_NAME, "url": f"{base_url}/"},
                "author": {"@type": "Organization", "name": "Wikipedia contributors"},
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{base_url}/"},
                    {
                        "@type": "ListItem",
                        "position": 2,
                        "name": "Dossiers",
                        "item": f"{base_url}/t/",
                    },
                    {"@type": "ListItem", "position": 3, "name": headline, "item": url},
                ],
            },
        ],
    }


def json_ld_text(data: dict[str, Any]) -> str:
    """Serialise JSON-LD so it is safe between <script> tags.

    Args:
        data: the JSON-LD document; its strings may come from Wikipedia.

    Returns:
        str: compact ASCII JSON in which "<", ">" and "&" are written as \\uXXXX escapes,
        so no text can close the script block. Every other non-ASCII character,
        U+2028 and U+2029 included, is already a \\uXXXX escape.
    """
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=True)
    for char in ("<", ">", "&"):
        text = text.replace(char, f"\\u{ord(char):04x}")

    return text
