"""Batch processing engine.

Iterates over a list of input files, converts each negative with the
selected preset, saves the results, and reports progress through a
callback so the UI thread can update without blocking. Supports pause,
cancel, per-file error capture, and writes conversion_log.txt to the
output directory when the run finishes.
"""

from __future__ import annotations

import threading
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .image_converter import SUPPORTED_EXTENSIONS, convert_file


@dataclass
class BatchResult:
    """Outcome of a batch run."""

    total: int = 0
    succeeded: int = 0
    failed: int = 0
    cancelled: bool = False
    errors: list[tuple[str, str]] = field(default_factory=list)  # (file, reason)
    started_at: str = ""
    finished_at: str = ""


ProgressCallback = Callable[[int, int, str], None]


def collect_files(paths: list[Path]) -> list[Path]:
    """Expand a mix of files and folders into a sorted list of supported images."""
    files: list[Path] = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            files.extend(
                f for f in sorted(p.rglob("*"))
                if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
            )
        elif p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS:
            files.append(p)
    # De-duplicate while preserving order.
    seen: set[Path] = set()
    unique = []
    for f in files:
        if f not in seen:
            seen.add(f)
            unique.append(f)
    return unique


class BatchProcessor:
    """Runs a negative-to-positive batch conversion with pause/cancel support."""

    def __init__(
        self,
        files: list[Path],
        preset: dict,
        output_dir: Path,
        options: Optional[dict] = None,
    ):
        """Create a processor.

        Args:
            files: input image files (already expanded; see collect_files).
            preset: conversion preset dict.
            output_dir: directory where converted images are written.
            options: optional dict with keys:
                format: "jpeg" | "tiff" | "png" (default "jpeg")
                jpeg_quality: int 1-100 (default 90)
                suffix: filename suffix (default "_positive")
                subfolder: optional subfolder name inside output_dir
                overwrite: bool, overwrite existing outputs (default True)
                film_base: optional manually sampled film-base colour
                    [r, g, b] in 0..1, removed before inversion (None =
                    use the preset's own mask correction)
                tuning: optional user output adjustments dict (exposure,
                    contrast, gamma, saturation, white balance, gains)
                orientation: optional dict {"rotate", "mirror"} applied
                    to every converted image
                straighten: when True, auto-straighten (deskew +
                    perspective-correct) each scan before conversion
        """
        self.files = [Path(f) for f in files]
        self.preset = preset
        self.output_dir = Path(output_dir)
        opts = options or {}
        self.format: str = opts.get("format", "jpeg").lower()
        self.jpeg_quality: int = int(opts.get("jpeg_quality", 90))
        self.suffix: str = opts.get("suffix", "_positive")
        self.subfolder: str = opts.get("subfolder", "")
        self.overwrite: bool = bool(opts.get("overwrite", True))
        self.film_base = opts.get("film_base")
        self.tuning = opts.get("tuning")
        self.orientation = opts.get("orientation")
        self.straighten = bool(opts.get("straighten", False))

        self._pause_event = threading.Event()
        self._pause_event.set()  # set = running, cleared = paused
        self._cancel_event = threading.Event()

    # -- control ------------------------------------------------------------

    def pause(self) -> None:
        """Pause the run after the current file finishes."""
        self._pause_event.clear()

    def resume(self) -> None:
        """Resume a paused run."""
        self._pause_event.set()

    def cancel(self) -> None:
        """Cancel the run after the current file finishes."""
        self._cancel_event.set()
        self._pause_event.set()  # wake up if paused

    @property
    def is_paused(self) -> bool:
        """True while the processor is paused."""
        return not self._pause_event.is_set()

    # -- execution ----------------------------------------------------------

    def output_path_for(self, src: Path) -> Path:
        """Compute the destination path for one input file."""
        ext = {"jpeg": ".jpg", "tiff": ".tif", "png": ".png"}[self.format]
        target_dir = self.output_dir / self.subfolder if self.subfolder else self.output_dir
        return target_dir / f"{src.stem}{self.suffix}{ext}"

    def existing_outputs(self) -> list[Path]:
        """Return output paths that already exist (for overwrite confirmation)."""
        return [p for f in self.files if (p := self.output_path_for(f)).exists()]

    def run(self, progress_callback: Optional[ProgressCallback] = None) -> BatchResult:
        """Process all files; safe to call from a worker thread.

        Corrupt or unreadable files are logged and skipped — they never
        abort the batch. A conversion_log.txt is written to the output
        directory afterwards.
        """
        result = BatchResult(total=len(self.files))
        result.started_at = datetime.now().isoformat(timespec="seconds")

        target_dir = self.output_dir / self.subfolder if self.subfolder else self.output_dir
        target_dir.mkdir(parents=True, exist_ok=True)

        for i, src in enumerate(self.files, start=1):
            # Honour pause (poll so cancel can interrupt a long pause).
            while not self._pause_event.is_set():
                if self._cancel_event.is_set():
                    break
                time.sleep(0.1)
            if self._cancel_event.is_set():
                result.cancelled = True
                break

            if progress_callback:
                progress_callback(i, result.total, src.name)

            dest = self.output_path_for(src)
            try:
                if dest.exists() and not self.overwrite:
                    raise FileExistsError("output exists and overwrite is disabled")
                convert_file(
                    src, dest, self.preset,
                    fmt=self.format, jpeg_quality=self.jpeg_quality,
                    film_base=self.film_base, tuning=self.tuning,
                    orientation=self.orientation, straighten=self.straighten,
                )
                result.succeeded += 1
            except Exception as exc:  # noqa: BLE001 - per-file isolation by design
                result.failed += 1
                reason = f"{type(exc).__name__}: {exc}"
                result.errors.append((str(src), reason))
                traceback.format_exc()  # keep full trace computable if needed

        result.finished_at = datetime.now().isoformat(timespec="seconds")
        self._write_log(result)
        return result

    def _write_log(self, result: BatchResult) -> None:
        """Write conversion_log.txt into the output directory."""
        try:
            lines = [
                "Negative Lab Automator — conversion log",
                f"Started:  {result.started_at}",
                f"Finished: {result.finished_at}",
                f"Total: {result.total}  Succeeded: {result.succeeded}  "
                f"Failed: {result.failed}  Cancelled: {result.cancelled}",
                f"Format: {self.format}  Quality: {self.jpeg_quality}",
                "",
            ]
            if result.errors:
                lines.append("Errors:")
                lines.extend(f"  {f}: {reason}" for f, reason in result.errors)
            log_path = self.output_dir / "conversion_log.txt"
            log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            pass  # logging must never crash the batch
