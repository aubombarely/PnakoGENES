"""Command line: argument parsing, registry commands and the prediction run."""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import VERSION, checks, registry, runner, utils
from .log import Logger, open_log, print_quote
from .registry import ModelSpec, RegistryError, ToolSpec

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Run:
    """Everything one prediction needs, resolved from the arguments."""
    spec: ToolSpec
    model: ModelSpec
    genome: Path
    gpu: int | None
    results: Path
    workdir: Path
    logs: Path
    output: Path
    label: str


# ── Arguments ────────────────────────────────────────────────────────────────
def build_parser() -> argparse.ArgumentParser:
    """Define the command-line interface."""
    ap = argparse.ArgumentParser(
        prog="PnakoGENES",
        description="Run a deep-learning ab initio gene predictor (Helixer, Tiberius, "
                    "ANNEVO, ...) chosen by tool, version and model from a registry, "
                    "and record full provenance.")
    ap.add_argument("--genome", type=Path, help="Genome FASTA (plain text)")
    ap.add_argument("--tool", help="Predictor name, e.g. helixer, tiberius, annevo")
    ap.add_argument("--tool_version", help="Predictor version as listed by --list, e.g. 0.3.8")
    ap.add_argument("--model", help="Model name as listed by --list, e.g. vertebrate")
    ap.add_argument("--gpu", help="GPU index to use (e.g. 0), or 'none' to run without a GPU")
    ap.add_argument("--output", type=Path, help="Output directory (results/, workdir/, logs/)")
    ap.add_argument("--species", help="Species name written into the GFF3 where the tool "
                                      "supports it (default: genome file stem)")
    ap.add_argument("--threads", type=int, default=8, help="CPU threads for tools that use "
                                                           "them (default: 8)")
    ap.add_argument("--registry", type=Path, help="Registry YAML (default: $PNAKOGENES_REGISTRY "
                                                  "or registry/salvia.yaml)")
    ap.add_argument("--container_exe", default="singularity",
                    help="Container executable (default: singularity)")
    ap.add_argument("--list", action="store_true", help="List tools, versions and models; exit")
    ap.add_argument("--check_registry", action="store_true",
                    help="Report registry paths that do not exist on this machine; exit")
    ap.add_argument("--allow_busy_gpu", action="store_true",
                    help="Run even if the GPU already has memory in use or load")
    ap.add_argument("--skip_softmask_check", action="store_true",
                    help="Do not stop when a soft-masking model gets an unmasked genome")
    ap.add_argument("--force", action="store_true",
                    help="Rerun even if the output already exists")
    ap.add_argument("--dry_run", action="store_true",
                    help="Validate inputs and print the command, then exit without running it")
    ap.add_argument("--disable_co2_tracking", action="store_true",
                    help="Disable carbon footprint tracking even if codecarbon is installed")
    ap.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    return ap


def parse_gpu(value: str | None) -> int | None:
    """'none' → None, a non-negative integer → int; exit otherwise."""
    if value is None:
        sys.exit("ERROR: --gpu is required (an index such as 0, or 'none')")
    if value.lower() == "none":
        return None
    if not value.isdigit():
        sys.exit(f"ERROR: --gpu must be an index such as 0 or 'none', got '{value}'")
    return int(value)


# ── Registry commands ────────────────────────────────────────────────────────
def load_or_exit(path: Path | None) -> dict[str, dict[str, ToolSpec]]:
    """Load the registry, exiting with a clear message on error."""
    reg_path = path or registry.default_registry_path(REPO_ROOT)
    try:
        return registry.load_registry(reg_path)
    except (RegistryError, OSError) as exc:
        sys.exit(f"ERROR: {exc}")


def load_extras_or_exit(path: Path | None) -> registry.Extras:
    """Load the post-processing/GAQET sections, exiting with a clear message on error."""
    try:
        return registry.load_extras(path or registry.default_registry_path(REPO_ROOT))
    except (RegistryError, OSError) as exc:
        sys.exit(f"ERROR: {exc}")


def check_registry(reg: dict[str, dict[str, ToolSpec]], extras: registry.Extras) -> int:
    """Print missing paths per tool version and in extras; 0 if all exist, else 2."""
    extra_missing = registry.extra_missing_paths(extras)
    print(f"post-processing, GAQET and profiles: {'OK' if not extra_missing else 'MISSING'}")
    for p in extra_missing:
        print(f"    not found: {p}")
    status = 2 if extra_missing else 0
    for tool in sorted(reg):
        for ver, spec in sorted(reg[tool].items()):
            missing = registry.missing_paths(spec)
            print(f"{tool} {ver}: {'OK' if not missing else 'MISSING'}")
            for p in missing:
                print(f"    not found: {p}")
            status = 2 if missing else status
    return status


# ── Run setup ────────────────────────────────────────────────────────────────
def prepare_run(args: argparse.Namespace, reg: dict[str, dict[str, ToolSpec]]) -> Run:
    """Resolve the specs, validate inputs and create the output layout."""
    for flag in ("genome", "tool", "tool_version", "model", "output"):
        if getattr(args, flag) is None:
            sys.exit(f"ERROR: --{flag} is required (see --help, or --list for choices)")
    try:
        spec, model = registry.resolve(reg, args.tool, args.tool_version, args.model)
    except RegistryError as exc:
        sys.exit(f"ERROR: {exc}")
    genome = args.genome.resolve()
    utils.validate_inputs([("--genome", genome)])
    gpu = parse_gpu(args.gpu)
    results, workdir, logs = utils.setup_output_dirs(args.output.resolve())
    output = results / runner.output_name(genome, spec, model)
    label = output.name.removesuffix(f".{spec.output_format}")
    return Run(spec, model, genome, gpu, results, workdir, logs, output, label)


def build_command(args: argparse.Namespace, run: Run) -> list[str]:
    """Fill the registry template and wrap it for the tool's runtime."""
    species = args.species or runner.genome_stem(run.genome)
    values = runner.substitutions(run.spec, run.model, run.genome, run.output,
                                  species, args.threads)
    try:
        inner = runner.fill_template(run.spec.command + run.model.extra_args, values)
    except KeyError as exc:
        sys.exit(f"ERROR: {exc.args[0]}")
    return runner.wrap_runtime(run.spec, inner, args.container_exe)


def preflight(args: argparse.Namespace, run: Run, logger: Logger) -> checks.GenomeInfo:
    """Genome, soft-masking, registry-path and GPU checks; exit on failure."""
    missing = registry.missing_paths_for(run.spec, run.model)
    if missing:
        sys.exit("ERROR: registry paths not found:\n  " + "\n  ".join(missing))
    info = checks.scan_genome(run.genome)
    logger.log(f"  Genome       : {len(info.seqids):,} sequences; soft-masked "
               f"{info.softmask_frac * 100:.1f}% of first {info.n_bases_scanned:,} bp")
    problem = checks.softmask_problem(info, run.model.softmasking)
    if problem and not args.skip_softmask_check:
        sys.exit(f"ERROR: {problem}")
    if run.gpu is not None:
        usable, desc = checks.gpu_status(run.gpu)
        logger.log(f"  GPU          : {desc}")
        if not usable and not (args.allow_busy_gpu and "BUSY" in desc):
            sys.exit(f"ERROR: {desc}. Choose another --gpu or pass --allow_busy_gpu.")
    return info


# ── Run ──────────────────────────────────────────────────────────────────────
def log_plan(run: Run, cmd: list[str], logger: Logger) -> None:
    """Log what will run."""
    logger.log(f"  Tool         : {run.spec.tool} {run.spec.version} ({run.spec.runtime})")
    logger.log(f"  Model        : {run.model.name} — {run.model.description}")
    logger.log(f"  Genome       : {run.genome}")
    logger.log(f"  GPU          : {'none' if run.gpu is None else run.gpu}")
    logger.log(f"  Output       : {run.output}")
    logger.log(f"  Command      : {' '.join(cmd)}")


def execute(run: Run, cmd: list[str], info: checks.GenomeInfo, logger: Logger) -> dict:
    """Run the predictor and check its output; return the result record."""
    tool_log = run.logs / f"{run.label}.tool.log"
    started = datetime.now().isoformat(timespec="seconds")
    t0 = time.monotonic()
    rc = runner.run_predictor(cmd, run.gpu, tool_log, cwd=run.workdir)
    record = {"start": started, "end": datetime.now().isoformat(timespec="seconds"),
              "runtime_s": round(time.monotonic() - t0, 1), "exit_code": rc,
              "tool_log": str(tool_log)}
    if rc != 0 or not run.output.exists() or run.output.stat().st_size == 0:
        logger.log(f"  FAILED (exit {rc}) — see {tool_log}")
        return record | {"status": "failed"}
    summary = checks.gff_summary(run.output)
    foreign = checks.foreign_seqids(summary["seqids"], info.seqids)
    if foreign:
        logger.log(f"  WARNING: {len(foreign)} seqIDs in the output are not in the genome, "
                   f"e.g. {', '.join(foreign[:3])}")
    counts = summary["feature_counts"]
    logger.log(f"  Done: {counts.get('gene', 0):,} genes, {counts.get('mRNA', 0):,} mRNAs")
    return record | {"status": "ok", "feature_counts": counts,
                     "n_output_seqids": len(summary["seqids"]), "foreign_seqids": foreign}


def provenance(args: argparse.Namespace, run: Run, cmd: list[str],
               info: checks.GenomeInfo, logger: Logger) -> dict:
    """Checksums and versions that identify exactly what ran."""
    logger.log("  Computing checksums for the provenance record")
    image = run.spec.image
    return {
        "tool": run.spec.tool, "tool_version": run.spec.version, "runtime": run.spec.runtime,
        "image": image, "image_sha256": utils.file_digest(Path(image)) if image else None,
        "conda_env": run.spec.conda_env, "tool_dir": run.spec.tool_dir,
        "model": run.model.name, "model_description": run.model.description,
        "model_params": run.model.params,
        "model_files": {k: {"path": v, "md5": utils.file_digest(Path(v), "md5")}
                        for k, v in run.model.files.items()},
        "genome": str(run.genome), "genome_sha256": utils.file_digest(run.genome),
        "genome_n_seqs": len(info.seqids),
        "genome_softmask_frac": round(info.softmask_frac, 4),
        "gpu": run.gpu, "gpu_description": utils.gpu_description(run.gpu),
        "threads": args.threads, "command": cmd, "citation": run.spec.citation,
    }


def finish(run: Run, prov: dict, result: dict, t_start: float,
           emissions: float | None) -> Path:
    """Write results/<label>.run_summary.json and return its path."""
    summary = {"date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
               "version": VERSION, "output": str(run.output), **prov, "result": result,
               "resource_usage": {"wall_clock_s": round(time.monotonic() - t_start, 1),
                                  "peak_mem_mb": round(utils.peak_memory_mb(), 1),
                                  "emissions_kg_CO2eq": emissions}}
    path = run.results / f"{run.label}.run_summary.json"
    utils.write_json(path, summary)
    return path


# ── Main ─────────────────────────────────────────────────────────────────────
def main(argv: list[str] | None = None) -> None:
    """Entry point."""
    print_quote()
    args = build_parser().parse_args(argv)
    reg = load_or_exit(args.registry)
    extras = load_extras_or_exit(args.registry)
    if args.list:
        print("\n".join(registry.format_listing(reg) + registry.format_extras(extras)))
        return
    if args.check_registry:
        sys.exit(check_registry(reg, extras))
    run = prepare_run(args, reg)
    cmd = build_command(args, run)
    if args.dry_run:
        logger = Logger()
        logger.banner("Dry run — nothing will be executed")
        log_plan(run, cmd, logger)
        for path in registry.missing_paths_for(run.spec, run.model):
            logger.log(f"  WARNING: registry path not found on this machine: {path}")
        logger.log("  Exiting (--dry_run).")
        return
    sys.exit(predict(args, run, cmd))


def predict(args: argparse.Namespace, run: Run, cmd: list[str]) -> int:
    """Run one prediction end to end; return the process exit code."""
    t_start = time.monotonic()
    logger = open_log(run.logs, VERSION, run.label)
    logger.banner(f"PnakoGENES {VERSION} — {run.label}")
    if utils.checkpoint(run.output, run.spec.tool, args.force, logger):
        logger.close()
        return 0
    if args.force:
        logger.log("--force set: the prediction will rerun even if its output exists")
    log_plan(run, cmd, logger)
    info = preflight(args, run, logger)
    tracker = utils.start_carbon_tracker(run.logs, run.label, args.disable_co2_tracking,
                                         run.gpu, logger)
    logger.banner(f"Module 1 — {run.spec.tool} prediction")
    result = execute(run, cmd, info, logger)
    emissions = utils.stop_carbon_tracker(tracker)
    prov = provenance(args, run, cmd, info, logger)
    path = finish(run, prov, result, t_start, emissions)
    logger.log(f"  Run summary  : {path}")
    logger.close()
    return 0 if result["status"] == "ok" else 1
