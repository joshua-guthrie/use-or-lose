import re

import pytest

from useorlose.validation import sanitize_text, sanitize_url


def test_sanitize_text_strips_surrounding_whitespace():
    assert sanitize_text("  hello \n") == "hello"


def test_sanitize_text_accepts_the_default_maximum_length():
    assert sanitize_text("x" * 1024) == "x" * 1024


def test_sanitize_text_refuses_one_character_over_the_default_maximum():
    message = "value too long (max 1024 characters)"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        sanitize_text("x" * 1025)


def test_sanitize_text_counts_padding_before_stripping():
    # Exactly 1024 characters including the surrounding spaces: accepted.
    assert sanitize_text("x" * 1022 + "  ") == "x" * 1022

    # The stripped result would be 1022 characters, but the raw input is
    # 1025 characters, so the limit applies to the unstripped value.
    message = "value too long (max 1024 characters)"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        sanitize_text("x" * 1022 + "   ")


def test_sanitize_text_rejects_null_byte():
    message = "value contains null byte which is not allowed"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        sanitize_text("bad\x00value")


def test_sanitize_text_rejects_non_string_values():
    message = "value must be a string"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        sanitize_text(None)


def test_sanitize_text_honors_a_custom_max_length():
    assert sanitize_text("12345", max_length=5) == "12345"
    message = "value too long (max 5 characters)"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        sanitize_text("123456", max_length=5)


def test_sanitize_text_uses_the_field_name_in_error_messages():
    message = "description must be a string"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        sanitize_text(123, field_name="description")


@pytest.mark.parametrize("url", ["http://example.com/a", "https://example.com/path"])
def test_sanitize_url_accepts_http_and_https(url):
    assert sanitize_url(url) == url


def test_sanitize_url_strips_surrounding_whitespace():
    assert sanitize_url("  https://example.com/a  ") == "https://example.com/a"


def test_sanitize_url_accepts_an_exactly_2048_character_url():
    url = "https://example.com/" + "a" * 2028
    assert len(url) == 2048
    assert sanitize_url(url) == url


def test_sanitize_url_refuses_a_url_over_the_2048_character_boundary():
    message = "url too long (max 2048 characters)"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        sanitize_url("https://example.com/" + "a" * 2029)


def test_sanitize_url_rejects_non_http_schemes():
    message = "url must be an http(s) URL"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        sanitize_url("ftp://example.com/file")


def test_sanitize_url_rejects_a_missing_host():
    message = "url missing host"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        sanitize_url("https:///no-host")
