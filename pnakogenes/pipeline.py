"""The queues: predict → post-process each item, then the combined summary."""

from __future__ import annotations

import argparse
import json
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import VERSION, checks, gaqet, manifest, postprocess, preflight, runner, utils
from .log import Logger
from .plan import Item
from .registry import Extras, pnakogenes_home


@dataclass
class Context:
    """What every item of one invocation shares."""
    args: argparse.Namespace
    genome: Path
    info: checks.GenomeInfo
    results: Path
    workdir: Path
    logs: Path
    gpu: int | None
    extras: Extras
    logger: Logger
    cache: dict = field(default_factory=dict)    # e.g. the genome checksum, computed once
    binds: list[str] = field(default_factory=list)   # host dirs mounted into containers
    ahrd: object = None                      # ahrd.AhrdRun when --ahrd is given


# ── Commands ─────────────────────────────────────────────────────────────────
def tool_tmpdir(item: Item, ctx: Context) -> Path:
    """Scratch folder for the predictor ({tmpdir}): workdir/tmp/<label>."""
    return ctx.workdir / "tmp" / item.label


def predictor_command(item: Item, ctx: Context, output: Path) -> list[str]:
    """Fill the predictor's registry template and wrap it for its runtime."""
    species = ctx.args.species or runner.genome_stem(ctx.genome)
    values = runner.substitutions(item.spec, item.model, ctx.genome, output,
                                  species, ctx.args.threads, tool_tmpdir(item, ctx))
    try:
        inner = runner.fill_template(item.spec.command + item.model.extra_args, values)
    except KeyError as exc:
        raise utils.ValidationError(exc.args[0]) from exc
    return runner.wrap_runtime(item.spec, inner, ctx.args.container_exe, ctx.binds)


# ── Per-item state on disk ───────────────────────────────────────────────────
def summary_path(item: Item, ctx: Context) -> Path:
    """results/<label>.run_summary.json."""
    return ctx.results / f"{item.label}.run_summary.json"


def previous_summary(item: Item, ctx: Context) -> dict:
    """The item's summary from an earlier invocation, or {}."""
    path = summary_path(item, ctx)
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def clean_item(item: Item) -> None:
    """--force: remove the item's outputs and leftovers (never a reference input)."""
    utils.discard_partial(item.final)
    item.final.unlink(missing_ok=True)
    if item.kind == "prediction":
        utils.discard_partial(item.raw)
        item.raw.unlink(missing_ok=True)


STALE = "annotation_changed"    # flag file: the annotation changed after it was assessed


def gaqet_dir(item: Item, ctx: Context) -> Path:
    """GAQET Basedir of an item (workdir/gaqet/<label>)."""
    return ctx.workdir / "gaqet" / item.label


# ── Prediction ───────────────────────────────────────────────────────────────
def predict_raw(item: Item, ctx: Context) -> dict:
    """Produce item.raw through a partial file; return the predictor record."""
    redone = utils.discard_partial(item.raw)
    if not redone and item.raw.exists() and item.raw.stat().st_size > 0:
        ctx.logger.log(f"  [checkpoint] {item.short} — {item.raw.name} already exists, "
                       "skipping the prediction")
        return {"status": "skipped"}
    if redone:
        ctx.logger.log(f"  [{item.short}] incomplete output from an earlier run removed; "
                       "predicting again")
    item.raw.parent.mkdir(parents=True, exist_ok=True)
    part = utils.partial_path(item.raw)
    cmd = predictor_command(item, ctx, part)
    tool_log = ctx.logs / f"{item.label}.tool.log"
    ctx.logger.log(f"  [{item.short}] {' '.join(cmd)}")
    started, t0 = datetime.now().isoformat(timespec="seconds"), time.monotonic()
    tmp = tool_tmpdir(item, ctx)
    shutil.rmtree(tmp, ignore_errors=True)        # leftovers of a crashed run
    tmp.mkdir(parents=True)
    try:
        rc = runner.run_predictor(cmd, ctx.gpu, tool_log, cwd=ctx.workdir)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)    # a tool's scratch can be tens of GB
    record = {"start": started, "end": datetime.now().isoformat(timespec="seconds"),
              "runtime_s": round(time.monotonic() - t0, 1), "exit_code": rc,
              "tool_log": str(tool_log), "command": cmd}
    if rc != 0 or not part.exists() or part.stat().st_size == 0:
        utils.log_failure(ctx.logger, f"[{item.short}] prediction", rc, tool_log)
        return record | {"status": "failed"}
    utils.promote(item.raw)
    return record | {"status": "redone" if redone else "ran"}


def final_is_current(item: Item, ctx: Context, old: dict) -> bool:
    """The final GFF3 exists and was made with the current post-processing steps."""
    return (item.final.exists() and item.final.stat().st_size > 0
            and old.get("postprocess_steps") == [s.name for s in item.steps])


def input_digest(item: Item, ctx: Context) -> str:
    """sha256 of a reference's input file, computed once per invocation."""
    key = f"input:{item.raw}"
    if key not in ctx.cache:
        ctx.cache[key] = utils.file_digest(item.raw)
    return ctx.cache[key]


def inputs_changed(item: Item, ctx: Context, old: dict) -> str | None:
    """Why an earlier result no longer matches its inputs, or None."""
    if not old:
        return None
    if old.get("genome_sha256") not in (None, genome_sha256(ctx)):
        return "the genome file changed"
    if item.kind == "reference" and old.get("input_sha256") not in (None, input_digest(item, ctx)):
        return "the reference annotation changed"
    return None


def predict_item(item: Item, ctx: Context) -> dict:
    """Run (or skip) prediction and post-processing for one item; write its summary."""
    old = previous_summary(item, ctx)
    changed = inputs_changed(item, ctx, old)
    if changed:
        ctx.logger.log(f"  [{item.short}] input changed since the last run ({changed}); "
                       "redoing it")
    if ctx.args.force or changed:
        clean_item(item)
        shutil.rmtree(gaqet_dir(item, ctx), ignore_errors=True)
    rec = {"short": item.short, "label": item.label, "kind": item.kind,
           "final": str(item.final), "annotation_changed": False,
           "predictor": old.get("predictor", {}), "postprocess": old.get("postprocess", {})}
    if final_is_current(item, ctx, old):
        ctx.logger.log(f"  [checkpoint] {item.short} — {item.final.name} already exists, skipping")
        rec |= {"predict_status": "skipped" if item.kind == "prediction" else "n/a",
                "postprocess_status": "skipped"}
        return finalize(item, ctx, rec)
    if item.kind == "prediction":
        pred = predict_raw(item, ctx)
        rec["predict_status"] = pred["status"]
        if pred["status"] != "skipped":
            rec["predictor"] = pred
        if pred["status"] == "failed":
            return finalize(item, ctx, rec | {"postprocess_status": "not_run"})
    else:
        rec["predict_status"] = "n/a"
    rec |= postprocess_item(item, ctx, had_final=item.final.exists())
    return finalize(item, ctx, rec)


def postprocess_item(item: Item, ctx: Context, had_final: bool) -> dict:
    """Run the post-processing steps; 'redone' when an outdated final is replaced."""
    if had_final:
        ctx.logger.log(f"  [{item.short}] post-processing changed since the last run; "
                       "redoing it from the raw annotation")
        item.final.unlink()
    if gaqet_dir(item, ctx).is_dir():          # its assessment is now stale, even after a crash
        (gaqet_dir(item, ctx) / STALE).touch()
    post = postprocess.run_steps(item, ctx.workdir, ctx.logs, ctx.args.container_exe,
                                 ctx.logger, threads=ctx.args.threads, binds=ctx.binds)
    ok = post["status"] == "ran"
    status = ("redone" if had_final else "ran") if ok else "failed"
    return {"postprocess_status": status, "postprocess": post, "annotation_changed": ok}


# ── Per-item results and provenance ──────────────────────────────────────────
def genome_sha256(ctx: Context) -> str:
    """Checksum of the genome, computed once per invocation."""
    if "genome_sha256" not in ctx.cache:
        ctx.logger.log("  Computing the genome checksum for the provenance record")
        ctx.cache["genome_sha256"] = utils.file_digest(ctx.genome)
    return ctx.cache["genome_sha256"]


def provenance(item: Item, ctx: Context) -> dict:
    """Checksums and versions identifying exactly what produced the item."""
    common = {"genome": str(ctx.genome), "genome_sha256": genome_sha256(ctx),
              "genome_n_seqs": len(ctx.info.seqids),
              "genome_softmask_frac": round(ctx.info.softmask_frac, 4)}
    if item.kind == "reference":
        return common | {"input": str(item.raw), "input_sha256": input_digest(item, ctx)}
    spec, model = item.spec, item.model
    return common | {
        "tool": spec.tool, "tool_version": spec.version, "runtime": spec.runtime,
        "image": spec.image,
        "image_sha256": utils.file_digest(Path(spec.image)) if spec.image else None,
        "conda_env": spec.conda_env, "tool_dir": spec.tool_dir,
        "model": model.name, "model_description": model.description,
        "model_params": model.params,
        "model_files": {k: {"path": v, "md5": utils.path_digest(Path(v), "md5")}
                        for k, v in model.files.items()},
        "gpu": ctx.gpu, "gpu_description": utils.gpu_description(ctx.gpu),
        "threads": ctx.args.threads, "citation": spec.citation,
        "install": manifest.entry(pnakogenes_home(), spec.tool, spec.version)}


def annotation_stats(item: Item, ctx: Context) -> dict:
    """Feature counts (raw and final), micro-exons and foreign seqIDs of the final GFF3."""
    stats: dict = {"feature_counts_raw": None, "feature_counts_final": None,
                   "microexons": None, "foreign_seqids": []}
    if item.raw.exists():
        stats["feature_counts_raw"] = checks.gff_summary(item.raw)["feature_counts"]
    if not item.final.exists():
        return stats
    summary = checks.gff_summary(item.final)
    micro = checks.microexon_stats(item.final, ctx.args.microexon_max)
    foreign = checks.foreign_seqids(summary["seqids"], ctx.info.seqids)
    if foreign:
        ctx.logger.log(f"  WARNING: {len(foreign)} seqIDs in {item.final.name} are not in the "
                       f"genome, e.g. {', '.join(foreign[:3])}")
    stats |= {"feature_counts_final": summary["feature_counts"], "foreign_seqids": foreign,
              "microexons": {"n_transcripts": micro.n_transcripts,
                             "n_microexon_transcripts": micro.n_microexon_transcripts,
                             "pct": round(micro.pct, 2), "max_len": ctx.args.microexon_max,
                             "feature_used": micro.feature_used}}
    return stats


def finalize(item: Item, ctx: Context, rec: dict) -> dict:
    """Add stats and provenance, write results/<label>.run_summary.json, return rec."""
    ok = item.final.exists() and "failed" not in (rec["predict_status"],
                                                  rec["postprocess_status"])
    rec["postprocess_steps"] = [s.name for s in item.steps] if ok else None
    rec |= annotation_stats(item, ctx)
    counts = rec["feature_counts_final"] or {}
    if ok:
        ctx.logger.log(f"  [{item.short}] {counts.get('gene', 0):,} genes, "
                       f"{counts.get('mRNA', 0):,} mRNAs; micro-exon transcripts: "
                       f"{rec['microexons']['n_microexon_transcripts']:,}")
    rec["result"] = {"status": "ok" if ok else "failed",
                     "exit_code": rec["predictor"].get("exit_code"),
                     "feature_counts": counts}
    summary = {"date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "version": VERSION,
               "output": str(item.final), **provenance(item, ctx), **rec}
    rec["summary"] = str(summary_path(item, ctx))
    utils.write_json(summary_path(item, ctx), summary)
    return rec


# ── Queue and combined summary ───────────────────────────────────────────────
def prediction_queue(items: list[Item], ctx: Context) -> list[dict]:
    """Predict and post-process every item in order; a failure never stops the queue."""
    records = []
    for n, item in enumerate(items, 1):
        ctx.logger.banner(f"Annotation {n}/{len(items)} — {item.short}")
        records.append(predict_item(item, ctx))
    return records


STATUS_KEYS = ("predict_status", "postprocess_status")


def any_failed(records: list[dict]) -> bool:
    """True if any step of any item failed."""
    return any(r.get(k) == "failed" for r in records for k in STATUS_KEYS) or any(
        r.get("gaqet", {}).get("status") == "failed" for r in records)


def log_status_table(records: list[dict], logger: Logger) -> None:
    """One line per item with the status of each step."""
    logger.banner("Status")
    logger.log(f"  {'ANNOTATION':<40} {'PREDICT':<9} {'POSTPROC':<9} GAQET")
    for r in records:
        gaqet = r.get("gaqet", {}).get("status", "off")
        logger.log(f"  {r['short']:<40} {r['predict_status']:<9} "
                   f"{r['postprocess_status']:<9} {gaqet}")


def write_combined(records: list[dict], ctx: Context, extra: dict, t_start: float,
                   emissions: float | None) -> Path:
    """results/<genome>.pnakogenes.run_summary.json for the whole invocation."""
    keep = ("short", "label", "kind", "final", "summary", "predict_status",
            "postprocess_status", "annotation_changed", "postprocess_steps",
            "feature_counts_final", "microexons", "gaqet", "ahrd")
    summary = {"date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "version": VERSION,
               "genome": str(ctx.genome), "genome_sha256": genome_sha256(ctx),
               "items": [{k: r[k] for k in keep if k in r} for r in records], **extra,
               "resource_usage": {"wall_clock_s": round(time.monotonic() - t_start, 1),
                                  "peak_mem_mb": round(utils.peak_memory_mb(), 1),
                                  "emissions_kg_CO2eq": emissions}}
    path = ctx.results / f"{runner.genome_stem(ctx.genome)}.pnakogenes.run_summary.json"
    utils.write_json(path, summary)
    return path


# ── GAQET queue ──────────────────────────────────────────────────────────────
def _rerun_reason(basedir: Path, rec: dict, grun: gaqet.GaqetRun, force: bool) -> str | None:
    """None to skip; '' for a first run; otherwise why the assessment is redone."""
    marker = basedir / gaqet.DONE
    stale = rec["annotation_changed"] or (basedir / STALE).exists()
    if gaqet.is_done(basedir, grun.fingerprint) and not stale and not force:
        return None
    if marker.exists():
        if force:
            return "forced"
        return "annotation changed" if stale else "settings changed"
    return "incomplete" if basedir.exists() and any(basedir.iterdir()) else ""


def assess_item(item: Item, rec: dict, ctx: Context, grun: gaqet.GaqetRun,
                cuda: str) -> dict:
    """Run (or skip) GAQET on one final annotation."""
    basedir = gaqet_dir(item, ctx)
    copy = ctx.results / f"{item.label}.GAQET.stats.tsv"
    reason = _rerun_reason(basedir, rec, grun, ctx.args.force)
    old_stats = gaqet.find_stats(basedir, item.short) if basedir.is_dir() else None
    old_failed = gaqet.failed_columns(old_stats) if old_stats is not None else []
    if old_failed and reason in (None, "incomplete"):
        reason = f"an analysis FAILED last time ({', '.join(old_failed)})"
    if reason is None:
        if old_stats is not None:
            ctx.logger.log(f"  [checkpoint] {item.short} — GAQET already done with these "
                           "settings")
            shutil.copyfile(old_stats, copy)
            return {"status": "skipped", "stats": str(copy), "fingerprint": grun.fingerprint}
        reason = "incomplete"
    if reason:
        ctx.logger.log(f"  [{item.short}] GAQET again: {reason}")
    shutil.rmtree(basedir, ignore_errors=True)
    basedir.mkdir(parents=True)
    copy.unlink(missing_ok=True)
    config = gaqet.write_config(item.short, grun.settings, ctx.genome, item.final, basedir,
                                ctx.args.gaqet_threads)
    cmd = gaqet.command(grun.qc, config, item.short, ctx.args.container_exe, ctx.binds,
                        gaqet.interproscan_dir(grun.settings))
    log = ctx.logs / f"{item.label}.GAQET.log"
    ctx.logger.log(f"  [{item.short}] {' '.join(cmd)}")
    t0 = time.monotonic()
    rc = runner.run_logged(cmd, log, basedir, cuda)
    stats = gaqet.find_stats(basedir, item.short)
    rec_g = {"reason": reason or None, "runtime_s": round(time.monotonic() - t0, 1),
             "exit_code": rc, "log": str(log), "fingerprint": grun.fingerprint}
    if rc != 0 or stats is None:
        utils.log_failure(ctx.logger, f"[{item.short}] GAQET", rc, log)
        return rec_g | {"status": "failed", "stats": None}
    failed = gaqet.failed_columns(stats)
    if not failed:            # a FAILED analysis leaves it unfinished: the next run redoes it
        gaqet.mark_done(basedir, grun.fingerprint)
    shutil.copyfile(stats, copy)
    return rec_g | {"status": "redone" if reason else "ran", "stats": str(copy),
                    "failed_analyses": failed}


def gaqet_queue(records: list[dict], items: list[Item], ctx: Context,
                grun: gaqet.GaqetRun) -> None:
    """Assess every final annotation, one after another (adds rec['gaqet'])."""
    ctx.logger.banner(f"Quality assessment — GAQET {grun.qc.version}")
    preflight.check_gpu(ctx.gpu, ctx.args.allow_busy_gpu, ctx.logger, strict=False)
    cuda = "" if ctx.gpu is None else str(ctx.gpu)
    for rec, item in zip(records, items):
        if not item.final.exists() or rec["postprocess_status"] in ("failed", "not_run"):
            rec["gaqet"] = {"status": "not_run"}
            continue
        rec["gaqet"] = assess_item(item, rec, ctx, grun, cuda)


def merge_and_plot(records: list[dict], ctx: Context, grun: gaqet.GaqetRun,
                   formats: list[str]) -> dict:
    """Comparison table of every assessed annotation, then GAQET_PLOT per format."""
    stem = runner.genome_stem(ctx.genome)
    rows = [(r["short"], Path(r["gaqet"]["stats"]),
             {"n_transcripts": r["microexons"]["n_transcripts"],
              "n_microexon_transcripts": r["microexons"]["n_microexon_transcripts"],
              "pct_microexon_transcripts": r["microexons"]["pct"]})
            for r in records if r["gaqet"].get("status") in ("ran", "redone", "skipped")]
    if not rows:
        return {"comparison": None, "plots": [], "plot_status": "not_run"}
    table = ctx.results / f"{stem}.GAQET.comparison.tsv"
    plot_input = ctx.workdir / "gaqet" / f"{stem}.plot_input.tsv"
    gaqet.merge_tables(rows, table, plot_input)
    ctx.logger.log(f"  Comparison   : {table} ({len(rows)} annotations)")
    for short, column in gaqet.failed_analyses(table):
        ctx.logger.log(f"  WARNING: GAQET '{column}' FAILED for {short} — left out of the "
                       f"plot for every annotation; see workdir/gaqet/{stem}.{short}/GAQET.log.txt")
    formats, unsupported = gaqet.plot_formats(grun.qc, formats)
    for fmt in unsupported:
        ctx.logger.log(f"  GAQET_PLOT {grun.qc.version} cannot draw {fmt} "
                       f"(only {', '.join(grun.qc.plot_formats)}) — drawing png instead")
    plots, status = [], "ok"
    for fmt in formats:
        figure = ctx.results / f"{stem}.GAQET_plot.{fmt}"
        cmd = gaqet.plot_command(grun.qc, plot_input, figure, ctx.args.container_exe, ctx.binds)
        plot_log = ctx.logs / f"{stem}.GAQET_PLOT.{fmt}.log"
        rc = runner.run_logged(cmd, plot_log, plot_input.parent, None)
        if rc != 0 or not figure.exists():
            utils.log_failure(ctx.logger, f"GAQET_PLOT .{fmt}", rc, plot_log)
            status = "failed"
            continue
        plots.append(str(figure))
    return {"comparison": str(table), "plots": plots, "plot_status": status}
