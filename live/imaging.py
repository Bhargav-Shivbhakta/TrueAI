"""Prepare an image to send to Claude: sniff the real type, strip metadata, downscale, cap the size.

Everything here is local. The result is re-built from pixels only, so EXIF (GPS, device, time),
ICC profiles and text chunks never leave the laptop.
"""

import io
from dataclasses import dataclass

from copilot_core import config


class ImageRejected(ValueError):
    """The image cannot be used; the message says what to do next."""


@dataclass(frozen=True)
class ProcessedImage:
    data: bytes
    media_type: str  # image/png or image/jpeg
    width: int
    height: int


def sniff_type(data: bytes) -> str:
    """png | jpeg | gif | webp | heic | bmp, decided from the bytes. The file name is never used."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"heim", b"heis"):
        return "heic"
    if data.startswith(b"BM"):
        return "bmp"
    raise ImageRejected("That file is not a picture we can read. Use a PNG, JPG or HEIC screenshot or photo.")


def _open_heic():
    try:
        import pillow_heif  # optional: its binary wheels are GPL-licensed, so it is never a shipped dependency
        pillow_heif.register_heif_opener()
    except ImportError as e:
        raise ImageRejected("HEIC photos need a converter that is not installed. Share the photo as JPG "
                            "(iPhone: Settings > Camera > Formats > Most Compatible) or take a screenshot.") from e


def _load(data: bytes):
    from PIL import Image, ImageOps
    kind = sniff_type(data)
    if kind == "heic":
        _open_heic()
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as e:  # corrupt file, decompression bomb, truncated download
        raise ImageRejected(f"We could not open that picture ({type(e).__name__}). Try a fresh screenshot.") from e
    return ImageOps.exif_transpose(img)  # phone photos: rotate upright before the orientation tag is dropped


def _flatten(img):
    """RGB pixels only: transparent areas become white, palettes and CMYK are converted."""
    from PIL import Image
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return img.convert("RGB")


def _encode(img, fmt: str, quality: int = 85) -> bytes:
    from PIL import Image
    clean = Image.new("RGB", img.size)  # a fresh image carries no info dict, EXIF or profile
    clean.paste(img)
    buf = io.BytesIO()
    if fmt == "png":
        clean.save(buf, "PNG", optimize=True)
    else:
        clean.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def process_image(data: bytes, max_side: int | None = None, max_bytes: int | None = None) -> ProcessedImage:
    """Sniff, orient, strip, downscale to max_side (long side) and fit under max_bytes."""
    from PIL import Image
    max_side = max_side or config.IMAGE_MAX_SIDE
    max_bytes = max_bytes or config.IMAGE_MAX_BYTES
    if not data:
        raise ImageRejected("The picture is empty. Try again.")
    if len(data) > config.UPLOAD_MAX_BYTES:
        raise ImageRejected(f"That file is over {config.UPLOAD_MAX_BYTES // 1_000_000} MB. Use a screenshot instead.")
    img = _flatten(_load(data))
    if max(img.size) > max_side:
        scale = max_side / max(img.size)
        img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    out = _encode(img, "png")  # PNG keeps code text crisp; JPEG only if PNG is too big
    media = "image/png"
    quality = 85
    while len(out) > max_bytes:
        media = "image/jpeg"
        out = _encode(img, "jpeg", quality)
        if len(out) <= max_bytes:
            break
        if quality > 55:
            quality -= 10
            continue
        if min(img.size) < 200:
            raise ImageRejected("That picture is too detailed to shrink enough. Capture a smaller area.")
        img = img.resize((round(img.width * 0.8), round(img.height * 0.8)), Image.LANCZOS)
    return ProcessedImage(out, media, img.width, img.height)
