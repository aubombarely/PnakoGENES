"""Build and execute the predictor command from the registry template."""

from __future__ import annotations

import os
import re
import string
import subprocess
from pathlib import Path

from .registry import ModelSpec, QcSpec, StepSpec, ToolSpec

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
                  species: str, threads: int, tmpdir: Path | None = None) -> dict[str, str]:
    """Values for template placeholders; later sources override earlier ones.

    {tmpdir} is a per-annotation scratch folder under the run's workdir/, for tools
    that would otherwise fill the system /tmp (Helixer's --temporary-dir).
    """
    values = dict(spec.defaults)
    values.update(model.params)
    values.update(model.files)
    values.update({"genome": str(genome), "output": str(output), "species": species,
                   "threads": str(threads), "tool_dir": spec.tool_dir or "",
                   "tmpdir": str(tmpdir) if tmpdir else ""})
    return values


def fill_template(template: list[str], values: dict[str, str]) -> list[str]:
    """Substitute {placeholders}; raise KeyError naming any that are undefined."""
    missing = sorted({p for arg in template for p in PLACEHOLDER.findall(arg)} - set(values))
    if missing:
        raise KeyError(f"registry command uses undefined placeholder(s): {', '.join(missing)}")
    return [string.Formatter().vformat(arg, (), values) for arg in template]


def conda_prefix_args(env: str) -> list[str]:
    """['-p', path] for an env given by path (installer layout), else ['-n', name]."""
    return ["-p", env] if "/" in env else ["-n", env]


# `conda run` puts the env's bin/ where the active env's was, so anything a shell rc put
# before it (e.g. ~/.local/bin with an old pip --user tool) still wins. Put it first.
ENV_BIN_FIRST = ["sh", "-c", 'PATH="$CONDA_PREFIX/bin:$PATH" exec "$@"', "sh"]


def wrap_runtime(spec: ToolSpec | StepSpec | QcSpec, command: list[str], container_exe: str,
                 binds: list[str] | tuple[str, ...] = ()) -> list[str]:
    """Prefix the command for its runtime (container image, conda env or none).

    binds: host dirs mounted into containers (added after the registry's own args).
    """
    if spec.runtime == "container":
        extra = ["--bind", ",".join(binds)] if binds else []
        return [container_exe, *spec.container_args, *extra, str(spec.image), *command]
    if spec.runtime == "conda":
        return ["conda", "run", "--no-capture-output", *conda_prefix_args(str(spec.conda_env)),
                *ENV_BIN_FIRST, *command]
    return command


# ── Execution ────────────────────────────────────────────────────────────────
# Python must not load packages from ~/.local (e.g. an old pip --user install): neither in
# conda/local runs (PYTHONNOUSERSITE) nor inside containers, which mount $HOME.
CONTAINER_ENV = {"PYTHONNOUSERSITE": "1", "SINGULARITYENV_PYTHONNOUSERSITE": "1",
                 "APPTAINERENV_PYTHONNOUSERSITE": "1"}


def run_logged(cmd: list[str], log: Path, cwd: Path, cuda: str | None,
               extra_env: dict[str, str] | None = None) -> int:
    """Run cmd with its output in log; return the exit code.

    cuda=None leaves CUDA_VISIBLE_DEVICES as it is; "" hides every GPU; "0" picks GPU 0.
    Singularity/Apptainer mount $HOME, so Python inside a container would load packages
    from ~/.local (e.g. an old pip --user install) before its own; these two variables
    reach only containers and switch that off.
    The GPU choice is also passed as SINGULARITYENV_/APPTAINERENV_CUDA_VISIBLE_DEVICES:
    containers run with --cleanenv drop CUDA_VISIBLE_DEVICES and would see every GPU.
    """
    env = dict(os.environ) | CONTAINER_ENV | (extra_env or {})
    if cuda is not None:
        for key in ("CUDA_VISIBLE_DEVICES", "SINGULARITYENV_CUDA_VISIBLE_DEVICES",
                    "APPTAINERENV_CUDA_VISIBLE_DEVICES"):
            env[key] = cuda
    with open(log, "w") as fh:
        fh.write("$ " + " ".join(cmd) + "\n\n")
        fh.flush()
        result = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT,
                                env=env, cwd=cwd, check=False)
    return result.returncode


def run_predictor(cmd: list[str], gpu: int | None, tool_log: Path, cwd: Path) -> int:
    """Run a predictor on the chosen GPU, sending its output to tool_log."""
    return run_logged(cmd, tool_log, cwd, None if gpu is None else str(gpu))
