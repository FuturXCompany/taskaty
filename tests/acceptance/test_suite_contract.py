"""The suite's own contract.

The acceptance suite lives under ``tests/``, is runnable with a single documented
command, is wired into ``scripts/test``, and fails loudly with a readable message when a
criterion is not met.
"""

from __future__ import annotations

import stat
from pathlib import Path

from support import CRITERION_LOUD, CRITERION_WIRING, AcceptanceError, expect

ROOT = Path(__file__).resolve().parents[2]


def test_the_suite_is_wired_into_the_single_test_command():
    script = ROOT / "scripts" / "test"
    expect(script.is_file(), CRITERION_WIRING, "scripts/test must exist at the repository root")
    expect(
        bool(script.stat().st_mode & stat.S_IXUSR),
        CRITERION_WIRING,
        "scripts/test must be executable",
    )
    expect(
        "pytest tests/acceptance" in script.read_text(),
        CRITERION_WIRING,
        "scripts/test must run the acceptance suite",
    )
    expect(
        (ROOT / "tests" / "acceptance").is_dir(),
        CRITERION_WIRING,
        "the acceptance suite lives under tests/acceptance",
    )

    readme = ROOT / "tests" / "acceptance" / "README.md"
    expect(
        readme.is_file(),
        CRITERION_WIRING,
        "the single command must be documented next to the suite",
    )
    expect(
        "bash scripts/test" in readme.read_text(),
        CRITERION_WIRING,
        "the documented single command is bash scripts/test",
    )


def test_a_failed_criterion_raises_a_readable_message():
    try:
        expect(False, "Scenario 2 — task lifecycle", "the task never reached Under Review")
    except AcceptanceError as error:
        message = str(error)
        expect(
            "Scenario 2 — task lifecycle" in message,
            CRITERION_LOUD,
            "a failed expectation names the acceptance criterion it checks",
        )
        expect(
            "the task never reached Under Review" in message,
            CRITERION_LOUD,
            "a failed expectation says what was expected",
        )
    else:
        raise AssertionError("expect() must raise when the condition is false")
