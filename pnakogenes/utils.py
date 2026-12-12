"""Shared helpers: directories, checkpoints, checksums, resources, carbon, JSON."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import resource
import shutil
import subprocess
from pathlib import Path

from .log import Logger


class ValidationError(Exception):
    """A problem found before anything ran; the CLI reports it and exits 2."""


# ── Paths and checkpoints ────────────────────────────────────────────────────
def setup_output_dirs(base: Path) -> tuple[Path, Path, Path]:
    """Create and return (results, workdir, logs)."""
    dirs = (base / "results", base / "workdir", base / "logs")
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def partial_path(final: Path) -> Path:
    """Where a step writes before its output is known to be complete.

    The extension is kept (x.gff3 → x.partial.gff3) because some tools, e.g.
    Tiberius, choose the output format from the file extension.
    """
    return final.with_name(f"{final.stem}.partial{final.suffix}")


def promote(final: Path) -> None:
    """Atomically move the finished partial file onto its final name."""
    os.replace(partial_path(final), final)


def discard_partial(final: Path) -> bool:
    """Delete a partial file left by an interrupted run; True if there was one."""
    part = partial_path(final)
    if part.exists():
        part.unlink()
        return True
    return False


# ── Checksums and versions ───────────────────────────────────────────────────
def tail_lines(path: Path, n: int = 15) -> list[str]:
    """The last n non-empty lines of a text file ([] if it is missing)."""
    if not path.exists():
        return []
    with path.open(errors="replace") as fh:
        lines = [ln.rstrip() for ln in fh if ln.strip()]
    return lines[-n:]


def log_failure(logger: Logger, what: str, rc: int, log: Path) -> None:
    """Log a FAILED line and the end of the tool's log, so the cause is in the run log."""
    logger.log(f"  {what} FAILED (exit {rc}) — see {log}")
    tail = tail_lines(log)
    if tail:
        logger.log(f"  last {len(tail)} lines of {log.name}:")
        for line in tail:
            logger.log(f"    | {line}")


def file_digest(path: Path, algorithm: str = "sha256") -> str:
    """Hex digest of a file, read in 8 MiB chunks."""
    h = hashlib.new(algorithm)
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(8 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def path_digest(path: Path, algorithm: str = "sha256") -> str:
    """Digest of a file, or of a folder: every file's relative path and content, sorted."""
    if not path.is_dir():
        return file_digest(path, algorithm)
    h = hashlib.new(algorithm)
    for f in sorted(p for p in path.rglob("*") if p.is_file()):
        h.update(f.relative_to(path).as_posix().encode() + b"\0")
        h.update(file_digest(f, algorithm).encode())
    return h.hexdigest()


def gpu_description(index: int | None) -> str:
    """Name, driver and memory of the GPU used, for the provenance record."""
    smi = shutil.which("nvidia-smi")
    if index is None or smi is None:
        return "none"
    out = subprocess.run([smi, f"--id={index}", "--query-gpu=name,driver_version,memory.total",
                          "--format=csv,noheader"], capture_output=True, text=True, check=False)
    return out.stdout.strip() or "unknown"


# ── Resources, carbon, summary ───────────────────────────────────────────────
def peak_memory_mb() -> float:
    """Peak RSS of this process and its finished children, in MB."""
    usage = max(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
    return usage / (1024 * 1024) if platform.system() == "Darwin" else usage / 1024


def start_carbon_tracker(logs_dir: Path, prefix: str, disabled: bool, gpu: int | None,
                         logger: Logger) -> object | None:
    """Start codecarbon if installed and not disabled; return the tracker or None.

    Only the GPU used by the run is measured (gpu_ids); CPU and RAM are measured
    for the whole machine, so on a busy shared server the figure is an upper bound.
    """
    if disabled:
        logger.log("  Carbon footprint tracking disabled (--disable_co2_tracking)")
        return None
    try:
        from codecarbon import EmissionsTracker
    except ImportError:
        logger.log("  codecarbon not installed — carbon tracking skipped "
                   "(conda install -c conda-forge codecarbon)")
        return None
    tracker = EmissionsTracker(output_dir=str(logs_dir), output_file=f"{prefix}.emissions.csv",
                               project_name="PnakoGENES", log_level="warning",
                               gpu_ids=[gpu] if gpu is not None else [])
    tracker.start()
    logger.log(f"  codecarbon tracker started (GPU measured: {'none' if gpu is None else gpu})")
    return tracker


def stop_carbon_tracker(tracker: object | None) -> float | None:
    """Stop the tracker and return kg CO2eq, or None."""
    if tracker is None:
        return None
    try:
        return tracker.stop()
    except Exception:  # codecarbon failures must never fail the run
        return None


def write_json(path: Path, data: dict) -> None:
    """Write data as indented JSON with a trailing newline."""
    with open(path, "w") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
