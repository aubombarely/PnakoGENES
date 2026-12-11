"""Post-processing: run the registry's steps (e.g. AGAT) from raw to final GFF3."""

from __future__ import annotations

import shutil
from pathlib import Path

from . import runner, utils
from .log import Logger
from .plan import Item
from .registry import StepSpec


def _step_command(step: StepSpec, src: Path, dst: Path, threads: int,
                  container_exe: str, binds: list[str] | tuple[str, ...] = ()) -> list[str]:
    """Fill a step's template and wrap it for its runtime."""
    values = {"raw": str(src), "output": str(dst), "threads": str(threads)}
    return runner.wrap_runtime(step, runner.fill_template(step.command, values), container_exe,
                               binds)


def _collect_tool_logs(cwd: Path, logs: Path, prefix: str) -> None:
    """Copy log files a tool wrote in its working directory into logs/."""
    for found in cwd.glob("*.log"):
        shutil.copy2(found, logs / f"{prefix}.{found.name}")
        found.unlink()


def run_steps(item: Item, workdir: Path, logs: Path, container_exe: str,
              logger: Logger, threads: int = 1,
              binds: list[str] | tuple[str, ...] = ()) -> dict:
    """Run item.steps from item.raw to item.final through a .partial file.

    With no steps the raw file is copied. Returns the status record.
    """
    target = utils.partial_path(item.final)
    utils.discard_partial(item.final)          # never promote a leftover from a crash
    cwd = workdir / "postprocess" / item.label
    shutil.rmtree(cwd, ignore_errors=True)
    cwd.mkdir(parents=True)
    record: dict = {"status": "ran", "steps": [], "failed_step": None}
    src = item.raw
    for i, step in enumerate(item.steps, 1):
        dst = target if i == len(item.steps) else cwd / f"step{i}.{step.name}.gff3"
        cmd = _step_command(step, src, dst, threads, container_exe, binds)
        logger.log(f"  [{item.short}] {step.name}: {' '.join(cmd)}")
        rc = runner.run_logged(cmd, logs / f"{item.label}.{step.name}.log", cwd, None)
        _collect_tool_logs(cwd, logs, f"{item.label}.{step.name}")
        record["steps"].append({"name": step.name, "version": step.version,
                                "command": cmd, "exit_code": rc})
        if rc != 0 or not dst.exists() or dst.stat().st_size == 0:
            utils.log_failure(logger, f"[{item.short}] {step.name}", rc,
                              logs / f"{item.label}.{step.name}.log")
            utils.discard_partial(item.final)
            return record | {"status": "failed", "failed_step": step.name}
        src = dst
    if not item.steps:
        shutil.copyfile(item.raw, target)
    utils.promote(item.final)
    return record
