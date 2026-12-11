"""The queues: predict → post-process each item, then the combined summary."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import VERSION, checks, postprocess, runner, utils
from .log import Logger
from .plan import Item
from .registry import Extras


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


# ── Commands ─────────────────────────────────────────────────────────────────
def predictor_command(item: Item, ctx: Context, output: Path) -> list[str]:
    """Fill the predictor's registry template and wrap it for its runtime."""
    species = ctx.args.species or runner.genome_stem(ctx.genome)
    values = runner.substitutions(item.spec, item.model, ctx.genome, output,
                                  species, ctx.args.threads)
    try:
        inner = runner.fill_template(item.spec.command + item.model.extra_args, values)
    except KeyError as exc:
        raise utils.ValidationError(exc.args[0]) from exc
    return runner.wrap_runtime(item.spec, inner, ctx.args.container_exe)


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
    rc = runner.run_predictor(cmd, ctx.gpu, tool_log, cwd=ctx.workdir)
    record = {"start": started, "end": datetime.now().isoformat(timespec="seconds"),
              "runtime_s": round(time.monotonic() - t0, 1), "exit_code": rc,
              "tool_log": str(tool_log), "command": cmd}
    if rc != 0 or not part.exists() or part.stat().st_size == 0:
        ctx.logger.log(f"  [{item.short}] prediction FAILED (exit {rc}) — see {tool_log}")
        return record | {"status": "failed"}
    utils.promote(item.raw)
    return record | {"status": "redone" if redone else "ran"}


def final_is_current(item: Item, ctx: Context, old: dict) -> bool:
    """The final GFF3 exists and was made with the current post-processing steps."""
    return (item.final.exists() and item.final.stat().st_size > 0
            and old.get("postprocess_steps") == [s.name for s in item.steps])


def predict_item(item: Item, ctx: Context) -> dict:
    """Run (or skip) prediction and post-processing for one item; write its summary."""
    if ctx.args.force:
        clean_item(item)
    old = previous_summary(item, ctx)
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
    post = postprocess.run_steps(item, ctx.workdir, ctx.logs, ctx.args.container_exe,
                                 ctx.logger, threads=ctx.args.threads)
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
        return common | {"input": str(item.raw), "input_sha256": utils.file_digest(item.raw)}
    spec, model = item.spec, item.model
    return common | {
        "tool": spec.tool, "tool_version": spec.version, "runtime": spec.runtime,
        "image": spec.image,
        "image_sha256": utils.file_digest(Path(spec.image)) if spec.image else None,
        "conda_env": spec.conda_env, "tool_dir": spec.tool_dir,
        "model": model.name, "model_description": model.description,
        "model_params": model.params,
        "model_files": {k: {"path": v, "md5": utils.file_digest(Path(v), "md5")}
                        for k, v in model.files.items()},
        "gpu": ctx.gpu, "gpu_description": utils.gpu_description(ctx.gpu),
        "threads": ctx.args.threads, "citation": spec.citation}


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
            "feature_counts_final", "microexons", "gaqet")
    summary = {"date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "version": VERSION,
               "genome": str(ctx.genome), "genome_sha256": genome_sha256(ctx),
               "items": [{k: r[k] for k in keep if k in r} for r in records], **extra,
               "resource_usage": {"wall_clock_s": round(time.monotonic() - t_start, 1),
                                  "peak_mem_mb": round(utils.peak_memory_mb(), 1),
                                  "emissions_kg_CO2eq": emissions}}
    path = ctx.results / f"{runner.genome_stem(ctx.genome)}.pnakogenes.run_summary.json"
    utils.write_json(path, summary)
    return path
