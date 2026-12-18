"""Decode retail barcodes (EAN/UPC and friends) from photos."""
from __future__ import annotations

import io

import zxingcpp
from PIL import Image, ImageOps

_F = zxingcpp.BarcodeFormat
_FORMATS = [_F.EAN13, _F.EAN8, _F.UPCA, _F.UPCE, _F.Code128, _F.ITF, _F.DataBar]


def _normalise(code: str) -> str:
    # UPC-A is EAN-13 with a leading zero; store the 13 digit form so lookups match.
    return "0" + code if code.isdigit() and len(code) == 12 else code


def decode_barcodes(image_bytes: bytes) -> list[str]:
    """Return unique barcode values found in the image, trying a few cheap variants."""
    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img).convert("RGB")
    if max(img.size) > 2000:
        img.thumbnail((2000, 2000))
    found: list[str] = []
    variants = [img, ImageOps.autocontrast(img.convert("L"))]
    for variant in variants:
        for res in zxingcpp.read_barcodes(variant, formats=_FORMATS, try_rotate=True, try_downscale=True):
            if res.valid and res.text:
                code = _normalise(res.text.strip())
                if code not in found:
                    found.append(code)
        if found:
            break
    return found
