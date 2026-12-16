"""Command line: argument parsing, registry commands and the prediction run."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import NoReturn

import yaml

from . import VERSION, ahrd, checks, gaqet, pipeline, plan, preflight, registry, runner, utils
from .log import Logger, open_log, print_quote
from .registry import RegistryError, ToolSpec

REPO_ROOT = Path(__file__).resolve().parents[1]


# ── Arguments ────────────────────────────────────────────────────────────────
def build_parser() -> argparse.ArgumentParser:
    """Define the command-line interface."""
    ap = argparse.ArgumentParser(
        prog="PnakoGENES",
        description="Run one or several deep-learning ab initio gene predictors (Helixer, "
                    "Tiberius, ANNEVO, ...) on one genome, normalise the GFF3s, assess them "
                    "with GAQET and record full provenance.")
    ap.add_argument("--genome", type=Path, help="Genome FASTA (plain text)")
    ap.add_argument("--run", action="append", metavar="TOOL:VERSION:MODEL",
                    help="A prediction to run; repeat for several (e.g. --run "
                         "helixer:0.3.8:land_plant --run tiberius:2.0.9:angiosperms)")
    ap.add_argument("--reference_gff", action="append", metavar="LABEL=FILE",
                    help="An existing annotation to post-process and assess alongside the "
                         "predictions; repeatable")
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
    ap.add_argument("--check_tools", metavar="TOOL:VERSION[,...]",
                    help="Run the smoke checks of these tools (e.g. annevo:2.3.3,gaqet:1.17.6); "
                         "exit 0 if all pass, else 2")
    ap.add_argument("--check_registry", action="store_true",
                    help="Report registry paths that do not exist on this machine; exit")
    ap.add_argument("--allow_busy_gpu", action="store_true",
                    help="Run even if the GPU already has memory in use or load")
    ap.add_argument("--skip_softmask_check", action="store_true",
                    help="Do not stop when a soft-masking model gets an unmasked genome")
    ap.add_argument("--force", action="store_true",
                    help="Rerun every step even if its output already exists")
    ap.add_argument("--dry_run", action="store_true",
                    help="Validate inputs and print the command, then exit without running it")
    ap.add_argument("--disable_co2_tracking", action="store_true",
                    help="Disable carbon footprint tracking even if codecarbon is installed")
    ap.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    add_annotation_flags(ap)
    add_gaqet_flags(ap)
    return ap


def add_annotation_flags(ap: argparse.ArgumentParser) -> None:
    """Post-processing, micro-exon and pre-flight options."""
    ap.add_argument("--no_postprocess", action="store_true",
                    help="Do not post-process (AGAT); the raw output becomes the final GFF3")
    ap.add_argument("--microexon_max", type=int, default=6,
                    help="Internal exons of this length or shorter count as micro-exons "
                         "(default: 6)")
    ap.add_argument("--min_seqid_overlap", type=float, default=0.01,
                    help="Minimum fraction of a --reference_gff's sequence IDs that must be "
                         "in the genome (default: 0.01; 0.0 disables the check)")
    ap.add_argument("--skip_disk_check", action="store_true",
                    help="Run even if the free disk space looks too small")


def add_gaqet_flags(ap: argparse.ArgumentParser) -> None:
    """GAQET quality assessment options."""
    g = ap.add_argument_group("GAQET quality assessment (runs when a profile or config "
                              "is given)")
    g.add_argument("--gaqet_profile", help="Clade settings from the registry, e.g. embryophyta")
    g.add_argument("--gaqet_config", type=Path,
                   help="GAQET-style YAML with clade settings; overrides the profile")
    g.add_argument("--taxid", help="NCBI taxonomy ID for OMArk (overrides)")
    g.add_argument("--busco_lineages", help="BUSCO lineages, comma-separated (overrides)")
    g.add_argument("--detenga_db", help="DeTEnGA database, e.g. rexdb-plant (overrides)")
    g.add_argument("--skip_gaqet", help="Analyses to leave out, comma-separated, "
                                        "e.g. OMARK,PROTHOMOLOGY")
    g.add_argument("--no_gaqet", action="store_true", help="Predictions only, no GAQET")
    g.add_argument("--gaqet_threads", type=int, default=24,
                   help="Threads for GAQET (default: 24)")
    g.add_argument("--gaqet_version", help="GAQET version in the registry (default: highest)")
    g.add_argument("--plot_format", default="pdf",
                   help="GAQET_PLOT format(s): pdf, png, svg — comma-separated (default: pdf)")
    f = ap.add_argument_group("Functional annotation (AHRD, from GAQET's SwissProt and "
                              "TrEMBL searches)")
    f.add_argument("--ahrd", action="store_true",
                   help="Descriptions and GO terms with AHRD for every assessed annotation; "
                        "needs GAQET PROTHOMOLOGY against SWISSPROT and TREMBL")
    f.add_argument("--ahrd_version", help="AHRD version in the registry (default: highest)")
    f.add_argument("--ahrd_xmx", default="16g",
                   help="Java heap for AHRD, e.g. 32g (default: 16g)")


# ── Registry commands ────────────────────────────────────────────────────────
def fail(message: str) -> NoReturn:
    """Report a problem found before anything ran and exit 2."""
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(2)


def load_or_exit(path: Path | None) -> dict[str, dict[str, ToolSpec]]:
    """Load the registry, exiting with a clear message on error."""
    reg_path = path or registry.default_registry_path(REPO_ROOT)
    try:
        return registry.load_registry(reg_path)
    except (RegistryError, OSError, yaml.YAMLError) as exc:
        fail(str(exc))


def load_extras_or_exit(path: Path | None) -> registry.Extras:
    """Load the post-processing/GAQET sections, exiting with a clear message on error."""
    try:
        return registry.load_extras(path or registry.default_registry_path(REPO_ROOT))
    except (RegistryError, OSError, yaml.YAMLError) as exc:
        fail(str(exc))


def tool_targets(names: str, reg: dict[str, dict[str, ToolSpec]],
                 extras: registry.Extras) -> list[preflight.CheckTarget]:
    """Resolve 'tool:version,...' to check targets: a predictor, 'gaqet' or a step.

    A step matches by name or name prefix (agat → agat_gxf2gxf) and version.
    """
    targets: list[preflight.CheckTarget] = []
    for text in [t.strip() for t in names.split(",") if t.strip()]:
        tool, _, version = text.partition(":")
        tool = tool.lower()
        steps = [s for s in extras.steps.values()
                 if (s.name == tool or s.name.startswith(tool + "_")) and s.version == version]
        if version in reg.get(tool, {}):
            targets.append((f"{tool} {version}", reg[tool][version]))
        elif tool == "gaqet" and version in extras.gaqet:
            targets.append((f"gaqet {version}", extras.gaqet[version]))
        elif tool == "ahrd" and version in extras.ahrd:
            targets.append((f"ahrd {version}", extras.ahrd[version]))
        elif steps:
            targets.append((f"{tool} {version}", steps[0]))
        else:
            known = [f"{t}:{v}" for t in sorted(reg) for v in sorted(reg[t])]
            known += [f"gaqet:{v}" for v in sorted(extras.gaqet)]
            known += [f"ahrd:{v}" for v in sorted(extras.ahrd)]
            known += [f"{s.name.split('_')[0]}:{s.version}" for s in extras.steps.values()]
            raise utils.ValidationError(f"--check_tools: unknown '{text}'; known: "
                                        + ", ".join(known))
    return targets


def check_tools(names: str, reg: dict[str, dict[str, ToolSpec]], extras: registry.Extras,
                container_exe: str) -> int:
    """Run the named tools' smoke checks; print one line each; 0 if all pass, else 2."""
    try:
        targets = tool_targets(names, reg, extras)
    except utils.ValidationError as exc:
        print(f"ERROR: {exc}")
        return 2
    return report_checks(targets, container_exe)


def report_checks(targets: list[preflight.CheckTarget], container_exe: str) -> int:
    """Run checks without stopping at the first failure; print results; 0 or 2."""
    status = 0
    for label, spec in targets:
        missing = registry.missing_runtime_paths(spec) if isinstance(spec, ToolSpec) else []
        if missing:
            print(f"{label}: FAILED")
            for p in missing:
                print(f"    | not found: {p}")
            status = 2
            continue
        if not spec.check:
            print(f"{label}: no check")
            continue
        ok, tail = preflight.run_check(label, spec, container_exe, [str(registry.pnakogenes_home())]
                                       if registry.pnakogenes_home().exists() else [])
        print(f"{label}: {'OK' if ok else 'FAILED'}")
        for line in [] if ok else tail:
            print(f"    | {line}")
        status = status if ok else 2
    return status


def check_registry(reg: dict[str, dict[str, ToolSpec]], extras: registry.Extras,
                   container_exe: str = "singularity") -> int:
    """Print missing paths per tool version and in extras, then run every smoke check;
    0 if all is well, else 2."""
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
    targets = [(f"{t} {v}", s) for t in sorted(reg) for v, s in sorted(reg[t].items())]
    targets += [(f"{s.name} {s.version}", s) for s in extras.steps.values()]
    targets += [(f"gaqet {v}", q) for v, q in sorted(extras.gaqet.items())]
    if any(spec.check for _, spec in targets):
        print("smoke checks:")
        status = report_checks(targets, container_exe) or status
    return status


# ── Setup ────────────────────────────────────────────────────────────────────
def prepare(args: argparse.Namespace, reg: dict[str, dict[str, ToolSpec]],
            extras: registry.Extras) -> tuple[pipeline.Context, list[plan.Item], dict,
                                              gaqet.GaqetRun | None]:
    """Validate everything and resolve the items; raise ValidationError on any problem."""
    for flag in ("genome", "output"):
        if getattr(args, flag) is None:
            raise utils.ValidationError(f"--{flag} is required (see --help)")
    genome = args.genome.resolve()
    if not genome.exists():
        raise utils.ValidationError(f"--genome not found: {genome}")
    gpu = preflight.parse_gpu(args.gpu)
    base = args.output.resolve()
    results, workdir, logs = base / "results", base / "workdir", base / "logs"
    items = plan.build_items(args, reg, extras, genome, results, workdir)
    logger = Logger()
    info = checks.scan_genome(genome)
    logger.log(f"  Genome       : {len(info.seqids):,} sequences; soft-masked "
               f"{info.softmask_frac * 100:.1f}% of first {info.n_bases_scanned:,} bp")
    ctx = pipeline.Context(args, genome, info, results, workdir, logs, gpu, extras, logger)
    preflight.check_paths(items)
    preflight.check_softmasking(items, info, args.skip_softmask_check)
    preflight.check_references(items, info, args.min_seqid_overlap)
    grun = gaqet.from_args(args, extras, logger)
    ctx.ahrd = ahrd.from_args(args, extras, grun)
    ctx.binds = run_binds(items, genome, base, grun, ctx.ahrd)
    targets = preflight.check_targets(items, grun.qc if grun else None)
    if ctx.ahrd is not None:
        targets.append((f"ahrd {ctx.ahrd.spec.version}", ctx.ahrd.spec))
    preflight.run_checks(targets, args.container_exe, ctx.binds, logger)
    if any(i.kind == "prediction" for i in items):
        preflight.check_gpu(gpu, args.allow_busy_gpu, logger)
    disk = preflight.check_disk(items, args, genome, base, gaqet_factors(items, ctx, grun),
                                logger)
    return ctx, items, disk, grun


def run_binds(items: list[plan.Item], genome: Path, output: Path,
              grun: gaqet.GaqetRun | None, arun: ahrd.AhrdRun | None = None) -> list[str]:
    """Dirs to mount into containers; the output tree is created first so it can be bound."""
    utils.setup_output_dirs(output)
    dirs = [genome.parent, output, registry.pnakogenes_home()]
    dirs += [i.raw.parent for i in items if i.kind == "reference"]
    if grun is not None:
        dirs += [Path(p).parent for p in gaqet.db_paths(grun.settings)]
    if arun is not None:
        dirs.append(arun.goa_gaf.parent)
    return preflight.container_binds(dirs)


def gaqet_factors(items: list[plan.Item], ctx: pipeline.Context,
                  grun: gaqet.GaqetRun | None) -> list[float]:
    """Disk factor for every assessment that is not already done."""
    if grun is None:
        return []
    return [grun.qc.disk_factor for i in items if ctx.args.force or not gaqet.is_done(
        ctx.workdir / "gaqet" / i.label, grun.fingerprint)]


def log_gaqet_plan(grun: gaqet.GaqetRun | None, logger: Logger) -> None:
    """Log the GAQET version, analyses and settings fingerprint (or that it is off)."""
    if grun is None:
        logger.log("  GAQET        : off (give --gaqet_profile or --gaqet_config to assess)")
        return
    logger.log(f"  GAQET        : {grun.qc.version}; analyses "
               f"{', '.join(grun.settings['Analysis'])}")
    logger.log(f"  GAQET fingerprint: {grun.fingerprint[:16]}")


def log_ahrd_plan(arun: ahrd.AhrdRun | None, logger: Logger) -> None:
    """Log the AHRD version and GO file (or that it is off)."""
    if arun is None:
        logger.log("  AHRD         : off (give --ahrd for descriptions + GO terms)")
        return
    logger.log(f"  AHRD         : {arun.spec.version}; Java heap {arun.java_xmx}; "
               f"GO from {arun.goa_gaf}")


def log_plan(items: list[plan.Item], ctx: pipeline.Context) -> None:
    """Log every item and what will be run for it."""
    for n, item in enumerate(items, 1):
        steps = ", ".join(s.name for s in item.steps) or "none"
        ctx.logger.log(f"  [{n}] {item.short}  →  {item.final}")
        if item.kind == "prediction":
            cmd = pipeline.predictor_command(item, ctx, utils.partial_path(item.raw))
            ctx.logger.log(f"      predict : {' '.join(cmd)}")
        else:
            ctx.logger.log(f"      input   : {item.raw}")
        ctx.logger.log(f"      post-processing: {steps}")


def open_run_log(logs: Path, genome: Path) -> Logger:
    """logs/Run_PnakoGENES.<genome>.<date-time>.log, never overwriting an earlier one."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    label, n = f"{runner.genome_stem(genome)}.{stamp}", 1
    while (logs / f"Run_PnakoGENES.{label}.log").exists():
        n += 1
        label = f"{runner.genome_stem(genome)}.{stamp}-{n}"
    return open_log(logs, VERSION, label)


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
        sys.exit(check_registry(reg, extras, args.container_exe))
    if args.check_tools:
        sys.exit(check_tools(args.check_tools, reg, extras, args.container_exe))
    try:
        ctx, items, disk, grun = prepare(args, reg, extras)
        if args.dry_run:
            ctx.logger.banner("Dry run — nothing will be executed")
            log_plan(items, ctx)
            log_gaqet_plan(grun, ctx.logger)
            log_ahrd_plan(ctx.ahrd, ctx.logger)
            ctx.logger.log("  Exiting (--dry_run).")
            return
    except utils.ValidationError as exc:
        fail(str(exc))
    except (ValueError, OSError, yaml.YAMLError) as exc:      # unreadable input files
        fail(f"could not read an input file: {exc}")
    sys.exit(run_all(ctx, items, disk, grun))


def run_all(ctx: pipeline.Context, items: list[plan.Item], disk: dict,
            grun: gaqet.GaqetRun | None) -> int:
    """Run every queue, write the combined summary; return the exit code."""
    t_start = time.monotonic()
    utils.setup_output_dirs(ctx.results.parent)
    ctx.logger = open_run_log(ctx.logs, ctx.genome)
    ctx.logger.banner(f"PnakoGENES {VERSION} — {runner.genome_stem(ctx.genome)}")
    if ctx.args.force:
        ctx.logger.log("--force set: every step will rerun regardless of existing outputs")
    elif any(ctx.workdir.iterdir()):
        ctx.logger.log("Existing workdir found — resuming from checkpoints "
                       "(use --force to rerun all steps from scratch)")
    log_plan(items, ctx)
    log_gaqet_plan(grun, ctx.logger)
    log_ahrd_plan(ctx.ahrd, ctx.logger)
    tracker = utils.start_carbon_tracker(ctx.logs, runner.genome_stem(ctx.genome),
                                         ctx.args.disable_co2_tracking, ctx.gpu, ctx.logger)
    records = pipeline.prediction_queue(items, ctx)
    qc_summary = run_gaqet(records, items, ctx, grun)
    ahrd_summary = run_ahrd(records, items, ctx)
    emissions = utils.stop_carbon_tracker(tracker)
    path = pipeline.write_combined(records, ctx, {"disk": disk, "gaqet": qc_summary,
                                                  "ahrd": ahrd_summary}, t_start, emissions)
    pipeline.log_status_table(records, ctx.logger)
    ctx.logger.log(f"  Run summary  : {path}")
    ctx.logger.close()
    failed = (pipeline.any_failed(records) or qc_summary.get("plot_status") == "failed"
              or any(r["ahrd"].get("status") == "failed" for r in records))
    return 1 if failed else 0


def run_gaqet(records: list[dict], items: list[plan.Item], ctx: pipeline.Context,
              grun: gaqet.GaqetRun | None) -> dict:
    """GAQET queue, comparison table and plot; the 'gaqet' block of the summary."""
    if grun is None:
        for rec in records:
            rec["gaqet"] = {"status": "off"}
        return {"enabled": False}
    md5 = gaqet.db_checksums(grun.settings, ctx.workdir / "gaqet" / "db_checksums.json")
    pipeline.gaqet_queue(records, items, ctx, grun)
    formats = [f.strip().lstrip(".") for f in ctx.args.plot_format.split(",") if f.strip()]
    merged = pipeline.merge_and_plot(records, ctx, grun, formats)
    return {"enabled": True, "version": grun.qc.version, "runtime": grun.qc.runtime,
            "conda_env": grun.qc.conda_env, "image": grun.qc.image,
            "citation": grun.qc.citation, "settings": grun.settings,
            "fingerprint": grun.fingerprint, "db_md5": md5, **merged}


def run_ahrd(records: list[dict], items: list[plan.Item], ctx: pipeline.Context) -> dict:
    """AHRD on every annotation GAQET assessed; the 'ahrd' block of the summary."""
    arun = ctx.ahrd
    if arun is None:
        for rec in records:
            rec["ahrd"] = {"status": "off"}
        return {"enabled": False}
    ctx.logger.banner(f"Functional annotation — AHRD {arun.spec.version}")
    for rec, item in zip(records, items):
        status = rec.get("gaqet", {}).get("status")
        if status not in ("ran", "redone", "skipped"):
            rec["ahrd"] = {"status": "not_run"}
            continue
        rec["ahrd"] = ahrd.annotate(item.label, item.short, pipeline.gaqet_dir(item, ctx),
                                    status, ctx, arun)
    return {"enabled": True, "version": arun.spec.version, "conda_env": arun.spec.conda_env,
            "citation": arun.spec.citation, "java_xmx": arun.java_xmx,
            "goa_gaf": str(arun.goa_gaf), "fingerprint": arun.fingerprint}
