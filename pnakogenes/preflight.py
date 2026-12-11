"""Checks that run before anything else: registry paths, genome, GPU, references, disk."""

from __future__ import annotations

import argparse
import shutil
import tempfile
import os
from pathlib import Path

from . import checks, registry, runner, utils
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
        raise ValidationError("registry paths not found:\n  " + "\n  ".join(dict.fromkeys(missing))
                              + _install_hint(items, missing))


def _install_hint(items: list[Item], missing: list[str]) -> str:
    """When missing paths are under $PNAKOGENES_HOME, say how to install them."""
    home = registry.pnakogenes_home()
    if not any(Path(p).is_relative_to(home) for p in missing):
        return ""
    flags = dict.fromkeys(f"--{i.spec.tool} {i.spec.version}" for i in items
                          if i.kind == "prediction")
    return (f"\ntools not installed in {home}: run scripts/pnakogenes_install.sh "
            f"{' '.join(flags)}, or use --registry for another registry")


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


CheckTarget = tuple[str, "registry.ToolSpec | registry.StepSpec | registry.QcSpec"]
NO_USER_SITE = {"PYTHONNOUSERSITE": "1"}


def check_targets(items: list[Item], qc: registry.QcSpec | None) -> list[CheckTarget]:
    """Each distinct tool, post-processing step and GAQET a run uses, with its label."""
    targets: dict[str, object] = {}
    for item in items:
        if item.kind == "prediction":
            targets.setdefault(f"{item.spec.tool} {item.spec.version}", item.spec)
        for step in item.steps:
            targets.setdefault(f"{step.name} {step.version}", step)
    if qc is not None:
        targets.setdefault(f"gaqet {qc.version}", qc)
    return list(targets.items())


def run_check(label: str, spec: object, container_exe: str,
              binds: list[str] | tuple[str, ...]) -> tuple[bool, list[str]]:
    """Run one smoke check; return (passed, last lines of its output)."""
    values = {"tool_dir": getattr(spec, "tool_dir", None) or ""}
    cmd = runner.wrap_runtime(spec, runner.fill_template(spec.check, values), container_exe, binds)
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "check.log"
        rc = runner.run_logged(cmd, log, Path(tmp), None, NO_USER_SITE)
        return rc == 0, utils.tail_lines(log)


def install_hint(label: str) -> str:
    """How to install the tool behind a check label such as 'gaqet 1.17.6'."""
    name, _, version = label.partition(" ")
    if name.startswith("agat"):
        return ("run scripts/pnakogenes_install.sh with any tool "
                f"(AGAT {version} is installed with every tool)")
    return f"run scripts/pnakogenes_install.sh --{name} {version}"


def _not_installed(spec: object) -> list[str]:
    """Env or image paths under $PNAKOGENES_HOME that do not exist."""
    home = registry.pnakogenes_home()
    paths = [getattr(spec, "image", None)]
    env = getattr(spec, "conda_env", None)
    paths.append(env if env and "/" in env else None)
    return [p for p in paths
            if p and Path(os.path.realpath(p)).is_relative_to(home) and not Path(p).exists()]


def run_checks(targets: list[CheckTarget], container_exe: str,
               binds: list[str] | tuple[str, ...], logger: Logger) -> None:
    """Smoke-test every target that has a check; raise ValidationError on the first failure."""
    for label, spec in targets:
        missing = _not_installed(spec)
        if missing:
            raise ValidationError(f"{label} is not installed ({', '.join(missing)} not found): "
                                  + install_hint(label))
        if not spec.check:
            continue
        ok, tail = run_check(label, spec, container_exe, binds)
        if not ok:
            raise ValidationError(f"smoke check failed for {label} — the tool is not usable:\n  "
                                  + "\n  ".join(tail) + "\nTo reinstall: "
                                  + install_hint(label) + " --force")
        logger.log(f"  Check        : {label} OK")
