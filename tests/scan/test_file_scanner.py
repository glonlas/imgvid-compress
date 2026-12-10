from pathlib import Path

from PIL import Image

from src.scan.file_scanner import FileScanner


def _create_sample_files(base: Path) -> None:
    (base / "photo.jpg").write_text("jpg")
    (base / "photo.avif").write_text("avif")
    (base / "video.mp4").write_text("video")
    (base / "doc.txt").write_text("doc")


def test_scan_dry_run_keeps_originals(tmp_path: Path):
    _create_sample_files(tmp_path)
    scanner = FileScanner()

    image_files, video_files, other_files = scanner.scan(
        tmp_path,
        dry_run=True,
        delete_originals=True,
    )

    assert (tmp_path / "photo.jpg").exists() is True
    assert any(path.suffix == ".jpg" for path in image_files)
    assert len(video_files) == 1
    assert len(other_files) == 2


def test_scan_deletes_redundant_originals(tmp_path: Path):
    _create_sample_files(tmp_path)
    scanner = FileScanner()

    image_files, _, _ = scanner.scan(
        tmp_path,
        dry_run=False,
        delete_originals=True,
    )

    assert (tmp_path / "photo.jpg").exists() is False
    assert all(path.name != "photo.jpg" for path in image_files)


def test_scan_skip_deleting_originals(tmp_path: Path):
    _create_sample_files(tmp_path)
    scanner = FileScanner()

    image_files, video_files, other_files = scanner.scan(
        tmp_path,
        dry_run=False,
        delete_originals=False,
    )

    assert (tmp_path / "photo.jpg").exists() is True
    assert len(image_files) == 1
    assert len(video_files) == 1
    assert len(other_files) == 2


def test_scan_converts_static_gif(tmp_path: Path):
    static_gif = tmp_path / "static.gif"
    Image.new("RGB", (2, 2), "red").save(static_gif, format="GIF")
    scanner = FileScanner()

    image_files, _, other_files = scanner.scan(
        tmp_path,
        dry_run=False,
        delete_originals=False,
    )

    assert static_gif in image_files
    assert static_gif not in other_files


def test_scan_copies_animated_gif(tmp_path: Path):
    animated_gif = tmp_path / "animated.gif"
    frames = [
        Image.new("RGB", (2, 2), "red"),
        Image.new("RGB", (2, 2), "blue"),
    ]
    frames[0].save(
        animated_gif,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=100,
        loop=0,
    )
    scanner = FileScanner()

    image_files, _, other_files = scanner.scan(
        tmp_path,
        dry_run=False,
        delete_originals=False,
    )

    assert animated_gif not in image_files
    assert animated_gif in other_files


def test_scan_avif_mode_copies_existing_avif(tmp_path: Path):
    _create_sample_files(tmp_path)

    image_files, _, other_files = FileScanner().scan(tmp_path, delete_originals=False)

    assert tmp_path / "photo.avif" in other_files
    assert tmp_path / "photo.avif" not in image_files


def test_scan_jpg_mode_converts_avif_sources(tmp_path: Path):
    import src.converters.image_converter  # noqa: F401  (registers AVIF/HEIF openers)

    static_avif = tmp_path / "still.avif"
    animated_avif = tmp_path / "anim.avif"
    Image.new("RGB", (4, 4), "red").save(static_avif, "AVIF")
    frames = [Image.new("RGB", (4, 4), "red"), Image.new("RGB", (4, 4), "blue")]
    frames[0].save(animated_avif, "AVIF", save_all=True, append_images=frames[1:], duration=100)
    (tmp_path / "doc.txt").write_text("doc")

    image_files, _, other_files = FileScanner(image_format="jpg").scan(
        tmp_path, delete_originals=False
    )

    assert image_files == [static_avif]
    # Animated AVIF would lose frames as JPEG, so it is copied unchanged.
    assert animated_avif in other_files


def test_scan_jpg_mode_never_deletes_originals_and_prefers_them(tmp_path: Path):
    _create_sample_files(tmp_path)  # photo.jpg + photo.avif side by side
    (tmp_path / "lonely.avif").write_text("avif")
    scanner = FileScanner(image_format="jpg")

    image_files, _, other_files = scanner.scan(tmp_path, dry_run=False, delete_originals=True)

    assert (tmp_path / "photo.jpg").exists() is True
    assert (tmp_path / "photo.avif").exists() is True
    assert image_files == [tmp_path / "lonely.avif", tmp_path / "photo.jpg"]
    assert tmp_path / "photo.avif" not in other_files


def test_scan_jpg_mode_animated_original_supersedes_avif(tmp_path: Path):
    animated_gif = tmp_path / "img.gif"
    frames = [Image.new("RGB", (2, 2), "red"), Image.new("RGB", (2, 2), "blue")]
    frames[0].save(animated_gif, "GIF", save_all=True, append_images=frames[1:], duration=100)
    (tmp_path / "img.avif").write_text("avif")

    image_files, _, other_files = FileScanner(image_format="jpg").scan(tmp_path)

    assert image_files == []
    assert other_files == [animated_gif]


def test_is_animated_handles_unreadable_file(tmp_path: Path):
    scanner = FileScanner()
    broken_gif = tmp_path / "broken.gif"
    broken_gif.write_bytes(b"not a real gif")

    # Unreadable GIFs are treated as non-animated (and fall through to image handling).
    assert scanner._is_animated(broken_gif) is False


def test_remove_redundant_originals_keeps_animated_gif(tmp_path: Path):
    scanner = FileScanner()
    animated_gif = tmp_path / "img.gif"
    avif = tmp_path / "img.avif"
    frames = [
        Image.new("RGB", (2, 2), "red"),
        Image.new("RGB", (2, 2), "blue"),
    ]
    frames[0].save(
        animated_gif,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=100,
        loop=0,
    )
    avif.write_text("avif")

    deleted = scanner._remove_redundant_originals({"img": [animated_gif, avif]}, dry_run=False)

    assert deleted == 0
    assert animated_gif.exists() is True


def test_remove_redundant_originals_dry_run(tmp_path: Path):
    scanner = FileScanner()
    jpg = tmp_path / "img.jpg"
    avif = tmp_path / "img.avif"
    jpg.write_text("jpg")
    avif.write_text("avif")

    folder_map = {"img": [jpg, avif]}

    deleted = scanner._remove_redundant_originals(folder_map, dry_run=True)

    assert deleted == 1
    assert jpg.exists() is True


def test_remove_redundant_originals_unlink_error(tmp_path: Path, monkeypatch):
    scanner = FileScanner()
    jpg = tmp_path / "bad.jpg"
    avif = tmp_path / "bad.avif"
    txt = tmp_path / "note.txt"
    jpg.write_text("jpg")
    avif.write_text("avif")
    txt.write_text("note")

    folder_map = {"bad": [jpg, avif], "note": [txt]}
    original_unlink = Path.unlink

    def fake_unlink(self: Path):
        if self.name == "bad.jpg":
            raise OSError("nope")
        return original_unlink(self)

    monkeypatch.setattr(Path, "unlink", fake_unlink)

    deleted = scanner._remove_redundant_originals(folder_map, dry_run=False)

    assert deleted == 0
    assert jpg.exists() is True


def test_scan_multiple_directories_triggers_cleanup(tmp_path: Path):
    scanner = FileScanner()
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()

    (first / "one.jpg").write_text("jpg")
    (first / "one.avif").write_text("avif")
    (second / "two.jpg").write_text("jpg")
    (second / "two.avif").write_text("avif")

    image_files, _, _ = scanner.scan(tmp_path, dry_run=True, delete_originals=True)

    assert len(image_files) == 2
    assert (first / "one.jpg").exists() is True
    assert (second / "two.jpg").exists() is True


def test_scan_deletes_redundant_original_when_subdir_sorts_between_siblings(tmp_path: Path):
    # A subdirectory can sort between two sibling files in the sorted walk
    # ("IMG.backup/" falls between "IMG.avif" and "IMG.heic"), which must not
    # prevent the redundant original from being detected and deleted.
    scanner = FileScanner()
    (tmp_path / "IMG.avif").write_text("avif")
    (tmp_path / "IMG.heic").write_text("heic")
    backup = tmp_path / "IMG.backup"
    backup.mkdir()
    (backup / "note.txt").write_text("x")

    image_files, _, other_files = scanner.scan(
        tmp_path,
        dry_run=False,
        delete_originals=True,
    )

    assert (tmp_path / "IMG.heic").exists() is False
    assert all(path.name != "IMG.heic" for path in image_files)
    assert any(path.name == "note.txt" for path in other_files)


def test_iter_files_returns_sorted_files_only(tmp_path: Path):
    nested = tmp_path / "nested"
    nested.mkdir()

    first = tmp_path / "b.txt"
    second = nested / "a.txt"
    first.write_text("b")
    second.write_text("a")

    files = list(FileScanner._iter_files(tmp_path))

    assert files == sorted([first, second])


def test_scan_logs_home_shortened_path(tmp_path: Path, monkeypatch):
    scanner = FileScanner()
    (tmp_path / "sample.jpg").write_text("jpg")
    logs = []

    monkeypatch.setattr(
        "src.scan.file_scanner.PathUtils.format_display_path",
        lambda _p: "~/Pictures/Mazda_RX-8",
    )
    scanner.logger = type("Logger", (), {"info": logs.append, "error": logs.append})()

    scanner.scan(tmp_path, dry_run=True, delete_originals=False)

    assert any("Scanning files in" in entry for entry in logs)
    assert any("~/Pictures/Mazda_RX-8" in entry for entry in logs)
