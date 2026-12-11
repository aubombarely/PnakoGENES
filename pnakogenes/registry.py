"""Registry of installed predictors: tool → version → model, read from YAML.

Adding a tool version or a model means editing the registry file, not the code.
See registry/README.md for the schema.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ENV_VAR = "PNAKOGENES_REGISTRY"
RUNTIMES = ("container", "conda", "local")


# ── Data classes ─────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ModelSpec:
    """One model of one tool version."""
    name: str
    params: dict[str, str]
    files: dict[str, str]
    softmasking: bool
    description: str
    extra_args: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ToolSpec:
    """One installed version of one predictor."""
    tool: str
    version: str
    runtime: str
    command: list[str]
    output_format: str
    image: str | None
    container_args: list[str]
    conda_env: str | None
    tool_dir: str | None
    defaults: dict[str, str]
    citation: str
    models: dict[str, ModelSpec] = field(default_factory=dict)


class RegistryError(ValueError):
    """Raised for an invalid registry or an unknown tool/version/model."""


# ── Loading ──────────────────────────────────────────────────────────────────
def default_registry_path(repo_root: Path) -> Path:
    """Registry from $PNAKOGENES_REGISTRY, else the bundled Salvia registry."""
    env = os.environ.get(ENV_VAR)
    return Path(env) if env else repo_root / "registry" / "salvia.yaml"


def load_registry(path: Path) -> dict[str, dict[str, ToolSpec]]:
    """Parse the YAML registry into {tool: {version: ToolSpec}}."""
    if not path.exists():
        raise RegistryError(f"registry not found: {path}")
    with open(path) as fh:
        data = yaml.safe_load(fh) or {}
    tools = data.get("tools")
    if not isinstance(tools, dict) or not tools:
        raise RegistryError(f"{path}: no 'tools' section")
    return {tool.lower(): {str(ver): _parse_tool(tool.lower(), str(ver), spec)
                           for ver, spec in versions.items()}
            for tool, versions in tools.items()}


def _parse_tool(tool: str, version: str, spec: dict) -> ToolSpec:
    """Validate and convert one tool-version entry."""
    where = f"{tool} {version}"
    runtime = spec.get("runtime", "")
    if runtime not in RUNTIMES:
        raise RegistryError(f"{where}: runtime must be one of {RUNTIMES}")
    if runtime == "container" and not spec.get("image"):
        raise RegistryError(f"{where}: container runtime needs 'image'")
    if runtime == "conda" and not spec.get("conda_env"):
        raise RegistryError(f"{where}: conda runtime needs 'conda_env'")
    if not spec.get("command") or not spec.get("models"):
        raise RegistryError(f"{where}: needs 'command' and 'models'")
    models = {str(name): _parse_model(str(name), m or {})
              for name, m in spec["models"].items()}
    return ToolSpec(
        tool=tool, version=version, runtime=runtime,
        command=[os.path.expandvars(str(c)) for c in spec["command"]],
        output_format=spec.get("output_format", "gff3"),
        image=_expand(spec.get("image")),
        container_args=[str(c) for c in spec.get("container_args", [])],
        conda_env=spec.get("conda_env"), tool_dir=_expand(spec.get("tool_dir")),
        defaults={k: str(v) for k, v in (spec.get("defaults") or {}).items()},
        citation=spec.get("citation", ""), models=models)


def _expand(path: str | None) -> str | None:
    """Expand ~ and $VARS so per-user installs (e.g. ~/00_software) work."""
    return os.path.expandvars(os.path.expanduser(path)) if path else path


def _parse_model(name: str, spec: dict) -> ModelSpec:
    """Convert one model entry."""
    return ModelSpec(
        name=name,
        params={k: str(v) for k, v in (spec.get("params") or {}).items()},
        files={k: str(_expand(str(v))) for k, v in (spec.get("files") or {}).items()},
        softmasking=bool(spec.get("softmasking", False)),
        description=spec.get("description", ""),
        extra_args=[str(a) for a in spec.get("extra_args", [])])


# ── Lookup ───────────────────────────────────────────────────────────────────
def resolve(registry: dict[str, dict[str, ToolSpec]], tool: str,
            version: str, model: str) -> tuple[ToolSpec, ModelSpec]:
    """Return the specs for tool/version/model, or raise with the valid choices."""
    versions = registry.get(tool.lower())
    if versions is None:
        raise RegistryError(f"unknown tool '{tool}'. Available: {', '.join(sorted(registry))}")
    spec = versions.get(version.lstrip("v"))
    if spec is None:
        raise RegistryError(f"unknown {tool} version '{version}'. "
                            f"Available: {', '.join(sorted(versions))}")
    mspec = spec.models.get(model)
    if mspec is None:
        raise RegistryError(f"unknown {tool} {spec.version} model '{model}'. "
                            f"Available: {', '.join(sorted(spec.models))}")
    return spec, mspec


def missing_paths(spec: ToolSpec) -> list[str]:
    """Return registry paths (image, tool_dir, model files) that do not exist."""
    paths = [p for p in (spec.image, spec.tool_dir) if p]
    paths += [f for m in spec.models.values() for f in m.files.values()]
    return [p for p in paths if not Path(p).exists()]


def missing_paths_for(spec: ToolSpec, model: ModelSpec) -> list[str]:
    """Like missing_paths, but only for the files the chosen model needs."""
    paths = [p for p in (spec.image, spec.tool_dir) if p] + list(model.files.values())
    return [p for p in paths if not Path(p).exists()]


def format_listing(registry: dict[str, dict[str, ToolSpec]]) -> list[str]:
    """Human-readable lines for --list: tool, version, model, softmasking, note."""
    lines = [f"{'TOOL':<10} {'VERSION':<9} {'MODEL':<28} {'SOFTMASK':<9} DESCRIPTION"]
    for tool in sorted(registry):
        for ver in sorted(registry[tool]):
            for m in registry[tool][ver].models.values():
                soft = "required" if m.softmasking else "no"
                lines.append(f"{tool:<10} {ver:<9} {m.name:<28} {soft:<9} {m.description}")
    return lines
