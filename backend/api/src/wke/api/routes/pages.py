"""GET /t and GET /t/{slug}: the app shell with the page's own head and text."""

# Handlers are registered by the router decorator, never called by name; slowapi's
# limit() has no annotations.
# pyright: reportUnusedFunction=false, reportUnknownMemberType=false, reportUntypedFunctionDecorator=false

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from slowapi import Limiter

from wke.api.etag import body_etag, is_not_modified
from wke.api.pages import dossier_page, listing_page, unbuilt_page
from wke.api.ratelimit import GET_READS_RATE_LIMIT
from wke.api.shell import ShellSource, ShellUnavailable
from wke.core.errors import ApiException
from wke.services.dossiers import DossierService

# The page changes with every deploy (hashed asset names) and every build, so a cache
# must revalidate it each time; the ETag makes that cheap.
CACHE_CONTROL = "no-cache"
SHELL_RETRY_AFTER_SECONDS = 30

# Repeated from wke-web's nginx, so a page fetched from wke-api directly is protected too.
SHELL_HEADERS = {"X-Frame-Options": "DENY", "X-XSS-Protection": "0"}


def build_router(limiter: Limiter) -> APIRouter:
    """Build the router of GET /t and GET /t/{slug}.

    Args:
        limiter: the app's slowapi Limiter.

    Returns:
        APIRouter: with the routes registered, left out of the OpenAPI document because
        they answer HTML pages, not the API contract.
    """
    router = APIRouter()

    @router.api_route("/t", methods=["GET", "HEAD"], include_in_schema=False)
    @router.api_route("/t/{slug:path}", methods=["GET", "HEAD"], include_in_schema=False)
    @limiter.limit(GET_READS_RATE_LIMIT)
    async def page_route(request: Request, slug: str = "") -> Response:
        service: DossierService = request.app.state.service
        shell_source: ShellSource = request.app.state.shell
        try:
            shell = await shell_source.get()
        except ShellUnavailable as exc:
            raise ApiException(
                503,
                "upstream_unavailable",
                detail="The app page is unavailable.",
                retry_after=SHELL_RETRY_AFTER_SECONDS,
            ) from exc

        if slug == "":
            body = listing_page(shell, service.base_url)
        else:
            # Reads the stored dossier only: a title nobody built gets the plain shell.
            dossier = await service.get_stored_dossier_for_title(slug)
            body = (
                unbuilt_page(shell)
                if dossier is None
                else dossier_page(shell, dossier, service.base_url)
            )

        etag = body_etag(body, "utf-8")
        headers = {"ETag": etag, "Cache-Control": CACHE_CONTROL, **SHELL_HEADERS}
        if is_not_modified(etag, request.headers.get("if-none-match")):
            return Response(status_code=304, headers=headers)

        return Response(content=body, media_type="text/html", headers=headers)

    return router
