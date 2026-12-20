"""ETag computation and conditional-GET evaluation for dossier routes."""

from __future__ import annotations

import hashlib
import re
from typing import Literal

from wke.core.render.defaults import DEFAULT_INCLUDE_SUMMARIES

LATEST_CACHE_CONTROL = "public, max-age=60"
LIST_CACHE_CONTROL = "public, max-age=10"
IMMUTABLE_CACHE_CONTROL = "public, max-age=31536000, immutable"

BuildState = Literal["partial", "complete"]


def compute_etag(
    rev_id: int,
    pipeline_version: str,
    budget: int,
    fmt: Literal["json", "markdown"],
    build_state: BuildState = "complete",
    summaries_done: int = 0,
    summaries: bool = DEFAULT_INCLUDE_SUMMARIES,
    links: bool = False,
    parts_code: str = "pd",
    selection: Literal["relevance", "rating"] | None = None,
) -> str:
    """Build the ETag for a packed dossier response.

    Every input that changes the body is part of the tag: the build state and
    summary count (a dossier is updated in place while summaries arrive), the
    summaries and links flags, and the parts code. Two different bodies never
    share a tag.

    Args:
        rev_id: Pinned revision id.
        pipeline_version: Build pipeline version string.
        budget: Requested token budget (2000, 8000, or 32000).
        fmt: Response format, "json" or "markdown".
        build_state: Dossier build state, "partial" or "complete".
        summaries_done: Count of completed summaries; changes ETag mid-poll.
        summaries: Request's summaries query flag.
        links: Request's links query flag (Markdown with inline links).
        parts_code: the selected parts as a short code, such as "pd" or "pdms",
            optionally followed by "l" (lean response), "h" (subsection headings) and
            "t" (table repack).
        selection: whether passages were chosen by "relevance" (stored scores) or by
            "rating" (the rating model's scores); None while rating is off.

    Returns:
        str: the quoted ETag, shaped
        "{rev_id}-{pv}-{budget}-{fmt}-{state}-{done}-{s0|s1}-{l0|l1}-{parts_code}",
        plus "-r0" (relevance) or "-r1" (rating) when selection is not None.
    """
    summaries_flag = "s1" if summaries else "s0"
    links_flag = "l1" if links else "l0"
    selection_part = "" if selection is None else f"-r{int(selection == 'rating')}"
    return (
        f'"{rev_id}-{pipeline_version}-{budget}-{fmt}-'
        f'{build_state}-{summaries_done}-{summaries_flag}-{links_flag}-{parts_code}{selection_part}"'
    )


# The parts code at the end of a tag, before any "-r0"/"-r1": "p", one letter per part,
# "l" if the response was lean (no Key facts), "h" if it has subsection headings, "t" if
# tables and lists may have been given room.
_PARTS_CODE = re.compile(r"p[dms]*(?P<lean>l)?h?t?")
_SELECTION_SUFFIX = re.compile(r"-r[01]$")


def etag_is_lean(etag: str) -> bool:
    """Tell from a dossier ETag whether the body was built without the Key facts.

    Args:
        etag: the ETag of a dossier response, as compute_etag wrote it.

    Returns:
        bool: True when the parts code carries the "l" letter.
    """
    tag = _SELECTION_SUFFIX.sub("", etag.strip().removeprefix("W/").strip('"'))
    match = _PARTS_CODE.fullmatch(tag.rsplit("-", 1)[-1])
    return bool(match and match["lean"])


def is_not_modified(etag: str, if_none_match: str | None) -> bool:
    """Evaluate an If-None-Match header against a computed ETag.

    Args:
        etag: The freshly computed ETag for this response.
        if_none_match: The raw If-None-Match request header value, if any.

    Returns:
        bool: True if the response should be a 304 Not Modified.
    """
    if not if_none_match:
        return False
    # Weak comparison: a proxy that compresses the body (Cloudflare does) sends W/"tag" back.
    candidates = {value.strip().removeprefix("W/") for value in if_none_match.split(",")}
    return "*" in candidates or etag.removeprefix("W/") in candidates


def cache_control_for(route: Literal["latest", "revision"]) -> str:
    """Pick the Cache-Control value for a dossier route.

    Args:
        route: "latest" for GET /dossiers/{page_id}, "revision" for the
            immutable GET /dossiers/{page_id}/rev/{rev_id} route.

    Returns:
        str: the Cache-Control header value for that route.
    """
    return LATEST_CACHE_CONTROL if route == "latest" else IMMUTABLE_CACHE_CONTROL


def body_etag(body: str, encoding: str) -> str:
    """Build a strong ETag from the hash of a response body.

    Args:
        body: the response text.
        encoding: the codec the body is served in.

    Returns:
        str: the quoted entity tag.
    """
    return '"' + hashlib.sha256(body.encode(encoding)).hexdigest()[:32] + '"'
