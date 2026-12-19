import pytest

from youtube_factory.youtube.credentials import (
    expected_channel_id,
    missing_secrets,
    refresh_token_for,
)


def test_per_language_token_wins_over_legacy():
    env = {
        "YOUTUBE_CLIENT_ID": "cid",
        "YOUTUBE_CLIENT_SECRET": "csecret",
        "YOUTUBE_REFRESH_TOKEN": "legacy-en",
        "YOUTUBE_REFRESH_TOKEN_HI": "hi-token",
        "YOUTUBE_REFRESH_TOKEN_GU": "gu-token",
    }
    assert refresh_token_for("hi", env) == "hi-token"
    assert refresh_token_for("gu", env) == "gu-token"
    assert refresh_token_for("en", env) == "legacy-en"


def test_missing_per_language_token_is_reported_by_name_only():
    env = {"YOUTUBE_CLIENT_ID": "cid", "YOUTUBE_CLIENT_SECRET": "csecret"}
    assert missing_secrets("hi", env) == ["YOUTUBE_REFRESH_TOKEN_HI"]
    assert refresh_token_for("gu", env) is None


def test_unsupported_language_rejected():
    with pytest.raises(ValueError):
        refresh_token_for("xx", {})


def test_expected_channel_id():
    assert expected_channel_id("hi", {"YOUTUBE_CHANNEL_ID_HI": "UC123"}) == "UC123"
    assert expected_channel_id("en", {}) == ""
