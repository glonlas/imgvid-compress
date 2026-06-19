"""Unit tests for ImageConverter EXIF/metadata helper branches."""

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from src.converters.image_converter import ImageConverter


class _NoExifImage:
    """Image-like object without a getexif method."""


class _ExifImage:
    def __init__(self, exif, info=None):
        self._exif = exif
        self.info = info or {}

    def getexif(self):
        return self._exif


def test_extract_exif_bytes_without_getexif():
    assert ImageConverter._extract_exif_bytes(_NoExifImage()) is None


def test_extract_exif_bytes_tobytes_success():
    exif = SimpleNamespace(tobytes=lambda: b"exif-bytes")
    image = _ExifImage(exif)

    assert ImageConverter._extract_exif_bytes(image) == b"exif-bytes"


def test_extract_exif_bytes_tobytes_exception():
    def boom():
        raise ValueError("bad exif")

    exif = SimpleNamespace(tobytes=boom)
    image = _ExifImage(exif)

    assert ImageConverter._extract_exif_bytes(image) is None


def test_extract_capture_datetime_without_getexif():
    converter = ImageConverter()

    assert converter._extract_capture_datetime(_NoExifImage()) is None


def test_extract_capture_datetime_no_datetime_tag():
    converter = ImageConverter()
    image = _ExifImage({1: "irrelevant"})

    assert converter._extract_capture_datetime(image) is None


def test_extract_capture_datetime_unparseable():
    converter = ImageConverter()
    image = _ExifImage({ImageConverter._EXIF_DATETIME_ORIGINAL: "not-a-date"})

    assert converter._extract_capture_datetime(image) is None


def test_parse_exif_datetime_empty():
    assert ImageConverter._parse_exif_datetime("") is None


def test_parse_exif_datetime_isoformat_fallback():
    parsed = ImageConverter._parse_exif_datetime("2021-01-28T18:52:37+00:00")

    assert parsed is not None
    assert parsed.year == 2021


def test_parse_exif_datetime_invalid():
    assert ImageConverter._parse_exif_datetime("garbage") is None


def test_extract_microseconds_no_digits():
    assert ImageConverter._extract_microseconds("abc") is None


def test_parse_exif_offset_no_match():
    assert ImageConverter._parse_exif_offset("nonsense") is None


def test_parse_exif_offset_negative():
    tz = ImageConverter._parse_exif_offset("-05:00")

    assert tz is not None
    assert tz.utcoffset(None).total_seconds() == -5 * 3600


def test_format_datetime_for_xmp_naive_assumes_utc():
    naive = datetime(2021, 1, 28, 18, 52, 37)

    formatted = ImageConverter._format_datetime_for_xmp(naive)

    assert formatted == "2021-01-28T18:52:37.000+00:00"


def test_format_datetime_for_xmp_aware_preserved():
    aware = datetime(2021, 1, 28, 18, 52, 37, tzinfo=timezone.utc)

    assert ImageConverter._format_datetime_for_xmp(aware).endswith("+00:00")


def test_convert_cleans_up_xmp_on_timestamp_failure(tmp_path: Path, monkeypatch):
    converter = ImageConverter()
    source = tmp_path / "source.jpg"
    dest = tmp_path / "dest.avif"
    source.write_bytes(b"data")

    class SaveImage:
        mode = "RGB"

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def getexif(self):
            return {}

        info = {}

        def save(self, dest_path, _fmt, quality=None, exif=None):
            Path(dest_path).write_bytes(b"avif")

    monkeypatch.setattr("src.converters.image_converter.Image.open", lambda _p: SaveImage())

    def boom(*_args, **_kwargs):
        raise OSError("utime failed")

    monkeypatch.setattr("src.converters.image_converter.os.utime", boom)

    assert converter.convert(source, dest, force=False) is False
    # Both the AVIF output and the XMP sidecar are cleaned up on failure.
    assert dest.exists() is False
    assert dest.with_suffix(".xmp").exists() is False


def test_convert_xmp_cleanup_unlink_failure(tmp_path: Path, monkeypatch):
    converter = ImageConverter()
    source = tmp_path / "source.jpg"
    dest = tmp_path / "dest.avif"
    xmp = dest.with_suffix(".xmp")
    source.write_bytes(b"data")

    class SaveImage:
        mode = "RGB"

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def getexif(self):
            return {}

        info = {}

        def save(self, dest_path, _fmt, quality=None, exif=None):
            Path(dest_path).write_bytes(b"avif")

    monkeypatch.setattr("src.converters.image_converter.Image.open", lambda _p: SaveImage())
    monkeypatch.setattr(
        "src.converters.image_converter.os.utime",
        lambda *_a, **_k: (_ for _ in ()).throw(OSError("utime failed")),
    )

    original_unlink = Path.unlink

    def fake_unlink(self: Path):
        if self == xmp:
            raise OSError("cannot remove sidecar")
        return original_unlink(self)

    monkeypatch.setattr(Path, "unlink", fake_unlink)

    assert converter.convert(source, dest, force=False) is False
    # The sidecar cleanup failure is swallowed; the file remains.
    assert xmp.exists() is True
