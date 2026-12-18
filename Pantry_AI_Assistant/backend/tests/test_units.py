import hashlib
import hmac
from datetime import date

import zxingcpp

from pantry.core.barcode import decode_barcodes
from pantry.core.dates import describe_expiry, parse_date
from pantry.core.products import classify
from pantry.core.shelf_life import estimate_expiry
from pantry.channels.whatsapp.client import verify_signature

from .conftest import barcode_png

TODAY = date(2026, 12, 6)


def test_signature_valid_and_invalid():
    body = b'{"x":1}'
    sig = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    assert verify_signature(body, sig, "s3cret")
    assert not verify_signature(body + b" ", sig, "s3cret")
    assert not verify_signature(body, None, "s3cret")
    assert not verify_signature(body, sig, "")


def test_dates_us_and_india_order():
    assert parse_date("12/20", TODAY, "MDY") == date(2026, 12, 20)
    assert parse_date("20/12", TODAY, "DMY") == date(2026, 12, 20)
    assert parse_date("05/01", TODAY, "DMY") == date(2027, 1, 5)  # past date with no year rolls forward
    assert parse_date("20/12", TODAY, "MDY") == date(2026, 12, 20)  # obviously swapped
    assert parse_date("2027-03-01", TODAY) == date(2027, 3, 1)
    assert parse_date("Dec 25", TODAY) == date(2026, 12, 25)
    assert parse_date("25 dec 2026", TODAY) == date(2026, 12, 25)
    assert parse_date("exp 08/2027", TODAY) == date(2027, 8, 31)
    assert parse_date("03/28", TODAY) == date(2027, 3, 28)  # a valid day stays a day
    assert parse_date("in 5 days", TODAY) == date(2026, 12, 11)
    assert parse_date("2w", TODAY) == date(2026, 12, 20)
    assert parse_date("tomorrow", TODAY) == date(2026, 12, 7)
    assert parse_date("banana", TODAY) is None


def test_describe_expiry():
    assert describe_expiry(date(2026, 12, 4), TODAY) == "expired 2d ago"
    assert describe_expiry(TODAY, TODAY) == "expires today"
    assert describe_expiry(date(2026, 12, 9), TODAY, estimated=True) == "3d left (est.)"


def test_barcode_decode_ean13_and_upca():
    assert decode_barcodes(barcode_png("4006381333931")) == ["4006381333931"]
    # UPC-A gets the leading zero so it matches EAN-13 lookups
    assert decode_barcodes(barcode_png("036000291452", zxingcpp.BarcodeFormat.UPCA)) == ["0036000291452"]


def test_classify_and_shelf_life():
    assert classify("en:dairies en:milks") == "dairy"
    assert classify("en:breakfast-cereals") == "dry"
    assert estimate_expiry("meat", "fridge", TODAY) == date(2026, 12, 8)
    assert estimate_expiry(None, "pantry", TODAY) == date(2027, 6, 4)


def test_normalize_phone():
    from pantry.core.users import InvalidPhone, normalize_phone
    import pytest
    assert normalize_phone("+1 (555) 123-4567") == "+15551234567"
    assert normalize_phone("0091 98000 00000") == "+919800000000"
    with pytest.raises(InvalidPhone):
        normalize_phone("12345")
