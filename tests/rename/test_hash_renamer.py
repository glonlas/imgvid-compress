from pathlib import Path
from types import SimpleNamespace

from src.rename.hash_renamer import HashRenamer


def test_rename_missing_root_returns_zero_stats(tmp_path: Path):
    renamer = HashRenamer()

    stats = renamer.rename(tmp_path / "does-not-exist")

    assert stats == {"renamed": 0, "sidecars": 0, "failed": 0}


def test_rename_media_with_base_xmp_sidecar(tmp_path: Path):
    renamer = HashRenamer()
    media = tmp_path / "photo.avif"
    sidecar = tmp_path / "photo.xmp"
    media.write_bytes(b"img")
    sidecar.write_text("xmp")

    stats = renamer.rename(tmp_path)

    assert stats == {"renamed": 1, "sidecars": 1, "failed": 0}
    assert not media.exists()
    assert not sidecar.exists()

    avif_files = list(tmp_path.glob("*.avif"))
    xmp_files = list(tmp_path.glob("*.xmp"))
    assert len(avif_files) == 1
    assert len(xmp_files) == 1
    # Media and its base-style sidecar share the new UUID base.
    assert avif_files[0].stem == xmp_files[0].stem


def test_rename_media_with_full_xmp_sidecar(tmp_path: Path):
    renamer = HashRenamer()
    media = tmp_path / "photo.jpg"
    sidecar = tmp_path / "photo.jpg.xmp"
    media.write_bytes(b"img")
    sidecar.write_text("xmp")

    stats = renamer.rename(tmp_path)

    assert stats == {"renamed": 1, "sidecars": 1, "failed": 0}
    new_media = next(tmp_path.glob("*.jpg"))
    assert (tmp_path / f"{new_media.name}.xmp").exists()


def test_rename_media_with_both_sidecar_styles(tmp_path: Path):
    renamer = HashRenamer()
    media = tmp_path / "photo.jpg"
    full_sidecar = tmp_path / "photo.jpg.xmp"
    base_sidecar = tmp_path / "photo.xmp"
    media.write_bytes(b"img")
    full_sidecar.write_text("full")
    base_sidecar.write_text("base")

    stats = renamer.rename(tmp_path)

    assert stats == {"renamed": 1, "sidecars": 2, "failed": 0}
    new_media = next(tmp_path.glob("*.jpg"))
    assert (tmp_path / f"{new_media.name}.xmp").exists()
    assert (tmp_path / f"{new_media.stem}.xmp").exists()


def test_rename_leaves_non_media_untouched(tmp_path: Path):
    renamer = HashRenamer()
    note = tmp_path / "note.txt"
    note.write_text("keep")

    stats = renamer.rename(tmp_path)

    assert stats == {"renamed": 0, "sidecars": 0, "failed": 0}
    assert note.exists()


def test_rename_preserves_folder_structure(tmp_path: Path):
    renamer = HashRenamer()
    subdir = tmp_path / "sub"
    subdir.mkdir()
    media = subdir / "clip.mp4"
    media.write_bytes(b"vid")

    renamer.rename(tmp_path)

    renamed = list(subdir.glob("*.mp4"))
    assert len(renamed) == 1
    assert renamed[0].parent == subdir


def test_rename_dry_run_does_not_touch_disk(tmp_path: Path):
    renamer = HashRenamer()
    media = tmp_path / "photo.avif"
    sidecar = tmp_path / "photo.xmp"
    media.write_bytes(b"img")
    sidecar.write_text("xmp")

    stats = renamer.rename(tmp_path, dry_run=True)

    assert stats == {"renamed": 1, "sidecars": 1, "failed": 0}
    assert media.exists()
    assert sidecar.exists()


def test_rename_counts_failures(tmp_path: Path, monkeypatch):
    renamer = HashRenamer()
    media = tmp_path / "photo.avif"
    media.write_bytes(b"img")

    def fake_rename(self: Path, _target):
        raise OSError("cannot rename")

    monkeypatch.setattr(Path, "rename", fake_rename)

    stats = renamer.rename(tmp_path)

    assert stats["failed"] == 1
    assert stats["renamed"] == 0


def test_pick_free_base_retries_on_collision(tmp_path: Path, monkeypatch):
    renamer = HashRenamer()
    (tmp_path / "aaaa.avif").write_bytes(b"existing")

    values = iter([SimpleNamespace(hex="aaaa"), SimpleNamespace(hex="bbbb")])
    monkeypatch.setattr("src.rename.hash_renamer.uuid.uuid4", lambda: next(values))

    base = renamer._pick_free_base(tmp_path, "avif", has_full_xmp=False, has_base_xmp=False)

    assert base == "bbbb"


def test_group_conflicts_media_exists(tmp_path: Path):
    (tmp_path / "x.avif").write_bytes(b"data")

    assert HashRenamer._group_conflicts(tmp_path, "x", "avif", False, False) is True


def test_group_conflicts_full_xmp_exists(tmp_path: Path):
    (tmp_path / "x.jpg.xmp").write_text("xmp")

    assert HashRenamer._group_conflicts(tmp_path, "x", "jpg", True, False) is True


def test_group_conflicts_base_xmp_exists(tmp_path: Path):
    (tmp_path / "x.xmp").write_text("xmp")

    assert HashRenamer._group_conflicts(tmp_path, "x", "jpg", False, True) is True


def test_group_conflicts_no_conflict(tmp_path: Path):
    assert HashRenamer._group_conflicts(tmp_path, "free", "avif", True, True) is False


def test_find_sidecars_returns_empty_when_none(tmp_path: Path):
    media = tmp_path / "photo.avif"
    media.write_bytes(b"img")

    assert HashRenamer._find_sidecars(media) == []
