"""A stand-in for wke-web: the app shell it serves, over a mock transport."""

from __future__ import annotations

import httpx

# The shape of the built index.html: multi-line tags, the static Home head, a noscript block,
# and the empty root element.
SHELL_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
    <meta
      name="description"
      content="Shell description."
    />
    <meta property="og:type" content="website" />
    <meta property="og:site_name" content="WKE" />
    <meta property="og:title" content="WKE: Wikipedia Knowledge Explorer" />
    <meta
      property="og:description"
      content="Shell description."
    />
    <meta property="og:image" content="https://shell.example.test/og.png" />
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="WKE: Wikipedia Knowledge Explorer" />
    <meta name="twitter:description" content="Shell description." />
    <title>WKE: Wikipedia Knowledge Explorer</title>
    <script src="/theme-boot.js"></script>
    <script type="module" crossorigin src="/assets/index-abc123.js"></script>
  </head>
  <body>
    <noscript>
      <h1>WKE: Wikipedia Knowledge Explorer</h1>
      <p>This app needs JavaScript.</p>
    </noscript>
    <div id="root"></div>
  </body>
</html>
"""


def make_web_client(
    html: str = SHELL_HTML, status: int = 200, requests: list[str] | None = None
) -> httpx.AsyncClient:
    """Build an AsyncClient that answers like wke-web.

    Args:
        html: the body served for every path.
        status: the status code served.
        requests: when given, the paths asked for are appended to it.

    Returns:
        httpx.AsyncClient: backed by a MockTransport, with a wke-web base URL.
    """

    def handle(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request.url.path)
        return httpx.Response(status, text=html, headers={"content-type": "text/html"})

    return httpx.AsyncClient(transport=httpx.MockTransport(handle), base_url="http://wke-web.test")
