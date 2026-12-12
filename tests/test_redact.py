from usus.redact import REDACTED, compact, is_sensitive_key, redact, redact_text


def test_sensitive_keys():
    for key in ["password", "API_KEY", "apiKey", "auth", "Authorization", "x-api-key",
                "session_id", "refresh_token", "otp"]:
        assert is_sensitive_key(key), key
    for key in ["author", "footprint", "url", "title", "mapping", "description"]:
        assert not is_sensitive_key(key), key


def test_redacts_nested_values():
    data = {"url": "https://x", "creds": [{"password": "hunter2"}], "headers": {"Cookie": "a=b"}}
    out = redact(data)
    assert out["url"] == "https://x"
    assert out["creds"][0]["password"] == REDACTED
    assert out["headers"]["Cookie"] == REDACTED


def test_empty_sensitive_values_kept():
    assert redact({"password": ""}) == {"password": ""}


def test_secret_patterns_in_text():
    samples = [
        "key sk-ant-api03-abcdefghijklmnopqrstuvwxyz",
        "ghp_" + "a" * 36,
        "AKIAABCDEFGHIJKLMNOP",
        "Authorization: Bearer abcdef0123456789xyz",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig_nature-123",
        "password=hunter2",
        "-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----",
    ]
    for s in samples:
        assert REDACTED in redact_text(s), s


def test_plain_text_untouched():
    s = "Uploaded video.mp4 to channel My Dev Channel"
    assert redact_text(s) == s


def test_truncation_per_string():
    out = redact({"body": "x" * 50}, max_chars=10)
    assert out["body"].startswith("x" * 10) and "truncated 40" in out["body"]


def test_compact_caps_whole_value():
    small = {"ok": True}
    assert compact(small, 100) == small
    big = {"rows": ["y" * 100] * 50}
    out = compact(big, 200)
    assert isinstance(out, str) and len(out) < 260
