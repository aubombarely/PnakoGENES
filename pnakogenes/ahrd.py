"""Functional annotation with AHRD: descriptions and GO terms from GAQET's searches.

GAQET's PROTHOMOLOGY analysis already runs DIAMOND against SwissProt and TrEMBL.
GAQET2AHRD.py (GenoToolBoxPlus) reads those commands from GAQET.log.txt, writes the
AHRD config (with GO transfer from the UniProt GOA file) and runs AHRD.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from . import gaqet, runner, utils
from .registry import Extras, RegistryError, StepSpec, latest_ahrd
from .utils import ValidationError

NEEDED_TAGS = ("SWISSPROT", "TREMBL")      # the two searches GAQET2AHRD.py reads
GOA_DEFAULT = "goa_uniprot_all.gaf"        # GAQET2AHRD.py's default, next to SwissProt
DONE = "ahrd.done"


@dataclass(frozen=True)
class AhrdRun:
    """The AHRD version and inputs every annotation is annotated with."""
    spec: StepSpec
    java_xmx: str
    goa_gaf: Path
    fingerprint: str


# ── Inputs ───────────────────────────────────────────────────────────────────
def search_databases(settings: dict) -> dict[str, Path]:
    """PROTHOMOLOGY tag (upper case) → DIAMOND database, for SWISSPROT and TREMBL."""
    if "PROTHOMOLOGY" not in settings.get("Analysis", []):
        raise ValidationError("--ahrd reuses GAQET's PROTHOMOLOGY searches; do not skip "
                              "PROTHOMOLOGY (--skip_gaqet)")
    tags = {str(k).upper(): Path(str(v))
            for tag in settings.get("PROTHOMOLOGY_tags") or [] for k, v in tag.items()}
    missing = [t for t in NEEDED_TAGS if t not in tags]
    if missing:
        raise ValidationError(
            f"--ahrd needs GAQET PROTHOMOLOGY searches against {' and '.join(NEEDED_TAGS)}; "
            f"missing {', '.join(missing)}. Add it to PROTHOMOLOGY_tags in "
            f"gaqet_databases.yaml or --gaqet_config, e.g.\n"
            f"  PROTHOMOLOGY_tags:\n    - SWISSPROT: /path/uniprot_sprot.dmnd\n"
            f"    - TREMBL: /path/uniprot_trembl.dmnd")
    return {t: tags[t] for t in NEEDED_TAGS}


def check_inputs(settings: dict) -> Path:
    """Check the database FASTAs and the GO file AHRD reads; return the GO file."""
    dbs = search_databases(settings)
    missing = [str(db.with_suffix(".fasta")) for db in dbs.values()
               if not db.with_suffix(".fasta").exists()]
    if missing:
        raise ValidationError("AHRD reads the descriptions from each database's FASTA, "
                              "expected next to its .dmnd with the same name; not found: "
                              + ", ".join(missing))
    goa = Path(str(settings.get("GOA_GAF") or dbs["SWISSPROT"].parent / GOA_DEFAULT))
    if not goa.exists():
        raise ValidationError(f"GO annotation file not found: {goa}. Put {GOA_DEFAULT} "
                              "next to the SwissProt .dmnd, or set GOA_GAF in "
                              "gaqet_databases.yaml (wget https://ftp.ebi.ac.uk/pub/databases/"
                              "GO/goa/UNIPROT/goa_uniprot_all.gaf.gz)")
    return goa


def from_args(args: object, extras: Extras, grun: gaqet.GaqetRun | None) -> AhrdRun | None:
    """Resolve and validate AHRD from the arguments; None when --ahrd is not given."""
    if not args.ahrd:
        return None
    if grun is None:
        raise ValidationError("--ahrd needs GAQET: it reuses GAQET's SwissProt/TrEMBL "
                              "searches (give --gaqet_profile, and drop --no_gaqet)")
    try:
        spec = latest_ahrd(extras, args.ahrd_version)
    except RegistryError as exc:
        raise ValidationError(str(exc)) from exc
    goa = check_inputs(grun.settings)
    text = json.dumps({"version": spec.version, "command": spec.command,
                       "xmx": args.ahrd_xmx, "goa": str(goa)}, sort_keys=True)
    return AhrdRun(spec, args.ahrd_xmx, goa, hashlib.sha256(text.encode()).hexdigest())


def command(arun: AhrdRun, gaqet_log: Path, outdir: Path, container_exe: str,
            binds: list[str] | tuple[str, ...] = ()) -> list[str]:
    """The GAQET2AHRD.py command for one GAQET run."""
    inner = runner.fill_template(arun.spec.command, {
        "gaqet_log": str(gaqet_log), "outdir": str(outdir),
        "java_xmx": arun.java_xmx, "goa_gaf": str(arun.goa_gaf)})
    return runner.wrap_runtime(arun.spec, inner, container_exe, binds)


# ── Per-annotation run ───────────────────────────────────────────────────────
def _is_done(outdir: Path, fp: str) -> bool:
    marker = outdir / DONE
    return marker.exists() and json.loads(marker.read_text()).get("fingerprint") == fp


def annotate(label: str, short: str, gaqet_basedir: Path, gaqet_status: str,
             ctx: object, arun: AhrdRun) -> dict:
    """Run (or skip) AHRD on one assessed annotation; copy its table to results/."""
    outdir = ctx.workdir / "ahrd" / label
    tsv = outdir / f"{short}_AHRD.tsv"
    summary = outdir / f"{short}_AHRD.summary.txt"
    copies = (ctx.results / f"{label}.AHRD.tsv", ctx.results / f"{label}.AHRD.summary.txt")
    current = _is_done(outdir, arun.fingerprint) and tsv.exists()
    if current and gaqet_status == "skipped" and not ctx.args.force:
        ctx.logger.log(f"  [checkpoint] {short} — AHRD already done")
        _copy(tsv, summary, copies)
        return {"status": "skipped", "table": str(copies[0])}
    reason = _reason(outdir, current, ctx.args.force)
    if reason:
        ctx.logger.log(f"  [{short}] AHRD again: {reason}")
    shutil.rmtree(outdir, ignore_errors=True)
    outdir.mkdir(parents=True)
    for copy in copies:
        copy.unlink(missing_ok=True)
    cmd = command(arun, gaqet_basedir / "GAQET.log.txt", outdir, ctx.args.container_exe,
                  ctx.binds)
    log = ctx.logs / f"{label}.AHRD.log"
    ctx.logger.log(f"  [{short}] {' '.join(cmd)}")
    t0 = time.monotonic()
    rc = runner.run_logged(cmd, log, outdir, None)
    rec = {"reason": reason, "runtime_s": round(time.monotonic() - t0, 1), "exit_code": rc,
           "log": str(log)}
    if rc != 0 or not tsv.exists():
        utils.log_failure(ctx.logger, f"[{short}] AHRD", rc, log)
        return rec | {"status": "failed", "table": None}
    (outdir / DONE).write_text(json.dumps({"fingerprint": arun.fingerprint}))
    _copy(tsv, summary, copies)
    return rec | {"status": "redone" if reason else "ran", "table": str(copies[0])}


def _reason(outdir: Path, current: bool, force: bool) -> str | None:
    """None for a first run; otherwise why AHRD runs again."""
    if not outdir.exists():
        return None
    if force:
        return "forced"
    if current:
        return "GAQET ran again"
    return "settings changed" if (outdir / DONE).exists() else "incomplete"


def _copy(tsv: Path, summary: Path, copies: tuple[Path, Path]) -> None:
    shutil.copyfile(tsv, copies[0])
    if summary.exists():
        shutil.copyfile(summary, copies[1])
