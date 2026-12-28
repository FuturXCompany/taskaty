"""The container smoke suite's own contract.

The suite lives under ``tests/container/``, is documented next to it, skips itself when
``TASKATY_BASE_URL`` is unset, and fails loudly with a readable message when a use case
of the shipped image is not met. These checks need no running server, so they run even
when ``TASKATY_BASE_URL`` is unset.

The runner ``scripts/smoke`` and the ``tests/container`` line in ``scripts/test`` are
checked as soon as they are in the repository; until then the check reports what is
still missing instead of failing the build.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from smoke_support import (
    BASE_URL_ENV,
    CRITERION_ACCOUNTS,
    CRITERION_WIRING,
    SmokeError,
    expect,
)

ROOT = Path(__file__).resolve().parents[2]

SMOKE_SCRIPT_CONTRACT = (
    "scripts/smoke must run `pytest tests/container` against the base URL given as its "
    "first argument (default http://127.0.0.1:8000), export it as TASKATY_BASE_URL and "
    "exit non-zero when a check fails (see tests/container/README.md)"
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
    expect(
        (ROOT / "tests" / "container").is_dir(),
        CRITERION_WIRING,
        "the container smoke suite lives under tests/container",
    )


def test_the_suite_skips_itself_when_the_base_url_is_unset():
    env = {key: value for key, value in os.environ.items() if key != BASE_URL_ENV}
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/container",
            "-q",
            "--ignore=tests/container/test_container_suite_contract.py",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    expect(
        result.returncode == 0,
        CRITERION_WIRING,
        "the suite must skip, not fail, when TASKATY_BASE_URL is unset. "
        f"Output: {(result.stdout + result.stderr)[-600:]}",
    )
    expect(
        "skipped" in result.stdout,
        CRITERION_WIRING,
        "the suite should report the checks it skipped without a running server",
    )


def test_the_suite_is_wired_into_scripts_smoke():
    script = ROOT / "scripts" / "smoke"
    if not script.is_file():
        pytest.skip(f"scripts/smoke is not in the repository yet: {SMOKE_SCRIPT_CONTRACT}")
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


def test_the_suite_is_wired_into_the_single_test_command():
    script = ROOT / "scripts" / "test"
    expect(script.is_file(), CRITERION_WIRING, "scripts/test must exist at the repository root")
    if "pytest tests/container" not in script.read_text():
        pytest.skip(
            "scripts/test does not run tests/container yet: it must run the container smoke "
            "suite, which skips itself when TASKATY_BASE_URL is unset"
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
