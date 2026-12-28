"""Fixtures for the Taskaty container smoke suite.

The suite talks to a running Taskaty server over real HTTP. The base URL comes from
``TASKATY_BASE_URL``; when that variable is unset every check that needs a server is
skipped rather than failed, so ``bash scripts/test`` stays green without one.
"""

from __future__ import annotations

import os
import uuid

import httpx
import pytest

from smoke_support import BASE_URL_ENV, CRITERION_SERVICE, Journey, SmokeError


@pytest.fixture(scope="session")
def base_url() -> str:
    """The base URL of the running Taskaty server, or a skip when it is not configured."""
    value = os.environ.get(BASE_URL_ENV, "").strip()
    if not value:
        pytest.skip(
            f"{BASE_URL_ENV} is not set: the container smoke suite needs a running Taskaty "
            "server. Start one and run scripts/smoke <base-url> (see tests/container/README.md)."
        )
    return value.rstrip("/")


@pytest.fixture(scope="session")
def smoke_client(base_url):
    """An HTTP client for the running server, checked to be up before any use case runs."""
    with httpx.Client(base_url=base_url, timeout=30.0) as client:
        try:
            response = client.get("/healthz")
        except httpx.HTTPError as error:
            raise SmokeError(
                f"CONTAINER SMOKE CHECK NOT MET — {CRITERION_SERVICE}: {base_url} did not "
                f"answer GET /healthz ({error}). Is the Taskaty server running?"
            ) from error
        if response.status_code != 200:
            raise SmokeError(
                f"CONTAINER SMOKE CHECK NOT MET — {CRITERION_SERVICE}: GET /healthz answered "
                f"{response.status_code}, expected 200. Body: {response.text[:400]}"
            )
        yield client


@pytest.fixture(scope="session")
def journey(smoke_client) -> Journey:
    """The state the ordered use cases build up during one smoke run."""
    return Journey(client=smoke_client, run_id=uuid.uuid4().hex[:8])
