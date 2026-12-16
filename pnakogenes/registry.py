"""Registry of installed predictors: tool → version → model, read from YAML.

Adding a tool version or a model means editing the registry file, not the code.
See registry/README.md for the schema.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ENV_VAR = "PNAKOGENES_REGISTRY"
HOME_VAR = "PNAKOGENES_HOME"
HOME_DEFAULT = "~/pnakogenes_tools"
_HOME_REF = re.compile(r"\$\{PNAKOGENES_HOME\}|\$PNAKOGENES_HOME(?![A-Za-z0-9_])")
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
    postprocess: list[str] | None = None     # None → the registry's default steps
    disk_factor: float = 1.0                 # workdir space needed, × genome size
    check: list[str] | None = None           # smoke-test command (v0.3.0)


@dataclass(frozen=True)
class StepSpec:
    """One post-processing step (e.g. AGAT) applied to a raw annotation."""
    name: str
    version: str
    runtime: str
    command: list[str]
    image: str | None
    container_args: list[str]
    conda_env: str | None
    citation: str
    check: list[str] | None = None


@dataclass(frozen=True)
class QcSpec:
    """One installed version of the GAQET quality assessment."""
    version: str
    runtime: str
    command: list[str]
    plot_command: list[str]
    image: str | None
    container_args: list[str]
    conda_env: str | None
    citation: str
    disk_factor: float
    check: list[str] | None = None
    plot_formats: list[str] | None = None   # formats GAQET_PLOT can draw; None = any


@dataclass(frozen=True)
class Extras:
    """Registry sections beside 'tools': post-processing, GAQET and its profiles."""
    steps: dict[str, StepSpec]
    postprocess_default: list[str]
    gaqet: dict[str, QcSpec]
    profiles: dict[str, dict]
    ahrd: dict[str, StepSpec] = field(default_factory=dict)   # functional annotation


class RegistryError(ValueError):
    """Raised for an invalid registry or an unknown tool/version/model."""


# ── Loading ──────────────────────────────────────────────────────────────────
def default_registry_path(repo_root: Path) -> Path:
    """Registry from $PNAKOGENES_REGISTRY, else registry/default.yaml (installer layout)."""
    env = os.environ.get(ENV_VAR)
    return Path(env) if env else repo_root / "registry" / "default.yaml"


def pnakogenes_home() -> Path:
    """Where pnakogenes_install.sh puts the tools: $PNAKOGENES_HOME, else ~/pnakogenes_tools.

    Always absolute, normalised and with symlinks resolved, so the installer, the runner
    and the container binds (which are resolved) all use the same path.
    """
    raw = os.environ.get(HOME_VAR) or HOME_DEFAULT
    return Path(os.path.realpath(os.path.expanduser(raw)))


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
    _check_runtime(where, spec)
    if not spec.get("command") or not spec.get("models"):
        raise RegistryError(f"{where}: needs 'command' and 'models'")
    models = {str(name): _parse_model(str(name), m or {})
              for name, m in spec["models"].items()}
    return ToolSpec(
        tool=tool, version=version, runtime=runtime,
        command=_expand_list(spec["command"]),
        output_format=spec.get("output_format", "gff3"),
        image=_expand(spec.get("image")),
        container_args=[str(c) for c in spec.get("container_args", [])],
        conda_env=_expand(spec.get("conda_env")), tool_dir=_expand_dir(spec.get("tool_dir")),
        defaults={k: str(v) for k, v in (spec.get("defaults") or {}).items()},
        citation=spec.get("citation", ""), models=models,
        postprocess=_optional_list(spec.get("postprocess")),
        disk_factor=float(spec.get("disk_factor", 1.0)),
        check=_optional_check(spec.get("check")))


def _optional_check(value: object) -> list[str] | None:
    """A check command, expanded; None when absent."""
    return None if value is None else _expand_list(value)


def _check_runtime(where: str, spec: dict) -> None:
    """Validate the runtime keys shared by tools, steps and GAQET entries."""
    runtime = spec.get("runtime", "")
    if runtime not in RUNTIMES:
        raise RegistryError(f"{where}: runtime must be one of {RUNTIMES}")
    if runtime == "container" and not spec.get("image"):
        raise RegistryError(f"{where}: container runtime needs 'image'")
    if runtime == "conda" and not spec.get("conda_env"):
        raise RegistryError(f"{where}: conda runtime needs 'conda_env'")


def _optional_list(value: object) -> list[str] | None:
    """None stays None (use the default); anything else becomes a list of str."""
    return None if value is None else [str(v) for v in value]


def _expand(path: str | None) -> str | None:
    """Expand ~, $PNAKOGENES_HOME (with its default) and $VARS in a registry value."""
    if not path:
        return path
    path = _HOME_REF.sub(lambda _m: str(pnakogenes_home()), path)
    return os.path.expandvars(os.path.expanduser(path))


def _expand_list(values: object) -> list[str]:
    """_expand every item of a command list."""
    return [str(_expand(str(v))) for v in values or []]


def _expand_dir(path: str | None) -> str | None:
    """_expand, then tidy the path ($HOME with a trailing / gave 'dir//file')."""
    return os.path.normpath(_expand(path)) if path else path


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


def missing_runtime_paths(spec: ToolSpec) -> list[str]:
    """Image and tool_dir that do not exist (model files are checked per run: a user may
    install only some lineages)."""
    return [p for p in (spec.image, spec.tool_dir) if p and not Path(p).exists()]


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


# ── Post-processing, GAQET and profiles ──────────────────────────────────────
def load_extras(path: Path) -> Extras:
    """Parse the sections beside 'tools' and check every step name is defined."""
    with open(path) as fh:
        data = yaml.safe_load(fh) or {}
    steps = {str(n): _parse_step(str(n), s or {})
             for n, s in (data.get("postprocess") or {}).items()}
    default = [str(n) for n in data.get("postprocess_default") or []]
    used = list(default) + [n for versions in (data.get("tools") or {}).values()
                            for spec in versions.values()
                            for n in (spec.get("postprocess") or [])]
    unknown = sorted(set(used) - set(steps))
    if unknown:
        raise RegistryError(f"{path}: post-processing step(s) not defined under "
                            f"'postprocess': {', '.join(unknown)}")
    gaqet = {str(v): _parse_qc(str(v), q or {})
             for v, q in ((data.get("qc") or {}).get("gaqet") or {}).items()}
    profiles = {str(n): _expand_values(p or {})
                for n, p in (data.get("gaqet_profiles") or {}).items()}
    ahrd = {str(v): _parse_step("ahrd", {**(a or {}), "version": str(v)})
            for v, a in ((data.get("functional") or {}).get("ahrd") or {}).items()}
    return Extras(steps, default, gaqet, profiles, ahrd)


def _runtime_fields(spec: dict) -> dict:
    """Runtime keys shared by steps and GAQET entries."""
    return {"runtime": spec["runtime"],
            "image": _expand(spec.get("image")),
            "container_args": [str(c) for c in spec.get("container_args", [])],
            "conda_env": _expand(spec.get("conda_env")),
            "citation": spec.get("citation", ""),
            "check": _optional_check(spec.get("check"))}


def _parse_step(name: str, spec: dict) -> StepSpec:
    """Convert one post-processing step entry."""
    _check_runtime(f"postprocess {name}", spec)
    if not spec.get("command"):
        raise RegistryError(f"postprocess {name}: needs 'command'")
    return StepSpec(name=name, version=str(spec.get("version", "")),
                    command=_expand_list(spec["command"]),
                    **_runtime_fields(spec))


def _parse_qc(version: str, spec: dict) -> QcSpec:
    """Convert one GAQET version entry."""
    _check_runtime(f"gaqet {version}", spec)
    if not spec.get("command") or not spec.get("plot_command"):
        raise RegistryError(f"gaqet {version}: needs 'command' and 'plot_command'")
    return QcSpec(version=version,
                  command=_expand_list(spec["command"]),
                  plot_command=_expand_list(spec["plot_command"]),
                  disk_factor=float(spec.get("disk_factor", 1.0)),
                  plot_formats=[str(f) for f in spec["plot_formats"]]
                  if spec.get("plot_formats") else None,
                  **_runtime_fields(spec))


def _expand_values(value: object) -> object:
    """Expand ~ and $VARS in every string inside a profile (lists/dicts recursed)."""
    if isinstance(value, str):
        return _expand(value)
    if isinstance(value, list):
        return [_expand_values(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand_values(v) for k, v in value.items()}
    return value


def steps_for(spec: ToolSpec, extras: Extras) -> list[StepSpec]:
    """The tool's own post-processing list, else the registry default."""
    names = extras.postprocess_default if spec.postprocess is None else spec.postprocess
    return [extras.steps[n] for n in names]


def _version_key(version: str) -> tuple:
    """Numeric sort key for versions such as 1.17.6 (non-numeric parts last)."""
    return tuple(int(p) if p.isdigit() else 10**9 for p in version.split("."))


def latest_gaqet(extras: Extras, version: str | None) -> QcSpec:
    """The requested GAQET version, or the highest one in the registry."""
    if not extras.gaqet:
        raise RegistryError("the registry has no 'qc: gaqet' entry")
    if version is None:
        return extras.gaqet[max(extras.gaqet, key=_version_key)]
    spec = extras.gaqet.get(version.lstrip("v"))
    if spec is None:
        raise RegistryError(f"unknown GAQET version '{version}'. "
                            f"Available: {', '.join(sorted(extras.gaqet, key=_version_key))}")
    return spec


def latest_ahrd(extras: Extras, version: str | None) -> StepSpec:
    """The requested AHRD version, or the highest one in the registry."""
    if not extras.ahrd:
        raise RegistryError("the registry has no 'functional: ahrd' entry")
    if version is None:
        return extras.ahrd[max(extras.ahrd, key=_version_key)]
    spec = extras.ahrd.get(version.lstrip("v"))
    if spec is None:
        raise RegistryError(f"unknown AHRD version '{version}'. "
                            f"Available: {', '.join(sorted(extras.ahrd, key=_version_key))}")
    return spec


def extra_missing_paths(extras: Extras) -> list[str]:
    """Images of steps/GAQET and database paths in profiles that do not exist."""
    paths = [s.image for s in extras.steps.values() if s.image]
    paths += [q.image for q in extras.gaqet.values() if q.image]
    for prof in extras.profiles.values():
        if prof.get("OMARK_db"):
            paths.append(str(prof["OMARK_db"]))
        paths += [str(p) for tag in prof.get("PROTHOMOLOGY_tags") or [] for p in tag.values()]
    return [p for p in paths if not Path(p).exists()]


def format_extras(extras: Extras) -> list[str]:
    """Lines for --list describing steps, GAQET versions and profiles."""
    lines = ["", "POST-PROCESSING (default: "
             f"{', '.join(extras.postprocess_default) or 'none'})"]
    lines += [f"  {s.name:<16} {s.version:<28} {s.runtime}" for s in extras.steps.values()]
    lines += ["", "QUALITY ASSESSMENT"]
    lines += [f"  gaqet {v}" for v in sorted(extras.gaqet, key=_version_key)]
    lines += ["", "FUNCTIONAL ANNOTATION (--ahrd)"]
    lines += [f"  ahrd {v}" for v in sorted(extras.ahrd, key=_version_key)]
    lines += ["", "GAQET PROFILES"]
    lines += [f"  {n:<16} {', '.join(p.get('Analysis', []))}" for n, p in extras.profiles.items()]
    return lines
