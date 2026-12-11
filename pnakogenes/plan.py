"""Turn the command line into an ordered list of items (predictions and references)."""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

from . import registry, runner
from .registry import Extras, ModelSpec, RegistryError, StepSpec, ToolSpec
from .utils import ValidationError

SAFE_LABEL = re.compile(r"^[A-Za-z0-9_.-]+$")
LEGACY = ("tool", "tool_version", "model")


@dataclass
class Item:
    """One annotation to produce (or take as given) and assess."""
    kind: str                  # "prediction" | "reference"
    short: str                 # tool.version.model | reference.LABEL
    label: str                 # <genome_stem>.<short>
    final: Path                # results/<label>.gff3
    raw: Path                  # workdir/predictions/<label>.raw.gff3 | the user's file
    spec: ToolSpec | None
    model: ModelSpec | None
    steps: list[StepSpec]


def parse_run(text: str) -> tuple[str, str, str]:
    """Split TOOL:VERSION:MODEL."""
    parts = text.split(":")
    if len(parts) != 3 or not all(parts):
        raise ValidationError(f"--run must be TOOL:VERSION:MODEL, got '{text}'")
    return parts[0], parts[1], parts[2]


def parse_reference(text: str) -> tuple[str, Path]:
    """Split LABEL=FILE and check the label is safe for file names."""
    label, sep, path = text.partition("=")
    if not sep or not path or not SAFE_LABEL.match(label):
        raise ValidationError(f"--reference_gff must be LABEL=FILE with LABEL made of "
                              f"letters, digits, '_', '.', '-'; got '{text}'")
    return label, Path(path)


def _run_triples(args: argparse.Namespace) -> list[tuple[str, str, str]]:
    """--run values plus the legacy --tool/--tool_version/--model as one run."""
    legacy = [getattr(args, f) for f in LEGACY]
    if any(legacy):
        if args.run:
            raise ValidationError("use either --run or --tool/--tool_version/--model, not both")
        missing = [f"--{f}" for f, v in zip(LEGACY, legacy) if not v]
        if missing:
            raise ValidationError(f"{', '.join(missing)} required with --tool "
                                  "(or use --run TOOL:VERSION:MODEL)")
        return [tuple(legacy)]
    return [parse_run(r) for r in args.run or []]


def _prediction(triple: tuple[str, str, str], reg: dict, extras: Extras, genome: Path,
                results: Path, workdir: Path, no_post: bool) -> Item:
    """Resolve one run against the registry."""
    try:
        spec, model = registry.resolve(reg, *triple)
    except RegistryError as exc:
        raise ValidationError(str(exc)) from exc
    final = results / runner.output_name(genome, spec, model)
    label = final.name.removesuffix(f".{spec.output_format}")
    short = label.removeprefix(runner.genome_stem(genome) + ".")
    steps = [] if no_post else registry.steps_for(spec, extras)
    return Item("prediction", short, label, final,
                workdir / "predictions" / f"{label}.raw.{spec.output_format}",
                spec, model, steps)


def _reference(text: str, extras: Extras, genome: Path, results: Path,
               no_post: bool) -> Item:
    """An existing annotation that is post-processed and assessed, not predicted."""
    name, path = parse_reference(text)
    path = path.resolve()
    if not path.exists():
        raise ValidationError(f"--reference_gff {name} not found: {path}")
    if path.suffix in (".gz", ".bz2", ".zip"):
        raise ValidationError(f"--reference_gff {name} is compressed ({path.name}); "
                              "decompress it first")
    short = f"reference.{name}"
    label = f"{runner.genome_stem(genome)}.{short}"
    steps = [] if no_post else [extras.steps[n] for n in extras.postprocess_default]
    return Item("reference", short, label, results / f"{label}.gff3", path, None, None, steps)


def build_items(args: argparse.Namespace, reg: dict, extras: Extras, genome: Path,
                results: Path, workdir: Path) -> list[Item]:
    """Predictions in the order given, then references; reject duplicates."""
    no_post = bool(args.no_postprocess)
    items = [_prediction(t, reg, extras, genome, results, workdir, no_post)
             for t in _run_triples(args)]
    items += [_reference(r, extras, genome, results, no_post)
              for r in args.reference_gff or []]
    if not items:
        raise ValidationError("nothing to do: give --run TOOL:VERSION:MODEL "
                              "and/or --reference_gff LABEL=FILE")
    seen: set[str] = set()
    for item in items:
        if item.short in seen:
            raise ValidationError(f"{item.short} is given twice")
        seen.add(item.short)
    return items
