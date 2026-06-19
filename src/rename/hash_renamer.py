"""Rename converted media (and their XMP sidecars) to random UUID names."""

import uuid
from pathlib import Path
from typing import Dict, List

from ..core.logger_config import LoggerConfig
from ..scan.file_scanner import FileScanner
from ..utils.path_utils import PathUtils


class HashRenamer:
    """Renames media files and their XMP sidecars to random UUID base names.

    Operates in place on the converted output tree, preserving folder structure:
    each media file is renamed within its own directory and any paired XMP sidecar
    is renamed to share the new UUID base. Other (non-media) files are left
    untouched. Adapted from the standalone ``photo-hash-rename`` tool.
    """

    # Media we rename: converted images (.avif), passthrough originals, and videos.
    MEDIA_EXTENSIONS = FileScanner.IMAGE_EXTENSIONS | FileScanner.VIDEO_EXTENSIONS | {".avif"}

    def __init__(self):
        """Initialize the hash renamer."""
        self.logger = LoggerConfig.get_logger(__name__)

    def rename(self, root: Path, dry_run: bool = False) -> Dict[str, int]:
        """
        Rename all media files (and XMP sidecars) under ``root`` to random UUIDs.

        Args:
            root: Output directory to rename in place
            dry_run: If True, log planned renames without touching disk

        Returns:
            Stats dict with ``renamed``, ``sidecars``, and ``failed`` counts
        """
        stats = {"renamed": 0, "sidecars": 0, "failed": 0}

        if not root.exists():
            return stats

        media_files = [
            path
            for path in sorted(root.rglob("*"))
            if path.is_file() and path.suffix.lower() in self.MEDIA_EXTENSIONS
        ]

        for media in media_files:
            try:
                self._rename_group(media, dry_run, stats)
            except OSError as exc:
                self.logger.error(f"[red]Failed to rename {media.name}:[/red] {str(exc)}")
                stats["failed"] += 1

        self._log_summary(stats, dry_run)
        return stats

    def _rename_group(self, media: Path, dry_run: bool, stats: Dict[str, int]) -> None:
        """Rename a single media file and its sidecars to a shared UUID base."""
        sidecars = self._find_sidecars(media)
        ext_lower = media.suffix.lower().lstrip(".")
        directory = media.parent

        full_xmp_name = (media.name + ".xmp").lower()
        base_xmp_name = media.with_suffix(".xmp").name.lower()
        has_full_xmp = any(s.name.lower() == full_xmp_name for s in sidecars)
        has_base_xmp = any(s.name.lower() == base_xmp_name for s in sidecars)

        new_base = self._pick_free_base(directory, ext_lower, has_full_xmp, has_base_xmp)
        new_media = directory / f"{new_base}.{ext_lower}"

        display = PathUtils.format_display_path(media)
        self.logger.info(f"[cyan]{display}[/cyan] → {new_media.name}")
        if not dry_run:
            media.rename(new_media)
        stats["renamed"] += 1

        for sidecar in sidecars:
            if sidecar.name.lower() == full_xmp_name:
                new_xmp = directory / f"{new_base}.{ext_lower}.xmp"
            else:
                new_xmp = directory / f"{new_base}.xmp"
            if not dry_run:
                sidecar.rename(new_xmp)
            stats["sidecars"] += 1

    @staticmethod
    def _find_sidecars(media: Path) -> List[Path]:
        """Return existing XMP sidecars for a media file (both naming conventions)."""
        candidates = [
            media.with_name(media.name + ".xmp"),  # photo.jpg.xmp
            media.with_suffix(".xmp"),  # photo.xmp
        ]
        by_lower = {p.name.lower(): p for p in media.parent.iterdir() if p.is_file()}

        found: List[Path] = []
        seen: set = set()
        for candidate in candidates:
            actual = by_lower.get(candidate.name.lower())
            if actual is not None and actual != media and actual not in seen:
                found.append(actual)
                seen.add(actual)
        return found

    def _pick_free_base(
        self, directory: Path, ext_lower: str, has_full_xmp: bool, has_base_xmp: bool
    ) -> str:
        """Pick a UUID base such that none of the group's target paths exist."""
        while True:
            base = uuid.uuid4().hex
            if not self._group_conflicts(directory, base, ext_lower, has_full_xmp, has_base_xmp):
                return base

    @staticmethod
    def _group_conflicts(
        directory: Path, base: str, ext_lower: str, has_full_xmp: bool, has_base_xmp: bool
    ) -> bool:
        """Return True if any target path for the given base already exists."""
        if (directory / f"{base}.{ext_lower}").exists():
            return True
        if has_full_xmp and (directory / f"{base}.{ext_lower}.xmp").exists():
            return True
        if has_base_xmp and (directory / f"{base}.xmp").exists():
            return True
        return False

    def _log_summary(self, stats: Dict[str, int], dry_run: bool) -> None:
        """Log a one-line summary of the renaming pass."""
        prefix = "Would rename" if dry_run else "Renamed"
        self.logger.info(
            f"[green]{prefix} {stats['renamed']} media file(s) and "
            f"{stats['sidecars']} sidecar(s) to UUIDs[/green]"
        )
