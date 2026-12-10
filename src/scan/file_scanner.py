"""File scanner for identifying images, videos, and other files in directory trees."""

from pathlib import Path
from typing import Dict, List, Set, Tuple

from PIL import Image

from ..core.logger_config import LoggerConfig
from ..utils.path_utils import PathUtils


class FileScanner:
    """Scans directories for images, videos, and other files."""

    # Supported image formats for conversion. .avif is only added when the output
    # format is not AVIF itself (see __init__), so AVIF sources are not re-encoded.
    IMAGE_EXTENSIONS: Set[str] = {
        ".jpg",
        ".jpeg",
        ".png",
        ".bmp",
        ".gif",
        ".tiff",
        ".tif",
        ".webp",
        ".heic",
        ".heif",
    }

    # Supported video formats for compression
    VIDEO_EXTENSIONS: Set[str] = {
        ".mp4",
        ".mov",
        ".avi",
        ".mkv",
        ".m4v",
        ".wmv",
        ".flv",
        ".webm",
        ".mpeg",
        ".mpg",
        ".3gp",
    }

    # Formats that may hold an animation; animated files are copied, not converted,
    # since conversion would keep only the first frame.
    ANIMATABLE_EXTENSIONS: Set[str] = {".gif", ".avif"}

    def __init__(self, image_format: str = "avif"):
        """
        Initialize the file scanner.

        Args:
            image_format: Image output format ('avif' or 'jpg'). When it is not
                'avif', existing .avif files are also treated as convertible images,
                originals are never deleted, and an original is preferred over an
                .avif with the same name in the same folder.
        """
        self.logger = LoggerConfig.get_logger(__name__)
        self.image_format = image_format
        self.convertible_image_extensions: Set[str] = set(self.IMAGE_EXTENSIONS)
        if image_format != "avif":
            self.convertible_image_extensions.add(".avif")

    @staticmethod
    def _iter_files(source_path: Path):
        """Yield files under source_path in stable order."""
        for file_path in sorted(source_path.rglob("*")):
            if file_path.is_file():
                yield file_path

    def _categorize_file(
        self,
        file_path: Path,
        image_files: List[Path],
        video_files: List[Path],
        other_files: List[Path],
    ) -> None:
        """Categorize file by extension."""
        file_ext = file_path.suffix.lower()
        if file_ext in self.convertible_image_extensions:
            if file_ext in self.ANIMATABLE_EXTENSIONS and self._is_animated(file_path):
                other_files.append(file_path)
            else:
                image_files.append(file_path)
            return
        if file_ext in self.VIDEO_EXTENSIONS:
            video_files.append(file_path)
            return
        other_files.append(file_path)

    def _is_animated(self, file_path: Path) -> bool:
        """Return True when an image (GIF, AVIF) contains multiple frames."""
        try:
            with Image.open(file_path) as image:
                return (
                    bool(getattr(image, "is_animated", False)) or getattr(image, "n_frames", 1) > 1
                )
        except Exception as exc:
            self.logger.debug(f"Could not inspect animation state {file_path.name}: {str(exc)}")
            return False

    def _log_deleted_summary(self, deleted_count: int, dry_run: bool) -> None:
        """Log summary for deleted or would-be-deleted originals."""
        if dry_run:
            self.logger.info(
                f"[yellow]Would delete {deleted_count} original image(s) "
                f"with existing AVIF versions[/yellow]"
            )
            return
        self.logger.info(
            f"[green]Deleted {deleted_count} original image(s) with existing AVIF versions[/green]"
        )

    def scan(
        self, source_path: Path, dry_run: bool = False, delete_originals: bool = True
    ) -> Tuple[List[Path], List[Path], List[Path]]:
        """
        Scan source folder for all files, categorizing them as images, videos, or other files.
        For AVIF output, also removes original images if AVIF versions already exist
        (single-pass). For other outputs, originals are kept and the AVIF is skipped.

        Args:
            source_path: Path to the source directory
            dry_run: If True, only report what would be deleted without actually deleting
            delete_originals: If True, delete originals when AVIF exists (AVIF output only)

        Returns:
            Tuple of (image_files, video_files, other_files) as lists of Path objects
        """
        source_display = PathUtils.format_display_path(source_path)
        self.logger.info(f"[cyan]Scanning files in:[/cyan] {source_display}")

        image_files: List[Path] = []
        video_files: List[Path] = []
        other_files: List[Path] = []
        deleted_count = 0
        # Deleting an original in favor of its AVIF only makes sense when AVIF is the output.
        cleanup = delete_originals and self.image_format == "avif"

        # Group files by their parent directory for redundant original detection.
        # Keying by parent (rather than tracking directory transitions during the
        # walk) keeps detection correct regardless of iteration order: a
        # subdirectory can sort between two sibling files in the sorted walk, which
        # would otherwise split a directory's files across separate groups.
        dir_maps: Dict[Path, Dict[str, List[Path]]] = {}

        for file_path in self._iter_files(source_path):
            # Build per-directory folder map for redundant original detection
            if cleanup:
                folder_map = dir_maps.setdefault(file_path.parent, {})
                folder_map.setdefault(file_path.stem, []).append(file_path)

            self._categorize_file(file_path, image_files, video_files, other_files)

        # Process each directory's grouped files
        if cleanup:
            for folder_map in dir_maps.values():
                deleted_count += self._remove_redundant_originals(folder_map, dry_run)

        # Remove deleted files from image_files list
        if deleted_count > 0:
            image_files = [f for f in image_files if f.exists()]
            self._log_deleted_summary(deleted_count, dry_run)

        if self.image_format != "avif":
            image_files = self._drop_superseded_avifs(image_files, other_files)

        self.logger.info(
            f"[green]Found:[/green] {len(image_files)} images to convert, "
            f"{len(video_files)} videos to compress, "
            f"{len(other_files)} other files to copy"
        )

        return image_files, video_files, other_files

    def _drop_superseded_avifs(
        self, image_files: List[Path], other_files: List[Path]
    ) -> List[Path]:
        """
        Drop .avif files that sit next to an original with the same name.

        Both would map to the same output file, so the original (higher quality
        source) wins and the AVIF is left out of the output.

        Args:
            image_files: Images queued for conversion
            other_files: Files queued for copying (may hold animated originals)

        Returns:
            image_files without the superseded AVIF files
        """
        originals = {
            (f.parent, f.stem)
            for f in image_files + other_files
            if f.suffix.lower() in self.IMAGE_EXTENSIONS
        }
        kept: List[Path] = []
        for file_path in image_files:
            if (
                file_path.suffix.lower() == ".avif"
                and (file_path.parent, file_path.stem) in originals
            ):
                self.logger.info(
                    f"[yellow]Skipping:[/yellow] {file_path.name} (original with the same "
                    f"name is used instead)"
                )
                continue
            kept.append(file_path)
        return kept

    def _remove_redundant_originals(
        self, folder_map: Dict[str, List[Path]], dry_run: bool = False
    ) -> int:
        """
        Remove original images that have AVIF versions in the same folder.

        Args:
            folder_map: Dictionary mapping file stems to lists of file paths
            dry_run: If True, only report what would be deleted without actually deleting

        Returns:
            Number of files deleted (or that would be deleted in dry-run mode)
        """
        deleted_count = 0

        for _stem, files in folder_map.items():
            avif_file = next((f for f in files if f.suffix.lower() == ".avif"), None)
            if avif_file is None:
                continue

            for original in files:
                if original.suffix.lower() == ".gif" and self._is_animated(original):
                    continue
                if original.suffix.lower() in self.IMAGE_EXTENSIONS:
                    if dry_run:
                        self.logger.info(
                            f"[yellow]Would delete:[/yellow] {original.name} "
                            f"(AVIF version exists: {avif_file.name})"
                        )
                        deleted_count += 1
                    else:
                        try:
                            original.unlink()
                            deleted_count += 1
                            self.logger.info(
                                f"[red]Deleted:[/red] {original.name} "
                                f"(AVIF version exists: {avif_file.name})"
                            )
                        except OSError as exc:
                            self.logger.error(
                                f"[red]Failed to delete {original.name}:[/red] {str(exc)}"
                            )

        return deleted_count
