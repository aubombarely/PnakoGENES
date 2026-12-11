"""Checks that run before anything else: registry paths, genome, GPU, references, disk."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from . import checks, registry
from .log import Logger
from .plan import Item
from .utils import ValidationError


def parse_gpu(value: str | None) -> int | None:
    """'none' → None, a non-negative integer → int."""
    if value is None:
        raise ValidationError("--gpu is required (an index such as 0, or 'none')")
    if value.lower() == "none":
        return None
    if not value.isdigit():
        raise ValidationError(f"--gpu must be an index such as 0 or 'none', got '{value}'")
    return int(value)


def check_paths(items: list[Item]) -> None:
    """Every image, tool dir, model file and step image the items need exists."""
    missing: list[str] = []
    for item in items:
        if item.kind == "prediction":
            missing += registry.missing_paths_for(item.spec, item.model)
        missing += [s.image for s in item.steps if s.image and not Path(s.image).exists()]
    if missing:
        raise ValidationError("registry paths not found:\n  " + "\n  ".join(dict.fromkeys(missing)))


def check_softmasking(items: list[Item], info: checks.GenomeInfo, skip: bool) -> None:
    """Soft-masking models refuse an unmasked genome (unless --skip_softmask_check)."""
    for item in items:
        if item.kind == "prediction" and not skip:
            problem = checks.softmask_problem(info, item.model.softmasking)
            if problem:
                raise ValidationError(f"{item.short}: {problem}")


def check_gpu(gpu: int | None, allow_busy: bool, logger: Logger, strict: bool = True) -> None:
    """Stop (strict) or warn when the GPU is missing or busy."""
    if gpu is None:
        return
    usable, desc = checks.gpu_status(gpu)
    logger.log(f"  GPU          : {desc}")
    if usable or (allow_busy and "BUSY" in desc):
        return
    if strict:
        raise ValidationError(f"{desc}. Choose another --gpu or pass --allow_busy_gpu.")
    logger.log(f"  WARNING: {desc}; continuing")


def check_references(items: list[Item], info: checks.GenomeInfo, min_frac: float) -> None:
    """Each reference annotation must share seqIDs with the genome."""
    for item in (i for i in items if i.kind == "reference"):
        ref_ids = checks.gff_summary(item.raw)["seqids"]
        frac = checks.seqid_overlap(ref_ids, info.seqids)
        if frac >= min_frac:
            continue
        shared = len(ref_ids & info.seqids)
        raise ValidationError(
            f"{item.short}: only {shared:,} / {len(ref_ids):,} ({frac * 100:.2f}%) of its "
            f"sequence IDs are in the genome.\n\n"
            f"  --reference_gff IDs (first 3): {', '.join(sorted(ref_ids)[:3])}\n"
            f"  --genome IDs        (first 3): {', '.join(sorted(info.seqids)[:3])}\n\n"
            "Likely cause: ID format mismatch, or an annotation of another assembly.\n"
            "Fix: use an annotation of this assembly, or rename its sequence IDs.\n"
            "To skip this check: --min_seqid_overlap 0.0")


def _existing_parent(path: Path) -> Path:
    """The nearest existing directory at or above path (for disk_usage)."""
    while not path.exists():
        path = path.parent
    return path


def check_disk(items: list[Item], args: argparse.Namespace, genome: Path, output: Path,
               extra_factors: list[float], logger: Logger) -> dict:
    """Estimate the workdir space needed and compare it with the free space."""
    factors = [i.spec.disk_factor for i in items if i.kind == "prediction"
               and (args.force or not i.final.exists())] + extra_factors
    needed = checks.estimate_disk_bytes(genome.stat().st_size, factors)
    free = shutil.disk_usage(_existing_parent(output)).free
    verdict = checks.disk_verdict(needed, free)
    gb = 1024 ** 3
    msg = f"disk space: about {needed / gb:.1f} GB needed, {free / gb:.1f} GB free"
    logger.log(f"  Disk         : {msg} ({verdict})")
    if args.skip_disk_check:
        verdict = "skipped"
    elif verdict == "stop":
        raise ValidationError(f"not enough {msg} on {_existing_parent(output)}. Free space, "
                              "choose another --output, or pass --skip_disk_check.")
    elif verdict == "warn":
        logger.log("  WARNING: free space is within 20% of the estimate")
    return {"needed_bytes": needed, "free_bytes": free, "verdict": verdict}


def container_binds(dirs: list[Path]) -> list[str]:
    """Existing dirs to mount into containers: resolved, deduplicated, nested ones dropped.

    Apptainer refuses to bind a path that does not exist, so missing dirs are left out.
    """
    found = sorted({d.resolve() for d in dirs if d.exists()})
    kept: list[Path] = []
    for d in found:
        if not any(d == k or k in d.parents for k in kept):
            kept.append(d)
    return [str(d) for d in kept]
