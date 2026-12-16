#!/usr/bin/env bash
# pnakogenes_install.sh — per-user, pinned installs of the tools PnakoGENES runs.
#
#   bash scripts/pnakogenes_install.sh --helixer 0.3.8 --annevo 2.3.3 --tiberius 2.0.9 --gaqet 2.1.0
#
# Everything goes under $PNAKOGENES_HOME (default ~/pnakogenes_tools), conda envs
# included (envs/pnakogenes_<tool>_v<version>, created by path). AGAT is always
# installed. Each tool ends with its smoke test (the registry's 'check:', run through
# PnakoGENES.py --check_tools); a failed smoke test is a failed install.
# Versions and pins: install/recipes.sh. Layout: registry/default.yaml.
# Works with bash 3.2 (macOS) and later.
set -euo pipefail

VERSION="v0.7.0"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../install/recipes.sh
source "$REPO/install/recipes.sh"

QUOTE=('"...a man deeply learned in the seven cryptical'
       ' books of earth, and familiar with the Pnakotic'
       ' Manuscripts of distant and frozen Lomar."'
       '          — H.P. Lovecraft, The Other Gods (1921)')
LOG_FILE=""

# ── Logging ──────────────────────────────────────────────────────────────────
log() {
    local line
    line="[$(date +%H:%M:%S)] $*"
    echo "$line" >&2
    if [ -n "$LOG_FILE" ]; then echo "$line" >>"$LOG_FILE"; fi
}
banner() {
    local bar
    bar="$(printf '─%.0s' $(seq 1 $(( ${#1} + 4 ))))"
    log "┌${bar}┐"; log "│  $1  │"; log "└${bar}┘"
}
print_quote() {
    local l
    for l in "${QUOTE[@]}"; do echo "  $l" >&2; done
}
die() { log "ERROR: $*"; exit 2; }
usage() {
    cat <<EOF
pnakogenes_install.sh $VERSION — install pinned tool builds for PnakoGENES

Usage: bash scripts/pnakogenes_install.sh [--helixer V] [--annevo V] [--tiberius V] [--gaqet V] [--ahrd V]
                                          [options]
Tools (AGAT is always added):
  --helixer V | --annevo V | --tiberius V | --gaqet V | --ahrd V
                         versions from --list
Options:
  --prefix DIR           install folder (default: \$PNAKOGENES_HOME or ~/pnakogenes_tools)
  --helixer_models L,..  Helixer lineages (default: ${HELIXER_LINEAGES[*]})
  --tiberius_models M,.. Tiberius models (default: all ${#TIBERIUS_MODELS[@]})
  --force                reinstall tools that are already installed
  --check                only run the smoke tests of the tools named (or of all recipes)
  --register_envs        add <prefix>/envs to conda's envs_dirs (edits ~/.condarc)
  --registry FILE        registry used for the smoke tests (default: registry/default.yaml)
  --container_exe EXE    singularity or apptainer (default: singularity if found, else apptainer)
  --list                 list the versions that have a recipe
  --dry_run              print what would be installed; install nothing
  --version | -h/--help
EOF
}

# ── Arguments ────────────────────────────────────────────────────────────────
REQUESTED=()
PREFIX="${PNAKOGENES_HOME:-$HOME/pnakogenes_tools}"
REGISTRY="$REPO/registry/default.yaml"
HELIXER_MODELS=""; TIBERIUS_SELECTED=""
FORCE=0; CHECK_ONLY=0; DRY=0; REGISTER=0; LIST=0; CONTAINER_EXE=""
need_value() { [ $# -ge 2 ] && [ -n "$2" ] || die "$1 needs a value"; }
while [ $# -gt 0 ]; do
    case "$1" in
        --helixer|--annevo|--tiberius|--gaqet|--ahrd)
            need_value "$@"; REQUESTED+=("${1#--}:$2"); shift 2 ;;
        --prefix)          need_value "$@"; PREFIX="$2"; shift 2 ;;
        --helixer_models)  need_value "$@"; HELIXER_MODELS="$2"; shift 2 ;;
        --tiberius_models) need_value "$@"; TIBERIUS_SELECTED="$2"; shift 2 ;;
        --registry)        need_value "$@"; REGISTRY="$2"; shift 2 ;;
        --container_exe)   need_value "$@"; CONTAINER_EXE="$2"; shift 2 ;;
        --force)           FORCE=1; shift ;;
        --check)           CHECK_ONLY=1; shift ;;
        --dry_run)         DRY=1; shift ;;
        --register_envs)   REGISTER=1; shift ;;
        --list)            LIST=1; shift ;;
        --version)         echo "pnakogenes_install.sh $VERSION"; exit 0 ;;
        -h|--help)         usage; exit 0 ;;
        *)                 usage >&2; die "unknown argument: $1" ;;
    esac
done

if [ "$LIST" = 1 ]; then
    printf '%s\n' "${RECIPE_VERSIONS[@]}"
    exit 0
fi
print_quote

# ── Helpers used by the recipes ──────────────────────────────────────────────
run_logged() {          # run a command; its output goes to the install log
    log "  \$ $*"
    if [ -n "$LOG_FILE" ]; then "$@" >>"$LOG_FILE" 2>&1; else "$@"; fi
}
record() {              # record TOOL VERSION key=value ... [sha256_of=PATH]
    local tool="$1" version="$2" kv
    local args=(record --home "$PNK_HOME" --tool "$tool" --version "$version")
    shift 2
    for kv in "$@"; do
        case "$kv" in
            sha256_of=*) args+=(--sha256-of "${kv#sha256_of=}") ;;
            *)           args+=(--field "$kv") ;;
        esac
    done
    (cd "$REPO" && PYTHONNOUSERSITE=1 python3 -m pnakogenes.manifest "${args[@]}")
}
make_env() {            # make_env NAME CHANNEL_ARGS... -- PACKAGES...
    local name="$1" prefix tv
    shift
    local channels=()
    while [ "$1" != "--" ]; do channels+=("$1"); shift; done
    shift
    prefix="$PNK_HOME/envs/$name"
    # Keep the old env aside until the new one is built: a failed solve must not leave
    # the user with no env at all. Moving back to the same path is safe for conda.
    rm -rf "$prefix.old"
    if [ -e "$prefix" ]; then mv "$prefix" "$prefix.old"; fi
    if ! run_logged conda create -y -p "$prefix" --override-channels \
            --strict-channel-priority "${channels[@]}" "$@"; then
        rm -rf "$prefix"
        if [ -e "$prefix.old" ]; then
            mv "$prefix.old" "$prefix"
            log "  conda create failed for $name — kept the previous env (see the install log)"
        fi
        return 1
    fi
    rm -rf "$prefix.old"
    tv="${name#pnakogenes_}"
    record "${tv%_v*}" "${tv##*_v}" env="$prefix" packages="$*"
}
pull_image() {          # pull_image IMAGE URI — through a .partial file
    local img="$1" uri="$2"
    mkdir -p "$(dirname "$img")"
    rm -f "$img" "$img.partial"
    run_logged "$CONTAINER" pull "$img.partial" "$uri"
    mv "$img.partial" "$img"
}
clone_at() {            # clone_at URL DIR COMMIT
    rm -rf "$2"
    mkdir -p "$(dirname "$2")"
    run_logged git clone --quiet "$1" "$2"
    run_logged git -C "$2" checkout --quiet "$3"
}
link_models() {         # link_models SOURCE_DIR LINK
    mkdir -p "$(dirname "$2")"
    rm -rf "$2"
    ln -s "$1" "$2"
}
fetch_weights() {       # fetch_weights URL DIR — download and extract in a temp dir, then move
    local url="$1" dir="$2" tmp entry
    mkdir -p "$dir"
    tmp="$(mktemp -d "$dir/.partial.XXXXXX")"
    run_logged curl -fsSL -o "$tmp/archive.tar.gz" "$url" || { rm -rf "$tmp"; return 1; }
    run_logged tar -xzf "$tmp/archive.tar.gz" -C "$tmp" || { rm -rf "$tmp"; return 1; }
    rm -f "$tmp/archive.tar.gz"
    for entry in "$tmp"/*; do
        rm -rf "$dir/$(basename "$entry")"
        mv "$entry" "$dir/"
    done
    rm -rf "$tmp"
}
models_added() {        # note that a re-run fetched models (shown in the status table)
    log "  added model: $*"
    [ -z "$LOG_FILE" ] || echo "$*" >>"$LOG_FILE.models_added"
}
models_for() {          # models_for TOOL "DEFAULTS" — user's selection or the defaults
    local chosen=""
    case "$1" in
        helixer)  chosen="$HELIXER_MODELS" ;;
        tiberius) chosen="$TIBERIUS_SELECTED" ;;
    esac
    if [ -n "$chosen" ]; then echo "${chosen//,/ }"; else echo "$2"; fi
}

# ── Checks ───────────────────────────────────────────────────────────────────
abs_path() { python3 -c 'import os,sys; print(os.path.realpath(os.path.expanduser(sys.argv[1])))' "$1"; }
smoke_ok() {            # smoke_ok tool:version — the registry's check and paths
    local out rc=0
    out="$(PYTHONNOUSERSITE=1 python3 "$REPO/scripts/PnakoGENES.py" --registry "$REGISTRY" \
           --container_exe "$CONTAINER" --check_tools "$1" 2>/dev/null)" || rc=$?
    if [ -n "$LOG_FILE" ]; then echo "$out" >>"$LOG_FILE"; fi
    return $rc
}
half_made() {           # an env dir without conda-meta is an interrupted conda create
    local env="$PNK_HOME/envs/pnakogenes_${1%%:*}_v${1#*:}"
    [ -d "$env" ] && [ ! -d "$env/conda-meta" ]
}
is_recipe() {
    local r
    for r in "${RECIPE_VERSIONS[@]}"; do [ "$r" = "$1" ] && return 0; done
    return 1
}
wants() {               # wants TOOL — was this tool requested?
    local t
    for t in "${TARGETS[@]}"; do [ "${t%%:*}" = "$1" ] && return 0; done
    return 1
}
free_gb() {
    local dir="$1"
    while [ ! -d "$dir" ]; do dir="$(dirname "$dir")"; done
    df -Pk "$dir" | awk 'NR==2 {printf "%d", $4 / 1048576}'
}

preflight() {
    command -v python3 >/dev/null || die "python3 not found"
    PYTHONNOUSERSITE=1 python3 -c "import yaml" 2>/dev/null \
        || die "python3 lacks PyYAML: create the PnakoGENES env first: conda env create -f $REPO/envs/pnakogenes.yaml && conda activate pnakogenes"
    command -v conda >/dev/null \
        || die "conda not found. Install Miniforge (https://github.com/conda-forge/miniforge), then rerun"
    local cv
    cv="$(conda --version 2>/dev/null | awk '{print $2}')" || cv=""
    [ "${cv%%.*}" -ge 23 ] 2>/dev/null || die "conda ${cv:-unknown} is too old: version 23 or newer is needed"
    if wants helixer || wants tiberius; then
        [ -n "$CONTAINER" ] || die "Helixer and Tiberius need Apptainer or Singularity, and neither was found"
    fi
    if wants annevo; then command -v git >/dev/null || die "git not found (needed for ANNEVO)"; fi
    if wants tiberius; then command -v curl >/dev/null || die "curl not found (needed for Tiberius weights)"; fi
    local need=0 t v free
    for t in "${TARGETS[@]}"; do v="DISK_GB_${t%%:*}"; need=$(( need + ${!v} )); done
    free="$(free_gb "$PNK_HOME")"
    log "  Disk         : about $need GB needed, $free GB free under $PNK_HOME"
    [ "$free" -ge "$need" ] || die "not enough disk space under $PNK_HOME (use --prefix on a larger disk)"
    if command -v nvidia-smi >/dev/null; then
        local drv
        drv="$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -1)" || drv=""
        log "  NVIDIA driver: ${drv:-unknown}"
        if python3 -c 'import sys; v=[int(x) for x in sys.argv[1].split(".")[:2]]; sys.exit(0 if v >= [525, 60] else 1)' "${drv:-0.0}" 2>/dev/null; then :; else
            log "  WARNING: driver older than 525.60; ANNEVO (pytorch-cuda 12.1) will not use the GPU"
        fi
    else
        log "  WARNING: no NVIDIA driver found; the predictors need a GPU to run"
    fi
}

# ── Main ─────────────────────────────────────────────────────────────────────
PNK_HOME="$(abs_path "$PREFIX")"
case "$PNK_HOME" in
    *" "*) die "the tools folder '$PNK_HOME' contains a space; conda envs break there. Use --prefix with a path without spaces" ;;
esac
export PNAKOGENES_HOME="$PNK_HOME"
# Nothing from ~/.local may leak into installs or smoke checks, and container caches and
# temp files stay under the tools folder (not in a possibly small or shared $HOME or /tmp).
export PYTHONNOUSERSITE=1 APPTAINERENV_PYTHONNOUSERSITE=1 SINGULARITYENV_PYTHONNOUSERSITE=1
export APPTAINER_CACHEDIR="$PNK_HOME/cache" APPTAINER_TMPDIR="$PNK_HOME/cache"
export SINGULARITY_CACHEDIR="$PNK_HOME/cache" SINGULARITY_TMPDIR="$PNK_HOME/cache"
# Singularity is preferred (as PnakoGENES' own --container_exe default); Apptainer otherwise.
if [ -n "$CONTAINER_EXE" ]; then
    command -v "$CONTAINER_EXE" >/dev/null || die "--container_exe $CONTAINER_EXE not found on PATH"
    CONTAINER="$CONTAINER_EXE"
else
    CONTAINER="$(command -v singularity || command -v apptainer || true)"
    CONTAINER="${CONTAINER:+$(basename "$CONTAINER")}"
fi
[ -n "$CONTAINER" ] || CONTAINER=singularity_not_found

for t in "${REQUESTED[@]+"${REQUESTED[@]}"}"; do
    is_recipe "$t" || die "no recipe for $t. Available: ${RECIPE_VERSIONS[*]}"
done
for m in ${HELIXER_MODELS//,/ }; do
    helixer_model_file "$m" >/dev/null || die "unknown Helixer model '$m'. Available: ${HELIXER_LINEAGES[*]}"
done
for m in ${TIBERIUS_SELECTED//,/ }; do
    tiberius_weights "$m" >/dev/null || die "unknown Tiberius model '$m'. Available: ${TIBERIUS_MODELS[*]}"
done
TARGETS=("${REQUESTED[@]+"${REQUESTED[@]}"}")
if [ ${#TARGETS[@]} -eq 0 ]; then
    if [ "$CHECK_ONLY" = 1 ]; then TARGETS=("${RECIPE_VERSIONS[@]}"); else usage >&2; die "name at least one tool"; fi
elif ! wants agat; then
    TARGETS+=("agat:1.7.0")          # every annotation goes through AGAT
fi
[ "$CONTAINER" != singularity_not_found ] || CONTAINER=""

banner "pnakogenes_install.sh $VERSION — $PNK_HOME"
log "  Tools        : ${TARGETS[*]}"
log "  Containers   : ${CONTAINER:-none found}"
if [ "$DRY" = 1 ]; then
    log "  Dry run: would install into $PNK_HOME:"
    for t in "${TARGETS[@]}"; do log "    $t  (recipe install_${t%%:*}_$(echo "${t#*:}" | tr . _))"; done
    log "  Exiting (--dry_run)."
    exit 0
fi

if [ "$CHECK_ONLY" = 1 ]; then
    CONTAINER="${CONTAINER:-singularity}"
    rc=0
    for t in "${TARGETS[@]}"; do
        if smoke_ok "$t"; then log "  $t: OK"; else log "  $t: FAILED"; rc=1; fi
    done
    exit $rc
fi

preflight
CONTAINER="${CONTAINER:-singularity}"
mkdir -p "$PNK_HOME/logs" "$PNK_HOME/cache"
LOG_FILE="$PNK_HOME/logs/install.$(date +%Y%m%d-%H%M%S).log"
{ echo "pnakogenes_install.sh $VERSION — $(date '+%Y-%m-%d %H:%M:%S')"
  echo "User: $(whoami)  Host: $(hostname)  Command: $0 ${REQUESTED[*]+${REQUESTED[*]}}"; } >>"$LOG_FILE"
log "  Install log  : $LOG_FILE"

TEMPLATE_DEST="$PNK_HOME/gaqet_databases.yaml"
if [ ! -e "$TEMPLATE_DEST" ]; then
    cp "$REPO/install/gaqet_databases.template.yaml" "$TEMPLATE_DEST"
    log "  Wrote $TEMPLATE_DEST — fill in the database paths before running GAQET"
fi

STATUS_LINES=()
failed=0
for t in "${TARGETS[@]}"; do
    name="${t%%:*}"; ver="${t#*:}"
    banner "$name $ver"
    fn="install_${name}_$(echo "$ver" | tr . _)"
    mfn="models_${name}_$(echo "$ver" | tr . _)"
    if [ "$FORCE" = 0 ] && ! half_made "$t" && smoke_ok "$t"; then
        log "  $t already installed and working — skipped (use --force to reinstall)"
        if declare -F "$mfn" >/dev/null; then
            rm -f "$LOG_FILE.models_added"
            set +e
            ( set -e; "$mfn" )
            rc=$?
            set -e
            if [ $rc -ne 0 ]; then
                log "  $t models FAILED (exit $rc) — see $LOG_FILE"
                STATUS_LINES+=("$name $ver models-failed -"); failed=1; continue
            fi
            if [ -s "$LOG_FILE.models_added" ]; then
                STATUS_LINES+=("$name $ver models-added ok"); rm -f "$LOG_FILE.models_added"; continue
            fi
        fi
        STATUS_LINES+=("$name $ver skipped ok")
        continue
    fi
    set +e
    ( set -e; "$fn" )
    rc=$?
    set -e
    if [ $rc -ne 0 ]; then
        log "  $t install FAILED (exit $rc) — see $LOG_FILE"
        STATUS_LINES+=("$name $ver failed -"); failed=1; continue
    fi
    if smoke_ok "$t"; then
        STATUS_LINES+=("$name $ver installed ok")
    else
        log "  $t installed but its smoke test FAILED — see $LOG_FILE"
        STATUS_LINES+=("$name $ver failed smoke"); failed=1
    fi
done

if [ "$REGISTER" = 1 ]; then
    run_logged conda config --append envs_dirs "$PNK_HOME/envs"
    log "  conda envs_dirs now includes $PNK_HOME/envs (conda activate <name> works)"
fi

banner "Status"
log "$(printf '  %-10s %-9s %-10s %s' TOOL VERSION STATUS SMOKE)"
for line in "${STATUS_LINES[@]}"; do
    # shellcheck disable=SC2086
    log "$(printf '  %-10s %-9s %-10s %s' $line)"
done
log "  Activate an env with: conda activate $PNK_HOME/envs/pnakogenes_<tool>_v<version>"
log "  Run PnakoGENES with PNAKOGENES_HOME=$PNK_HOME (or the default ~/pnakogenes_tools)."
exit $failed
