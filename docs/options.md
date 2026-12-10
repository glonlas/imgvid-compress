# Options and Usage

## Core Commands

| Command | Description |
|---|---|
| `make install` | Install runtime environment (`uv`, `.venv`, app deps, FFmpeg check/install) |
| `make install-dev` | Install development dependencies |
| `make convert FOLDER=...` | Run conversion pipeline |
| `make dry-run FOLDER=...` | Preview without writing converted outputs |
| `make test` | Run unit tests with coverage gate |
| `make quality` | Run lint + complexity + tests |
| `make help` | Print command and option help |

## Conversion Variables

| Variable | Default | Description |
|---|---|---|
| `FOLDER` | required | Source folder path (supports `~`) |
| `MODE` | `all` | `all`, `images`, or `videos` |
| `QUALITY` | `85` | Image quality (`0..100`) |
| `IMAGE_FORMAT` | `avif` | Image output format: `avif` (smaller) or `jpg` (most compatible). With `jpg`, existing `.avif` files are converted too, originals are never deleted, and when `photo.avif` sits next to its original (e.g. `photo.heic`), the original is used and the AVIF is skipped |
| `VIDEO_CODEC` | `h265` | `h265` or `av1` |
| `VIDEO_CRF` | `28` | CRF quality (`h265: 0..51`, `av1: 0..63`) |
| `VIDEO_PRESET` | `medium` | Preset (`ultrafast` ... `veryslow`) |
| `FORCE` | off | `1` to reconvert existing outputs |
| `KEEP_ORIGINALS` | off | `1` to keep originals even when AVIF exists (AVIF output only) |
| `STRIP_EXIF` | off | `1` to strip embedded EXIF/metadata (keeps date sidecar + file timestamps) |
| `HASH_RENAME` | off | `1` to rename converted media + sidecars to random UUIDs |
| `VERBOSE` | off | `1` for debug-level logs |

## Common Usage

```bash
# Basic conversion
make convert FOLDER=/path/to/media

# Preview only
make dry-run FOLDER=/path/to/media

# Only images
make convert FOLDER=/path/to/media MODE=images

# Only videos
make convert FOLDER=/path/to/media MODE=videos

# Convert images to JPEG instead of AVIF
make convert FOLDER=/path/to/media IMAGE_FORMAT=jpg

# AV1 with custom quality and preset
make convert FOLDER=/path/to/media VIDEO_CODEC=av1 VIDEO_CRF=35 VIDEO_PRESET=slow

# Strip EXIF and hash-rename outputs (compress + anonymize in one pass)
make convert FOLDER=/path/to/media STRIP_EXIF=1 HASH_RENAME=1

# Force reconversion of everything
make convert FOLDER=/path/to/media FORCE=1
```

## Anonymization Options

| Option | Effect |
|---|---|
| `STRIP_EXIF=1` | Drops embedded EXIF from images and global/container metadata (GPS, device, creation time) from videos. The `.xmp` date sidecar and filesystem timestamps are still preserved. |
| `HASH_RENAME=1` | Renames each converted image/video plus its paired `.xmp` sidecar to a shared random UUID. Non-media files keep their names. Runs as the final phase, in place on the output tree. |

These compose with each other and with all conversion options. Both operate only on
the `_compressed` output folder; the source tree is never modified.

> `HASH_RENAME=1` is **not resume-safe**: because it randomizes output names, the
> skip/resume logic can no longer match a source to its existing output, so a re-run
> reconverts and re-hashes everything (creating duplicates). Use it against a clean
> destination or as a one-shot final pass. A runtime warning is printed when a
> pre-existing output is detected.

## Direct Python CLI

```bash
uv run python -m src.main /path/to/media
uv run python -m src.main /path/to/media --help
```

## Safety and Resume Notes

- Re-running conversion is safe: validators skip already-valid outputs.
- Output is written to `<source>_compressed`, leaving source tree untouched.
- Use `--dry-run`/`make dry-run` before first large run.
