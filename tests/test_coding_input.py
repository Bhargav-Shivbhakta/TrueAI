import io

import pytest
from _coding_fakes import make_image, noisy_image
from PIL import Image

from live import imaging, problem_input
from live.imaging import ImageRejected, process_image, sniff_type
from live.problem_input import FakeClipboard, ProblemInput


def test_exif_and_metadata_are_stripped():
    raw = make_image((300, 200), fmt="JPEG", exif=True)
    assert b"SecretPhoneMaker" in raw and Image.open(io.BytesIO(raw)).getexif()
    out = process_image(raw)
    img = Image.open(io.BytesIO(out.data))
    assert not dict(img.getexif()) and not img.info.get("icc_profile")
    assert b"SecretPhoneMaker" not in out.data and b"Exif" not in out.data and b"GPS" not in out.data


def test_png_text_chunks_are_stripped():
    from PIL.PngImagePlugin import PngInfo
    meta = PngInfo()
    meta.add_text("Author", "Jane Candidate")
    buf = io.BytesIO()
    Image.new("RGB", (50, 50)).save(buf, "PNG", pnginfo=meta)
    out = process_image(buf.getvalue())
    assert b"Jane Candidate" not in out.data and not Image.open(io.BytesIO(out.data)).info.get("Author")


def test_phone_photo_is_rotated_upright_before_orientation_is_dropped():
    img = Image.new("RGB", (400, 200), (255, 0, 0))
    ex = Image.Exif()
    ex[0x0112] = 6  # rotate 90 clockwise to display
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=ex.tobytes())
    out = process_image(buf.getvalue())
    assert (out.width, out.height) == (200, 400)


def test_downscale_to_long_side():
    out = process_image(make_image((3136, 1000)))
    assert (out.width, out.height) == (1568, 500)
    small = process_image(make_image((400, 300)))
    assert (small.width, small.height) == (400, 300)  # never upscaled
    assert process_image(make_image((2000, 2000)), max_side=800).width == 800


def test_size_cap_switches_to_jpeg_and_shrinks():
    raw = noisy_image((1200, 900))
    out = process_image(raw, max_side=1568, max_bytes=150_000)
    assert len(out.data) <= 150_000
    assert out.media_type == "image/jpeg"
    assert Image.open(io.BytesIO(out.data)).format == "JPEG"


def test_impossible_size_cap_is_a_plain_error():
    with pytest.raises(ImageRejected, match="too detailed"):
        process_image(noisy_image((600, 400)), max_bytes=200)


def test_transparent_png_and_palette_are_flattened():
    rgba = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    buf = io.BytesIO()
    rgba.save(buf, "PNG")
    out = process_image(buf.getvalue())
    assert Image.open(io.BytesIO(out.data)).convert("RGB").getpixel((5, 5)) == (255, 255, 255)
    pal = io.BytesIO()
    Image.new("P", (20, 20)).save(pal, "GIF")
    assert process_image(pal.getvalue()).media_type == "image/png"


def test_type_is_sniffed_from_bytes_not_extension(tmp_path):
    assert sniff_type(make_image(fmt="PNG")) == "png"
    assert sniff_type(make_image(fmt="JPEG")) == "jpeg"
    assert sniff_type(make_image(fmt="WEBP")) == "webp"
    assert sniff_type(make_image(fmt="BMP")) == "bmp"
    assert sniff_type(b"\x00\x00\x00\x18ftypheic" + b"\x00" * 20) == "heic"
    # a JPEG named .png still works; a text file named .png is refused
    jpg_as_png = tmp_path / "shot.png"
    jpg_as_png.write_bytes(make_image(fmt="JPEG"))
    assert problem_input.from_file(jpg_as_png).image.media_type == "image/png"
    fake = tmp_path / "evil.png"
    fake.write_text("<html>not a picture</html>", encoding="utf-8")
    with pytest.raises(ImageRejected, match="not a picture"):
        problem_input.from_file(fake)
    exe = tmp_path / "a.jpg"
    exe.write_bytes(b"MZ\x90\x00" + b"\x00" * 100)
    with pytest.raises(ImageRejected):
        problem_input.from_file(exe)


def test_heic_without_converter_gives_actionable_error(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "pillow_heif", None)  # simulate not installed
    with pytest.raises(ImageRejected, match="HEIC"):
        process_image(b"\x00\x00\x00\x18ftypheic" + b"\x00" * 40)


def test_heic_is_decoded_when_a_converter_is_present(monkeypatch):
    import sys
    import types
    calls = []

    class FakeHeif(types.ModuleType):
        def register_heif_opener(self):
            calls.append("registered")
    monkeypatch.setitem(sys.modules, "pillow_heif", FakeHeif("pillow_heif"))
    with pytest.raises(ImageRejected, match="could not open"):  # bytes are bogus, but the opener was registered
        process_image(b"\x00\x00\x00\x18ftypheic" + b"\x00" * 40)
    assert calls == ["registered"]


def test_corrupt_empty_and_huge_inputs():
    with pytest.raises(ImageRejected, match="could not open"):
        process_image(make_image()[:60])
    with pytest.raises(ImageRejected, match="empty"):
        process_image(b"")
    with pytest.raises(ImageRejected, match="MB"):
        process_image(b"\x89PNG\r\n\x1a\n" + b"0" * (imaging.config.UPLOAD_MAX_BYTES + 1))


def test_upload_missing_file_and_note(tmp_path):
    with pytest.raises(ImageRejected, match="could not find"):
        problem_input.from_file(tmp_path / "nope.png")
    p = tmp_path / "ok.png"
    p.write_bytes(make_image())
    pi = problem_input.from_file(p, "  use python  ")
    assert (pi.source, pi.text) == ("upload", "use python")


def test_upload_size_limit(tmp_path, monkeypatch):
    p = tmp_path / "big.png"
    p.write_bytes(make_image())
    monkeypatch.setattr(problem_input.config, "UPLOAD_MAX_BYTES", 10)
    with pytest.raises(ImageRejected, match="MB"):
        problem_input.from_file(p)


def test_clipboard_image_goes_through_same_processing():
    pi = problem_input.from_clipboard(FakeClipboard(make_image((2400, 800), fmt="JPEG", exif=True)))
    assert pi.source == "clipboard" and pi.image.width == 1568
    assert b"SecretPhoneMaker" not in pi.image.data


def test_empty_clipboard_is_a_plain_error():
    with pytest.raises(ImageRejected, match="no picture on the clipboard"):
        problem_input.from_clipboard(FakeClipboard(None))


def test_text_paste_path():
    pi = problem_input.from_text("  Given an array, return two indices that sum to target.  ")
    assert pi.source == "text" and pi.image is None and pi.text.startswith("Given an array")
    with pytest.raises(ValueError, match="Paste the problem"):
        problem_input.from_text("   ")
    with pytest.raises(ValueError, match="over 20,000"):
        problem_input.from_text("x" * 20_001)


def test_problem_input_needs_something():
    with pytest.raises(ValueError):
        ProblemInput("capture")


def test_capture_input_keeps_note():
    out = process_image(make_image())
    assert problem_input.from_capture(out, " note ").text == "note"


# ---------- review fixes: metadata, decoded-size cap, clipboard files, notes ----------
GPS = {1: "N", 2: (32.0, 46.0, 30.5), 3: "W", 4: (117.0, 4.0, 12.0)}  # a real-looking home location
XMP = b'<x:xmpmeta xmlns:x="adobe:ns:meta/">SecretXMP</x:xmpmeta>'
LEAKS = (b"Secret", b"Exif", b"GPS", b"iCCP", b"eXIf", b"tEXt", b"iTXt", b"zTXt", b"xmpmeta")


def _photo_with_everything(fmt: str, size=(300, 200), noisy=False) -> bytes:
    import os

    from PIL import ImageCms
    from PIL.PngImagePlugin import PngInfo
    img = (Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3)) if noisy
           else Image.new("RGB", size, (10, 20, 30)))
    ex = Image.Exif()
    ex[0x010F] = "SecretPhoneMaker"
    ex[0x8825] = GPS
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    kw = {"exif": ex.tobytes(), "icc_profile": icc}
    if fmt == "PNG":
        meta = PngInfo()
        meta.add_text("Author", "SecretAuthor")
        meta.add_itxt("Description", "SecretItxt", zip=True)
        kw["pnginfo"] = meta
    else:
        kw["xmp"] = XMP
    buf = io.BytesIO()
    img.save(buf, fmt, **kw)
    raw = buf.getvalue()
    src = Image.open(io.BytesIO(raw))
    assert src.getexif().get_ifd(0x8825) == GPS and src.info.get("icc_profile")  # the input really has them
    return raw


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_gps_exif_icc_xmp_and_text_chunks_never_leave(fmt):
    out = process_image(_photo_with_everything(fmt)).data
    back = Image.open(io.BytesIO(out))
    assert not dict(back.getexif()) and not back.info.get("icc_profile") and not back.info.get("exif")
    assert [s for s in LEAKS if s in out] == []


def test_metadata_is_stripped_on_the_jpeg_fallback_path_too():
    out = process_image(_photo_with_everything("JPEG", (800, 600), noisy=True), max_bytes=100_000)
    assert out.media_type == "image/jpeg" and [s for s in LEAKS if s in out.data] == []


def test_decoded_pixel_cap_is_checked_before_decoding(monkeypatch):
    from PIL import ImageFile
    raw = make_image((200, 200))
    monkeypatch.setattr(imaging, "MAX_PIXELS", 100 * 100)
    loads = []
    monkeypatch.setattr(ImageFile.ImageFile, "load", lambda self: loads.append(1))
    with pytest.raises(ImageRejected, match="too large to open"):
        process_image(raw)
    assert loads == []          # rejected from the header alone


def test_header_type_mismatch_is_refused():
    png_header_jpeg_body = b"\x89PNG\r\n\x1a\n" + make_image(fmt="JPEG")
    with pytest.raises(ImageRejected, match="could not open"):
        process_image(png_header_jpeg_body)


def test_copied_file_on_clipboard_is_size_capped(tmp_path, monkeypatch):
    from PIL import ImageGrab
    big = tmp_path / "movie.mov"
    big.write_bytes(b"\x00" * 100)
    monkeypatch.setattr(problem_input.config, "UPLOAD_MAX_BYTES", 10)
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: [str(big)])
    with pytest.raises(ImageRejected, match="MB"):
        problem_input.SystemClipboard().read_image()
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: [str(tmp_path)])   # a copied folder
    with pytest.raises(ImageRejected, match="could not find"):
        problem_input.SystemClipboard().read_image()


def test_system_clipboard_image_and_empty(monkeypatch):
    from PIL import ImageGrab
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: Image.new("RGB", (30, 30)))
    assert problem_input.SystemClipboard().read_image().startswith(b"\x89PNG")
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: None)
    assert problem_input.SystemClipboard().read_image() is None
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: [])
    assert problem_input.SystemClipboard().read_image() is None


def test_note_next_to_a_picture_is_capped():
    with pytest.raises(ValueError, match="note is over"):
        problem_input.from_bytes(make_image(), note="x" * (problem_input.NOTE_MAX_CHARS + 1))
    with pytest.raises(ValueError, match="note is over"):
        problem_input.from_capture(process_image(make_image()), "x" * (problem_input.NOTE_MAX_CHARS + 1))


def test_empty_upload_path_message_is_readable():
    with pytest.raises(ImageRejected, match="could not find that file"):
        problem_input.from_file("")
