"""Paper credentials: refused when absent, never rendered when present.

A credential that reaches a log, an exception or a traceback has been disclosed,
and an exception message is the most widely-copied text in any incident. So the
refusal names **the variable and where to get it**, and the object's ``repr``
redacts — because ``repr`` is how a value leaves an object by accident.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Final

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.paper.credentials import REQUIRED, PaperCredentials, from_environment

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: Values that exist only inside this module. If one of them ever appears in a
#: message or a repr, the redaction has failed.
FAKE_KEY_ID: Final = "PKFAKEKEYIDFORTESTS"
FAKE_SECRET: Final = "fakeSecretThatMustNeverBeRendered"
FAKE_URL: Final = "https://paper-api.example.invalid"


def a_credential() -> PaperCredentials:
    """Build a credential from values that exist only in this file.

    Returns:
        The credential.
    """
    return PaperCredentials(
        key_id=FAKE_KEY_ID, secret_key=FAKE_SECRET, base_url=FAKE_URL
    )


# --- absent means refused ----------------------------------------------------


def test_every_variable_absent_is_refused_naming_all_three() -> None:
    """No defaults. A default authenticates as an account nobody chose."""
    with pytest.raises(InvariantViolationError) as caught:
        from_environment({})

    message = str(caught.value)
    for name, _where in REQUIRED:
        assert name in message


def test_a_partial_environment_names_only_what_is_missing() -> None:
    """Naming what is already set would be noise; naming its value would leak."""
    with pytest.raises(InvariantViolationError) as caught:
        from_environment({"ALPACA_PAPER_KEY_ID": FAKE_KEY_ID})

    message = str(caught.value)
    assert "ALPACA_PAPER_SECRET_KEY" in message
    assert "ALPACA_PAPER_BASE_URL" in message
    assert "ALPACA_PAPER_KEY_ID --" not in message


def test_a_blank_variable_counts_as_absent() -> None:
    """An empty string in `.env` is an unfilled scaffold, not a credential."""
    with pytest.raises(InvariantViolationError, match="unset"):
        from_environment(
            {
                "ALPACA_PAPER_KEY_ID": "   ",
                "ALPACA_PAPER_SECRET_KEY": FAKE_SECRET,
                "ALPACA_PAPER_BASE_URL": FAKE_URL,
            }
        )


def test_the_refusal_says_where_to_get_each_variable() -> None:
    """A refusal that only says "missing" makes the reader go looking."""
    with pytest.raises(InvariantViolationError) as caught:
        from_environment({})

    assert "Alpaca dashboard" in str(caught.value)
    assert ".env.example" in str(caught.value)


def test_no_refusal_message_can_contain_a_value() -> None:
    """The message is built from names, never from the mapping's values."""
    with pytest.raises(InvariantViolationError) as caught:
        from_environment({"ALPACA_PAPER_KEY_ID": FAKE_KEY_ID})

    message = str(caught.value)
    assert FAKE_KEY_ID not in message
    assert FAKE_SECRET not in message


# --- present means never rendered -------------------------------------------


def test_the_repr_redacts_both_the_key_and_the_secret() -> None:
    """``repr`` is how a value leaves an object by accident."""
    rendered = repr(a_credential())

    assert FAKE_SECRET not in rendered
    assert FAKE_KEY_ID not in rendered
    assert "<redacted>" in rendered


def test_str_redacts_too_because_f_strings_use_it() -> None:
    """``f"{credentials}"`` calls ``__str__``, and a log line is an f-string."""
    rendered = f"{a_credential()}"

    assert FAKE_SECRET not in rendered
    assert FAKE_KEY_ID not in rendered


def test_the_base_url_is_not_redacted_because_it_is_not_a_secret() -> None:
    """Redacting everything trains a reader to skip the redaction.

    The endpoint is the one field worth seeing in a log: it is what tells an
    operator which environment a request went to.
    """
    assert FAKE_URL in repr(a_credential())


def test_a_blank_field_is_refused_at_construction() -> None:
    """Not only through ``from_environment`` — the type refuses it too."""
    with pytest.raises(InvariantViolationError, match="blank secret_key"):
        PaperCredentials(key_id=FAKE_KEY_ID, secret_key="", base_url=FAKE_URL)


# --- the tree carries no credential -----------------------------------------


def test_dot_env_is_not_tracked_by_git() -> None:
    """The rule is not "gitleaks catches it" — it is that they never enter.

    Asked of git rather than of `.gitignore`, because a file already tracked
    stays tracked whatever the ignore rules later say.
    """
    tracked = subprocess.run(
        ["git", "ls-files", ".env"],
        capture_output=True,
        text=True,
        check=False,
        cwd=REPO_ROOT,
    )

    assert tracked.stdout.strip() == "", (
        ".env is TRACKED. That is a live secret exposure, not a scaffold "
        "problem: `git rm --cached .env` and rotate every credential in it."
    )


def test_dot_env_example_is_tracked_and_holds_no_values() -> None:
    """The file a fresh clone copies. Empty values, or it is a leak."""
    example = REPO_ROOT / ".env.example"

    assert example.exists()
    for name, _where in REQUIRED:
        assert f"{name}=\n" in example.read_text(encoding="utf-8"), (
            f"{name} is missing from .env.example, or carries a value"
        )
