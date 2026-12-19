import hashlib
import hmac

from app.channels.whatsapp.signature import is_valid_signature


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_valid_signature():
    assert is_valid_signature("s3cret", b"{}", sign("s3cret", b"{}"))


def test_wrong_secret_or_body_is_rejected():
    assert not is_valid_signature("s3cret", b"{}", sign("other", b"{}"))
    assert not is_valid_signature("s3cret", b'{"a":1}', sign("s3cret", b"{}"))


def test_missing_header_or_secret_is_rejected():
    assert not is_valid_signature("s3cret", b"{}", None)
    assert not is_valid_signature("", b"{}", sign("", b"{}"))
    assert not is_valid_signature("s3cret", b"{}", "md5=abc")
