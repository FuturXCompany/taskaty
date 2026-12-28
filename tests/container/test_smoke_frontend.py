"""The compiled frontend bundle is served by the running image.

The API process serves the React single-page app from the same origin as the API, with
an ``index.html`` fallback so client-side routes survive a page reload. These checks
prove the bundle really is in the image and not only the API.
"""

from __future__ import annotations

import re

from smoke_support import CRITERION_FRONTEND, api, expect

ASSET_PATTERN = re.compile(r'src="(/assets/[^"]+)"')


def test_the_single_page_app_shell_is_served(smoke_client):
    shell = api(smoke_client, "GET", "/", criterion=CRITERION_FRONTEND, status=200)
    expect(
        shell.headers["content-type"].startswith("text/html"),
        CRITERION_FRONTEND,
        f"GET / should be served as HTML, got {shell.headers['content-type']}",
    )
    expect(
        '<div id="root">' in shell.text,
        CRITERION_FRONTEND,
        "GET / should return the single-page-app shell with its root element",
    )
    expect(
        "<script" in shell.text,
        CRITERION_FRONTEND,
        "the shell should load the compiled bundle",
    )


def test_a_deep_client_route_returns_index_html(smoke_client):
    shell = api(smoke_client, "GET", "/", criterion=CRITERION_FRONTEND, status=200)
    deep = api(smoke_client, "GET", "/workspaces", criterion=CRITERION_FRONTEND, status=200)
    expect(
        deep.headers["content-type"].startswith("text/html"),
        CRITERION_FRONTEND,
        f"GET /workspaces should be served as HTML, got {deep.headers['content-type']}",
    )
    expect(
        deep.text == shell.text,
        CRITERION_FRONTEND,
        "a deep client route should return index.html instead of a 404",
    )


def test_the_compiled_bundle_is_served_from_the_image(smoke_client):
    shell = api(smoke_client, "GET", "/", criterion=CRITERION_FRONTEND, status=200)
    match = ASSET_PATTERN.search(shell.text)
    expect(
        match is not None,
        CRITERION_FRONTEND,
        "the shell should reference a compiled asset under /assets/",
    )
    asset = match.group(1)
    bundle = api(smoke_client, "GET", asset, criterion=CRITERION_FRONTEND, status=200)
    expect(
        len(bundle.content) > 0,
        CRITERION_FRONTEND,
        f"the compiled bundle {asset} should be served with content",
    )


def test_an_unknown_api_route_is_still_a_json_404(smoke_client):
    missing = api(
        smoke_client,
        "GET",
        "/api/does-not-exist",
        criterion=CRITERION_FRONTEND,
        status=404,
    )
    expect(
        missing.json()["error"]["code"] == "not_found",
        CRITERION_FRONTEND,
        "an unknown API route should answer a JSON 404, not the single-page-app shell",
    )
