"""The container smoke suite's own contract.

The suite lives under ``tests/container/``, is runnable with a single documented
command, is wired into ``scripts/test``, and fails loudly with a readable message when a
use case of the shipped image is not met. These checks need no running server, so they
run even when ``TASKATY_BASE_URL`` is unset.
"""

from __future__ import annotations

from pathlib import Path

from smoke_support import CRITERION_ACCOUNTS, CRITERION_WIRING, SmokeError, expect

ROOT = Path(__file__).resolve().parents[2]


def test_the_suite_is_wired_into_scripts_smoke():
    script = ROOT / "scripts" / "smoke"
    expect(script.is_file(), CRITERION_WIRING, "scripts/smoke must exist at the repository root")
    text = script.read_text()
    expect(
        "pytest tests/container" in text,
        CRITERION_WIRING,
        "scripts/smoke must run the container smoke suite",
    )
    expect(
        "http://127.0.0.1:8000" in text,
        CRITERION_WIRING,
        "scripts/smoke must default to http://127.0.0.1:8000",
    )
    expect(
        "TASKATY_BASE_URL" in text,
        CRITERION_WIRING,
        "scripts/smoke must pass the base URL to the suite through TASKATY_BASE_URL",
    )
    expect(
        (ROOT / "tests" / "container").is_dir(),
        CRITERION_WIRING,
        "the container smoke suite lives under tests/container",
    )


def test_the_suite_is_documented_next_to_it():
    readme = ROOT / "tests" / "container" / "README.md"
    expect(
        readme.is_file(),
        CRITERION_WIRING,
        "the command that runs the suite must be documented next to it",
    )
    text = readme.read_text()
    expect(
        "scripts/smoke" in text,
        CRITERION_WIRING,
        "the README documents the command that runs the suite",
    )
    expect(
        "TASKATY_BASE_URL" in text,
        CRITERION_WIRING,
        "the README documents the TASKATY_BASE_URL contract",
    )


def test_the_suite_is_wired_into_the_single_test_command():
    script = ROOT / "scripts" / "test"
    expect(script.is_file(), CRITERION_WIRING, "scripts/test must exist at the repository root")
    expect(
        "pytest tests/container" in script.read_text(),
        CRITERION_WIRING,
        "scripts/test must run the container smoke suite, which skips itself without a server",
    )


def test_a_failed_check_raises_a_readable_message():
    try:
        expect(False, CRITERION_ACCOUNTS, "the task never reached Under Review")
    except SmokeError as error:
        message = str(error)
        expect(
            CRITERION_ACCOUNTS in message,
            CRITERION_WIRING,
            "a failed check names the use case it checks",
        )
        expect(
            "the task never reached Under Review" in message,
            CRITERION_WIRING,
            "a failed check says what was expected",
        )
    else:
        raise AssertionError("expect() must raise when the condition is false")
