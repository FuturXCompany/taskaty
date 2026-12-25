"""Fixtures for the Taskaty end-to-end acceptance suite.

The application, database and client fixtures come from ``tests/conftest.py``; this
module only adds the journey fixtures the scenarios share.
"""

from __future__ import annotations

import pytest

from support import CRITERION_1, Team, onboard_team


@pytest.fixture
async def team(client, make_user) -> Team:
    """An onboarded workspace: an owner, a manager, a member, a project and a milestone."""
    return await onboard_team(client, make_user, criterion=CRITERION_1)
