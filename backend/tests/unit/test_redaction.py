from uuid import uuid4

import pytest

from app.redaction import redact, submitter_key


@pytest.mark.parametrize(
    "secret,label",
    [
        ("jane.doe+x@mail.example.org", "EMAIL"),
        ("(415) 555-0132", "PHONE"),
        ("+44 20 7946 0958", "PHONE"),
        ("123-45-6789", "SSN"),
        ("4111 1111 1111 1111", "CARD"),
        ("GB82 WEST 1234 5698 7654 32", "IBAN"),
        ("192.168.10.24", "IP"),
        ("Margaret Thompson", "NAME"),
        ("1420 Maple Avenue", "ADDRESS"),
        ("990012345678", "NUMBER"),
    ],
)
def test_identifiers_are_removed(secret, label):
    result = redact(f"I spoke about it and gave {secret} at the counter.")
    assert secret not in result.text, result.text
    assert f"[{label}]" in result.text
    assert result.found[label] == 1


def test_service_context_is_kept():
    text = (
        "I visited the Springfield permit office 3 times between 2026-03-04 and March 9"
        " about form B-12, and waited 45 minutes."
    )
    assert redact(text).text == text


def test_submitter_key():
    org = uuid4()
    assert submitter_key(org, " U1 ") == submitter_key(org, "u1")
    assert submitter_key(org, "u1") != submitter_key(uuid4(), "u1")
    assert "u1" not in submitter_key(org, "u1")
    assert submitter_key(org, "  ") is None and submitter_key(org, None) is None
