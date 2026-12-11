"""Build and execute the predictor command from the registry template."""

from __future__ import annotations

import os
import re
import string
import subprocess
from pathlib import Path

from .registry import ModelSpec, ToolSpec

PLACEHOLDER = re.compile(r"\{(\w+)\}")
SAFE_STEM = re.compile(r"[^A-Za-z0-9_.-]+")


# ── Naming ───────────────────────────────────────────────────────────────────
def genome_stem(genome: Path) -> str:
    """Genome file name without FASTA extensions (.fa/.fasta/.fna[.gz])."""
    name = genome.name
    for ext in (".gz", ".fasta", ".fa", ".fna", ".fas"):
        if name.endswith(ext):
            name = name[: -len(ext)]
    return name


def output_name(genome: Path, spec: ToolSpec, model: ModelSpec) -> str:
    """<genome>.<tool>.<version>.<model>.<format>, with unsafe characters replaced."""
    parts = [genome_stem(genome), spec.tool, spec.version, model.name]
    return ".".join(SAFE_STEM.sub("_", p) for p in parts) + f".{spec.output_format}"


# ── Command ──────────────────────────────────────────────────────────────────
def substitutions(spec: ToolSpec, model: ModelSpec, genome: Path, output: Path,
                  species: str, threads: int) -> dict[str, str]:
    """Values for template placeholders; later sources override earlier ones."""
    values = dict(spec.defaults)
    values.update(model.params)
    values.update(model.files)
    values.update({"genome": str(genome), "output": str(output), "species": species,
                   "threads": str(threads), "tool_dir": spec.tool_dir or ""})
    return values


def fill_template(template: list[str], values: dict[str, str]) -> list[str]:
    """Substitute {placeholders}; raise KeyError naming any that are undefined."""
    missing = sorted({p for arg in template for p in PLACEHOLDER.findall(arg)} - set(values))
    if missing:
        raise KeyError(f"registry command uses undefined placeholder(s): {', '.join(missing)}")
    return [string.Formatter().vformat(arg, (), values) for arg in template]


def wrap_runtime(spec: ToolSpec, command: list[str], container_exe: str) -> list[str]:
    """Prefix the command for its runtime (container image, conda env or none)."""
    if spec.runtime == "container":
        return [container_exe, *spec.container_args, str(spec.image), *command]
    if spec.runtime == "conda":
        return ["conda", "run", "--no-capture-output", "-n", str(spec.conda_env), *command]
    return command


# ── Execution ────────────────────────────────────────────────────────────────
def run_predictor(cmd: list[str], gpu: int | None, tool_log: Path, cwd: Path) -> int:
    """Run cmd on the chosen GPU, sending its output to tool_log; return the exit code."""
    env = dict(os.environ)
    if gpu is not None:
        env["CUDA_VISIBLE_DEVICES"] = str(gpu)
    with open(tool_log, "w") as fh:
        fh.write("$ " + " ".join(cmd) + "\n\n")
        fh.flush()
        result = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT,
                                env=env, cwd=cwd, check=False)
    return result.returncode
