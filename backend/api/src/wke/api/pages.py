"""The app shell with a page's own head and text, for GET /t/{slug} and GET /t/.

The shell is the single-page app's index.html. A crawler that runs no script, and a
search engine's first pass, read only the HTML they are sent, so the dossier's title,
description, canonical link, share tags and JSON-LD are written into the head here, and
its text into the root element. React replaces that text when the app starts.

A title with no stored dossier gets the shell's generic head with noindex, and the
listing gets its own head. Every value written into the HTML is escaped, and the JSON-LD
cannot end its script block.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from wke.api.seo import (
    LISTING_DESCRIPTION,
    LISTING_TITLE,
    SITE_NAME,
    depth,
    dossier_description,
    dossier_json_ld,
    json_ld_text,
    modified_time,
    pin_or_none,
    sections_with_prose,
    slug_path,
)
from wke.api.shell import ROOT_MARKER
from wke.core.models import Chunk, Dossier, Section

# The prose put in the root element: passages are added until MIN_WORDS words of text
# are in, and the last one is cut to the words left within MAX_WORDS. Headings do not count.
MIN_WORDS = 250
MAX_WORDS = 400

# A tag, allowing ">" inside a quoted attribute value.
_META = re.compile(r"""<meta\b(?:"[^"]*"|'[^']*'|[^>"'])*>""", re.IGNORECASE)
_LINK = re.compile(r"""<link\b(?:"[^"]*"|'[^']*'|[^>"'])*>""", re.IGNORECASE)
_KEY = re.compile(r"""\b(name|property)\s*=\s*["']([^"']*)["']""", re.IGNORECASE)
_CANONICAL = re.compile(r"""\brel\s*=\s*["']canonical["']""", re.IGNORECASE)
_TITLE = re.compile(r"<title\b[^>]*>.*?</title>", re.IGNORECASE | re.DOTALL)
_LD_PAGE = re.compile(
    r"""<script\b[^>]*\bid=["']ld-page["'][^>]*>.*?</script>""", re.IGNORECASE | re.DOTALL
)
_NOSCRIPT_H1 = re.compile(r"(<noscript>.*?)<h1>(.*?)</h1>", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class PageHead:
    """What a page writes into the shell's head; fields left None keep the shell's own.

    Attributes:
        robots: the robots directive.
        title: the full title, site suffix included.
        description: the meta and share description.
        canonical: the absolute canonical URL, also written as og:url; None for a page
            that must not name one.
        og_type: "website" or "article".
        modified: the article:modified_time value, for an article.
        json_ld: the page's JSON-LD, already safe for a script block.
    """

    robots: str
    title: str | None = None
    description: str | None = None
    canonical: str | None = None
    og_type: str | None = None
    modified: str | None = None
    json_ld: str | None = None


def _attr(value: str) -> str:
    """Escape a value for a double-quoted attribute or for text."""
    return html.escape(value, quote=True)


def _meta(attr: str, key: str, value: str) -> str:
    return f'<meta {attr}="{key}" content="{_attr(value)}" />'


def _head_tags(head: PageHead) -> str:
    """Write the head's new tags, one per line.

    Args:
        head: the page's head values.

    Returns:
        str: the tags, every value escaped, the JSON-LD script last.
    """
    tags: list[str] = []
    if head.title is not None:
        tags.append(f"<title>{_attr(head.title)}</title>")
    if head.description is not None:
        tags.append(_meta("name", "description", head.description))
    tags.append(_meta("name", "robots", head.robots))

    if head.canonical is not None:
        tags.append(f'<link rel="canonical" href="{_attr(head.canonical)}" />')
    if head.og_type is not None:
        tags.append(_meta("property", "og:type", head.og_type))
        tags.append(_meta("property", "og:locale", "en_US"))

    if head.title is not None:
        tags.append(_meta("property", "og:title", head.title))
        tags.append(_meta("name", "twitter:title", head.title))
    if head.description is not None:
        tags.append(_meta("property", "og:description", head.description))
        tags.append(_meta("name", "twitter:description", head.description))

    if head.canonical is not None:
        tags.append(_meta("property", "og:url", head.canonical))
    if head.modified is not None:
        tags.append(_meta("property", "article:modified_time", head.modified))

    if head.json_ld is not None:
        tags.append(f'<script type="application/ld+json" id="ld-page">{head.json_ld}</script>')

    return "\n    ".join(tags)


def _owned_tags(head: PageHead) -> tuple[set[str], set[str]]:
    """Name the meta tags a page's head replaces.

    Args:
        head: the page's head values.

    Returns:
        tuple[set[str], set[str]]: the `name` values and the `property` values. A tag
        the page does not set keeps the shell's copy, except the ones that must never
        carry over: robots, og:url and article:modified_time.
    """
    names = {"robots"}
    properties = {"og:url", "article:modified_time"}

    if head.title is not None:
        names.add("twitter:title")
        properties.add("og:title")
    if head.description is not None:
        names.update({"description", "twitter:description"})
        properties.add("og:description")
    if head.og_type is not None:
        properties.update({"og:type", "og:locale"})

    return names, properties


def _without_owned_tags(head_html: str, head: PageHead) -> str:
    """Remove the shell's copies of the tags the page writes.

    Args:
        head_html: the shell up to its closing head tag.
        head: the page's head values.

    Returns:
        str: the same HTML without the title (when the page sets one), the canonical
        link, an earlier page JSON-LD and the meta tags the page replaces.
    """
    names, properties = _owned_tags(head)

    def drop_meta(match: re.Match[str]) -> str:
        key = _KEY.search(match[0])
        if key is None:
            return match[0]
        owned = names if key[1].lower() == "name" else properties
        return "" if key[2] in owned else match[0]

    def drop_canonical(match: re.Match[str]) -> str:
        return "" if _CANONICAL.search(match[0]) else match[0]

    cleaned = _META.sub(drop_meta, head_html)
    cleaned = _LINK.sub(drop_canonical, cleaned)
    cleaned = _LD_PAGE.sub("", cleaned)

    if head.title is not None:
        cleaned = _TITLE.sub("", cleaned)

    return cleaned


def render_page(shell: str, head: PageHead, body_html: str = "") -> str:
    """Write a page's head and text into the app shell.

    Args:
        shell: the HTML of index.html, with its empty root element.
        head: the page's head values.
        body_html: markup for the root element; already escaped.

    Returns:
        str: the shell with its head tags replaced and the root element filled. The
        noscript heading of the shell becomes a paragraph when the root carries one.
    """
    end = shell.index("</head>")
    head_html = _without_owned_tags(shell[:end], head)
    rest = shell[end:]

    if body_html:
        rest = _NOSCRIPT_H1.sub(r"\1<p><strong>\2</strong></p>", rest, count=1)
        rest = rest.replace(ROOT_MARKER, f'<div id="root">{body_html}</div>', 1)

    return f"{head_html.rstrip()}\n    {_head_tags(head)}\n  {rest}"


def unbuilt_page(shell: str) -> str:
    """Write the page for a title with no stored dossier: the generic shell, not indexed.

    Args:
        shell: the HTML of index.html.

    Returns:
        str: the shell with a noindex robots tag and no canonical link.
    """
    return render_page(shell, PageHead(robots="noindex,follow"))


def listing_page(shell: str, base_url: str) -> str:
    """Write the dossiers listing page's head.

    Args:
        shell: the HTML of index.html.
        base_url: the public scheme and host.

    Returns:
        str: the shell with the listing's title, description and canonical link.
    """
    url = f"{base_url}/t/"
    head = PageHead(
        robots="index,follow",
        title=f"{LISTING_TITLE} - {SITE_NAME}",
        description=LISTING_DESCRIPTION,
        canonical=url,
        og_type="website",
    )
    return render_page(shell, head)


def _clip_words(text: str, limit: int) -> str:
    """Cut text to at most `limit` words, ending in "..." when it was cut."""
    words = text.split()
    if len(words) <= limit:
        return " ".join(words)
    return " ".join(words[:limit]).rstrip(",;:.-") + "..."


def _heading(section: Section) -> str:
    """Write a section's heading: h2 at depth 1, one level lower per depth, up to h6."""
    tag = f"h{min(depth(section) + 1, 6)}"
    return f"<{tag}>{_attr(section.label)}</{tag}>"


def _passages(section: Section, chunks: dict[str, Chunk]) -> list[str]:
    """List the prose passages of a section, in order."""
    found = (chunks.get(chunk_id) for chunk_id in section.chunk_ids)
    return [chunk.text for chunk in found if chunk and chunk.kind == "prose" and chunk.text]


def dossier_text_html(dossier: Dossier) -> str:
    """Write a dossier's visible text as plain semantic HTML.

    The title is the one h1. The Wikipedia short description follows, then the sections
    that have prose, each under its heading, until MIN_WORDS is in; the last passage is
    clipped to the words left within MAX_WORDS. A heading is written only once a passage
    follows it, so a parent heading stays above its subsections and none ends the text.
    Model-written summaries are left out, so the passages are Wikipedia text.

    Args:
        dossier: the stored dossier.

    Returns:
        str: the escaped markup for the root element, with no script or style; empty
        when the dossier has no pinned revision to credit the text to.
    """
    pin = pin_or_none(dossier)
    if pin is None:
        return ""

    blocks = [f"<h1>{_attr(dossier.topic.title)}</h1>"]
    words = 0
    description = (dossier.topic.description or "").strip()
    if description:
        blocks.append(f"<p>{_attr(description)}</p>")
        words += len(description.split())

    chunks = {chunk.id: chunk for chunk in dossier.chunks}
    # Headings not yet written, with their depth; one at the same depth or deeper had no
    # passage and is dropped when the next section starts.
    pending: list[tuple[int, str]] = []

    for section in sections_with_prose(dossier):
        if words >= MIN_WORDS:
            break

        level = depth(section)
        pending = [heading for heading in pending if heading[0] < level]

        # The lead's label is the article title, already the h1.
        if section.label_source != "article_title":
            pending.append((level, _heading(section)))

        for passage in _passages(section, chunks):
            if words >= MIN_WORDS:
                break

            blocks.extend(markup for _, markup in pending)
            pending = []

            clipped = _clip_words(passage, MAX_WORDS - words)
            blocks.append(f"<p>{_attr(clipped)}</p>")
            words += len(clipped.split())

    permalink = _attr(str(pin.permalink))
    blocks.append(
        f"<p>Text from Wikipedia, revision {pin.rev_id}, under CC BY-SA 4.0. "
        f'<a href="{permalink}">Source revision</a></p>'
    )
    blocks.append('<nav><a href="/">Home</a> <a href="/t/">Dossiers</a></nav>')
    return "<article>" + "".join(blocks) + "</article>"


def dossier_page(shell: str, dossier: Dossier, base_url: str) -> str:
    """Write the page of a stored dossier: its head, JSON-LD and text in the shell.

    Args:
        shell: the HTML of index.html.
        dossier: the stored dossier.
        base_url: the public scheme and host; the canonical link is rooted here.

    Returns:
        str: the indexable page. The canonical path comes from the dossier's own
        title, never from the requested slug.
    """
    title = dossier.topic.title
    path = slug_path(title)
    description = dossier_description(dossier)

    head = PageHead(
        robots="index,follow",
        title=f"{title} - {SITE_NAME}",
        description=description,
        canonical=f"{base_url}{path}",
        og_type="article",
        modified=modified_time(dossier),
        json_ld=json_ld_text(dossier_json_ld(dossier, base_url, path, title, description)),
    )

    return render_page(shell, head, dossier_text_html(dossier))
