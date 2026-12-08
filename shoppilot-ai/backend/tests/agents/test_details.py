"""Contact-detail extraction + structured collect-details contract tests."""

from __future__ import annotations

from app.ai.context.details import (
    detail_form_spec,
    extract_details,
    merge_details,
)


def test_extract_email_and_name_from_prose() -> None:
    details = extract_details("My name is Mujtaba and my email is Mujtaba@Example.io")
    assert details == {"name": "Mujtaba", "email": "mujtaba@example.io"}


def test_extract_bare_email() -> None:
    # The exact guest flow: name + email, no "my name is" cue.
    assert extract_details("mujtaba and mujtabahussainjoojob@gmail.com") == {
        "email": "mujtabahussainjoojob@gmail.com"
    }


def test_extract_labelled_fields() -> None:
    details = extract_details("Name: Jane Doe, Email: JANE@x.io")
    assert details == {"name": "Jane Doe", "email": "jane@x.io"}


def test_extract_loose_intro_captures_only_capitalized_words() -> None:
    assert extract_details("this is Mujtaba checking on my order") == {"name": "Mujtaba"}
    assert extract_details("i'm Jane Doe, where is my order") == {"name": "Jane Doe"}
    assert extract_details("i am not sure") == {}


def test_no_false_extractions() -> None:
    assert extract_details("where is my order") == {}
    assert extract_details("How much is shipping?") == {}


def test_merge_details_precedence_and_validation() -> None:
    merged = merge_details(
        {"email": "old@x.io"},
        {"email": "not-an-email", "name": "Mujtaba", "phone": "123"},
        {"name": ""},
        {"email": "new@x.io"},
    )
    assert merged == {"name": "Mujtaba", "email": "new@x.io"}


def test_detail_form_spec() -> None:
    spec = detail_form_spec(["name", "email", "bogus"])
    assert [f["key"] for f in spec] == ["name", "email"]
    assert spec[1]["type"] == "email" and spec[1]["required"] is True
    assert spec[0]["required"] is False
