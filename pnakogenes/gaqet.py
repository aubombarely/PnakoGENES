"""GAQET quality assessment: settings, per-annotation config, completion marker, merge."""

from __future__ import annotations

import csv
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml

from . import runner, utils
from .registry import Extras, QcSpec, RegistryError, latest_gaqet, pnakogenes_home
from .utils import ValidationError

ANALYSES = ("AGAT", "BUSCO", "PSAURON", "DETENGA", "OMARK", "PROTHOMOLOGY")
PER_RUN_KEYS = ("ID", "Assembly", "Annotation", "Basedir", "Threads")
# analysis → [(key it needs, flag or source that supplies it)]
REQUIRED = {"BUSCO": [("BUSCO_lineages", "--busco_lineages")],
            "OMARK": [("OMARK_db", "--gaqet_config or the profile"),
                      ("OMARK_taxid", "--taxid")],
            "DETENGA": [("DETENGA_db", "--detenga_db")],
            "PROTHOMOLOGY": [("PROTHOMOLOGY_tags", "--gaqet_config or the profile")]}
DONE = "gaqet.done"
# path keys of the databases file (GOA_GAF: UniProt GO annotations, for --ahrd)
DB_KEYS = ("OMARK_db", "PROTHOMOLOGY_tags", "INTERPROSCAN", "GOA_GAF")
DB_FILE = "gaqet_databases.yaml"
NOT_GAQET_KEYS = ("INTERPROSCAN", "GOA_GAF")   # used by PnakoGENES, not written to gaqet.yaml


# ── Settings ─────────────────────────────────────────────────────────────────
def _read_config(path: Path, logger: object) -> dict:
    """A GAQET-style YAML without the keys PnakoGENES sets per annotation."""
    try:
        with open(path) as fh:
            data = yaml.safe_load(fh) or {}
    except yaml.YAMLError as exc:
        raise ValidationError(f"--gaqet_config is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ValidationError("--gaqet_config must be a YAML mapping of GAQET keys")
    dropped = [k for k in PER_RUN_KEYS if k in data]
    if dropped:
        logger.log(f"  WARNING: --gaqet_config keys ignored (set per annotation by "
                   f"PnakoGENES): {', '.join(dropped)}")
    return {k: v for k, v in data.items() if k not in PER_RUN_KEYS}


def databases_path() -> Path | None:
    """$PNAKOGENES_HOME/gaqet_databases.yaml, if the user has one."""
    path = pnakogenes_home() / DB_FILE
    return path if path.exists() else None


def _read_databases(path: Path) -> dict:
    """The databases file: path keys only, empty values dropped."""
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as exc:
        raise ValidationError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ValidationError(f"{path} must be a YAML mapping of database paths")
    other = [k for k in data if k not in DB_KEYS]
    if other:
        raise ValidationError(f"{path}: only database paths belong here ({', '.join(DB_KEYS)}); "
                              f"move {', '.join(other)} to --gaqet_config or the profile")
    return {k: v for k, v in data.items() if v not in (None, "", [])}


def _apply_flags(settings: dict, taxid: str | None, busco_lineages: str | None,
                 detenga_db: str | None, skip: str | None) -> dict:
    """Flags override the profile and config file."""
    if taxid is not None:
        if not str(taxid).isdigit():
            raise ValidationError(f"--taxid must be an NCBI taxonomy number, got '{taxid}'")
        settings["OMARK_taxid"] = int(taxid)
    if busco_lineages:
        settings["BUSCO_lineages"] = [b.strip() for b in busco_lineages.split(",") if b.strip()]
    if detenga_db:
        settings["DETENGA_db"] = detenga_db
    if skip:
        names = [s.strip().upper() for s in skip.split(",") if s.strip()]
        unknown = [n for n in names if n not in ANALYSES]
        if unknown:
            raise ValidationError(f"--skip_gaqet: unknown analysis {', '.join(unknown)}; "
                                  f"choose from {', '.join(ANALYSES)}")
        settings["Analysis"] = [a for a in settings.get("Analysis", []) if a not in names]
    return settings


def resolve_settings(profile: dict | None, config_path: Path | None, taxid: str | None,
                     busco_lineages: str | None, detenga_db: str | None, skip: str | None,
                     logger: object, databases: Path | None = None) -> dict:
    """Merge profile < databases file < config file < flags into one GAQET settings dict."""
    settings = {k: v for k, v in (profile or {}).items() if k not in PER_RUN_KEYS}
    if databases is not None:
        settings.update(_read_databases(databases))
    if config_path is not None:
        settings.update(_read_config(config_path, logger))
    settings = _apply_flags(settings, taxid, busco_lineages, detenga_db, skip)
    settings["Analysis"] = [str(a).upper() for a in settings.get("Analysis", [])]
    return settings


def db_paths(settings: dict) -> list[str]:
    """Database files the selected analyses read."""
    analyses = settings.get("Analysis", [])
    paths = [str(settings["OMARK_db"])] if "OMARK" in analyses and settings.get("OMARK_db") else []
    if "PROTHOMOLOGY" in analyses:
        paths += [str(p) for tag in settings.get("PROTHOMOLOGY_tags") or [] for p in tag.values()]
    if "DETENGA" in analyses and settings.get("INTERPROSCAN"):
        paths.append(str(settings["INTERPROSCAN"]))
    return paths


def validate_settings(settings: dict, databases: Path | None = None) -> None:
    """Every selected analysis has its keys, and every database file exists."""
    if not settings.get("Analysis"):
        raise ValidationError("GAQET 'Analysis' list is empty (all analyses skipped?)")
    tags = settings.get("PROTHOMOLOGY_tags")
    if tags is not None and not (isinstance(tags, list) and all(isinstance(t, dict) for t in tags)):
        raise ValidationError("PROTHOMOLOGY_tags must be a list of NAME: path entries, e.g.\n"
                              "  PROTHOMOLOGY_tags:\n    - SWISSPROT: /path/uniprot_sprot.dmnd")
    required = dict(REQUIRED)
    if databases is not None:              # installer layout: InterProScan comes from the file
        required["DETENGA"] = REQUIRED["DETENGA"] + [("INTERPROSCAN", "the databases file")]
    for analysis in settings["Analysis"]:
        for key, source in required.get(analysis, []):
            if settings.get(key) in (None, "", []):
                where = (f"fill it in {databases}" if databases and key in DB_KEYS
                         else f"supply it with {source}")
                raise ValidationError(f"GAQET {analysis} needs '{key}': {where}")
    missing = [p for p in db_paths(settings) if not Path(p).exists()]
    if missing:
        raise ValidationError("GAQET database(s) not found: " + ", ".join(missing))


def fingerprint(settings: dict, gaqet_version: str) -> str:
    """sha256 of the settings and GAQET version; any change means re-assessing."""
    text = json.dumps({"version": gaqet_version, "settings": settings}, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def db_checksums(settings: dict, cache: Path) -> dict[str, str]:
    """md5 of each database, cached by path|size|mtime so a resume does not re-hash."""
    known = json.loads(cache.read_text()) if cache.exists() else {}
    out = {}
    for path in db_paths(settings):
        st = Path(path).stat()
        key = f"{path}|{st.st_size}|{st.st_mtime_ns}"
        if key not in known:
            known[key] = utils.file_digest(Path(path), "md5")
        out[path] = known[key]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(known, indent=1))
    return out


# ── Per-annotation run ───────────────────────────────────────────────────────
def write_config(short: str, settings: dict, genome: Path, annotation: Path,
                 basedir: Path, threads: int) -> Path:
    """basedir/gaqet.yaml for one annotation."""
    cfg = {"ID": short, "Assembly": str(genome), "Annotation": str(annotation),
           "Basedir": str(basedir), "Threads": threads,
           **{k: v for k, v in settings.items() if k not in NOT_GAQET_KEYS}}
    path = basedir / "gaqet.yaml"
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    return path


def is_done(basedir: Path, fp: str) -> bool:
    """A finished assessment made with these exact settings exists."""
    try:
        return json.loads((basedir / DONE).read_text()).get("fingerprint") == fp
    except (OSError, ValueError):
        return False


def mark_done(basedir: Path, fp: str) -> None:
    """Record a finished assessment and the settings it used."""
    utils.write_json(basedir / DONE, {"fingerprint": fp,
                                      "finished": datetime.now().isoformat(timespec="seconds")})


def find_stats(basedir: Path, short: str) -> Path | None:
    """GAQET's stats table for this annotation, if it wrote one."""
    exact = basedir / f"{short}_GAQET.stats.tsv"
    if exact.exists():
        return exact
    found = list(basedir.glob("*_GAQET.stats.tsv"))
    return found[0] if len(found) == 1 else None


IPR_WRAPPER = ["sh", "-c", 'PATH="$0:$PATH"; exec "$@"']


def command(qc: QcSpec, config: Path, short: str, container_exe: str,
            binds: list[str] | tuple[str, ...] = (), ipr_dir: str | None = None) -> list[str]:
    """The GAQET command for one annotation.

    ipr_dir (InterProScan's folder) is put first on PATH *inside* the runtime, so it wins
    over anything the activated conda env puts on PATH.
    """
    inner = runner.fill_template(qc.command, {"config": str(config), "label": short})
    if ipr_dir:
        inner = [*IPR_WRAPPER, ipr_dir, *inner]
    return runner.wrap_runtime(qc, inner, container_exe, binds)


def interproscan_dir(settings: dict) -> str | None:
    """Folder of the INTERPROSCAN script from the databases file, if given."""
    ipr = settings.get("INTERPROSCAN")
    return str(Path(str(ipr)).parent) if ipr else None


PLOT_SUFFIX = "_plot"


def plot_command(qc: QcSpec, table: Path, figure: Path, container_exe: str,
                 binds: list[str] | tuple[str, ...] = ()) -> list[str]:
    """The GAQET_PLOT command for the comparison table.

    figure is <prefix>_plot.<format>: GAQET_PLOT 1.17.6 takes it whole (-o {figure});
    2.x takes {prefix} and {format} (-p/-f) and writes <prefix>_plot.<format> itself,
    plus its longest-isoform plot and CAP score tables next to it.
    """
    fmt = figure.suffix.lstrip(".")
    prefix = str(figure)[:-len(f"{PLOT_SUFFIX}.{fmt}")]
    inner = runner.fill_template(qc.plot_command, {"table": str(table), "figure": str(figure),
                                                   "prefix": prefix, "format": fmt})
    return runner.wrap_runtime(qc, inner, container_exe, binds)


# ── Merge ────────────────────────────────────────────────────────────────────
def _read_tsv(path: Path) -> tuple[list[str], list[dict]]:
    """Header and rows of a TSV."""
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        return list(reader.fieldnames or []), list(reader)


def _write_tsv(path: Path, header: list[str], rows: list[dict]) -> None:
    """Write rows (missing values blank)."""
    with open(path, "w", newline="") as fh:
        writer = csv.DictWriter(fh, header, delimiter="\t", restval="", extrasaction="ignore",
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def merge_tables(rows: list[tuple[str, Path, dict[str, object]]], out: Path,
                 plot_input: Path) -> int:
    """Stack GAQET stats in the given order; Species := short name; extras appended.

    plot_input gets GAQET's own columns only, so GAQET_PLOT never sees the extras.
    """
    header: list[str] = []
    merged: list[dict] = []
    extra_cols: list[str] = []
    for short, path, extra in rows:
        cols, data = _read_tsv(path)
        header += [c for c in cols if c not in header]
        extra_cols += [c for c in extra if c not in extra_cols]
        merged += [row | {"Species": short} | {k: str(v) for k, v in extra.items()}
                   for row in data]
    _write_tsv(out, header + extra_cols, merged)
    failed = {k for row in merged for k, v in row.items() if v == FAILED}
    _write_tsv(plot_input, header, [_blank(row, failed) for row in merged])
    return len(merged)


FAILED = "FAILED"


def plot_formats(qc: QcSpec, wanted: list[str]) -> tuple[list[str], list[str]]:
    """(formats to draw, formats this GAQET_PLOT cannot draw). Those fall back to png."""
    if qc.plot_formats is None:
        return wanted, []
    unsupported = [f for f in wanted if f not in qc.plot_formats]
    drawn = [f if f in qc.plot_formats else "png" for f in wanted]
    return list(dict.fromkeys(drawn)), unsupported


def _blank(row: dict, columns: set[str]) -> dict:
    """A row with the given columns left empty.

    A column with a FAILED cell in any annotation is emptied in every annotation, so all
    are compared on the same metrics: GAQET_PLOT 1.17.6 crashes on FAILED, and 2.x stops
    when an analysis is missing for some annotations only.
    """
    return {k: ("" if k in columns else v) for k, v in row.items()}


def failed_columns(stats: Path) -> list[str]:
    """Columns GAQET marked FAILED in one stats table."""
    _, rows = _read_tsv(stats)
    return sorted({col for row in rows for col, v in row.items() if v == FAILED})


def failed_analyses(table: Path) -> list[tuple[str, str]]:
    """(annotation, column) for every cell GAQET marked FAILED in the comparison table."""
    _, rows = _read_tsv(table)
    return [(row["Species"], col) for row in rows for col, v in row.items() if v == FAILED]


# ── Plan for one invocation ──────────────────────────────────────────────────
@dataclass(frozen=True)
class GaqetRun:
    """The GAQET version and merged settings every annotation is assessed with."""
    qc: QcSpec
    settings: dict
    fingerprint: str


def from_args(args: object, extras: Extras, logger: object) -> GaqetRun | None:
    """Resolve and validate GAQET from the arguments; None when GAQET is off."""
    flags = [f for f in ("taxid", "busco_lineages", "detenga_db", "skip_gaqet")
             if getattr(args, f) is not None]
    wanted = args.gaqet_profile or args.gaqet_config
    if args.no_gaqet or not wanted:
        if flags and not args.no_gaqet:
            raise ValidationError(f"--{flags[0]} needs GAQET settings: add --gaqet_profile "
                                  f"({', '.join(extras.profiles) or 'none defined'}) "
                                  "or --gaqet_config")
        return None
    profile = None
    if args.gaqet_profile:
        if args.gaqet_profile not in extras.profiles:
            raise ValidationError(f"unknown --gaqet_profile '{args.gaqet_profile}'. "
                                  f"Available: {', '.join(extras.profiles) or 'none'}")
        profile = extras.profiles[args.gaqet_profile]
    config = args.gaqet_config.resolve() if args.gaqet_config else None
    if config is not None and not config.exists():
        raise ValidationError(f"--gaqet_config not found: {config}")
    try:
        qc = latest_gaqet(extras, args.gaqet_version)
    except RegistryError as exc:
        raise ValidationError(str(exc)) from exc
    databases = databases_path()
    settings = resolve_settings(profile, config, args.taxid, args.busco_lineages,
                                args.detenga_db, args.skip_gaqet, logger, databases)
    validate_settings(settings, databases)
    return GaqetRun(qc, settings, fingerprint(settings, qc.version))
