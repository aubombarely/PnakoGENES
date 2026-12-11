# PnakoGENES v0.3.0 — per-user tool installer

Status: draft for approval (2026-12-11); builder check done

## Why

The first real run on Salvia (2026-12-11, TAIR10) failed twice because of pre-existing
installs, not because of PnakoGENES:

- Helixer imported an old `pip --user` copy from `~/.local` inside its container
  (fixed in v0.2.1 with `PYTHONNOUSERSITE`).
- The user's hand-made `ANNEVO` conda env had no `numba`; the failure came after
  4 minutes of GPU work.

The user wants PnakoGENES to **install the tools it runs** instead of trusting whatever
each account already has, **one copy per user**, so it also works on machines other
than Salvia.

## Goals

1. A separate install script (user's request):
   `scripts/pnakogenes_install.sh --helixer 0.3.8 --annevo 2.3.3 --tiberius 2.0.9 --gaqet 1.17.6`
   Each flag is optional; only the tools named are installed.
2. Everything goes into one folder per user, `$PNAKOGENES_HOME` (default
   `~/pnakogenes_tools`), **including the conda envs**, created by path as
   `$PNAKOGENES_HOME/envs/pnakogenes_<tool>_v<version>` (user's choice, 2026-12-11). Pointing
   `--prefix` at a large disk moves everything; deleting the folder uninstalls everything;
   two installs in different folders never collide.
3. The runner (`scripts/PnakoGENES.py`) finds those installs through a shipped registry,
   `registry/default.yaml`, that refers to the fixed layout. Nothing is generated.
4. Every installed tool has a smoke test. The installer runs it after installing, and the
   runner runs it in the preflight (and `--dry_run`), so a broken env stops the run in
   seconds, before any GPU work.
5. GAQET databases are **not** installed. They are paths in a config file that the user
   fills in.

## Non-goals

- No shared/central install (user's decision: per user).
- No database downloads (BUSCO, OMArk LUCA.h5, SwissProt DIAMOND db).
- No conda installation. If neither `conda` (≥ 23) nor `mamba` is found, the installer
  stops and says how to install Miniforge.
- No Docker runtime; containers run with Apptainer or Singularity, as now.

## Anti-goals

- An install that "succeeds" but fails at run time: every install ends with its smoke
  test, and a failed smoke test is a failed install.
- Floating versions: every package, image tag and git commit is pinned in the recipe.
- Touching anything outside `$PNAKOGENES_HOME` (no `~/.bashrc` edits, no changes to other
  envs; `~/.condarc` only with `--register_envs`).

## Approaches considered

1. **Fixed layout + shipped registry (chosen by the user).** The installer puts each item
   at a path given by a naming rule; `registry/default.yaml` uses the same rule through
   `$PNAKOGENES_HOME`. The two scripts share only the rule.
2. **Installer writes the registry.** More flexible about locations, but YAML written from
   bash is fragile and goes stale when something is moved or reinstalled by hand.
   Rejected.
3. **`PnakoGENES.py --install` in Python.** Rejected: the user asked for a separate install
   script.

## Layout (the naming rule)

```
$PNAKOGENES_HOME/                         default ~/pnakogenes_tools
├── images/helixer_v0.3.8.sif
├── images/tiberius_v2.0.9.sif
├── sw/ANNEVO_v2.3.3/                     git clone at the pinned commit
├── models/helixer/<lineage>/<file>.h5    fetch_helixer_models.py --custom-path
├── models/annevo/2.3.3/ANNEVO_<lineage>.pt
├── models/tiberius/…                     pre-downloaded weights (see below)
├── gaqet_databases.yaml                  template written once; the user fills it in
├── envs/pnakogenes_annevo_v2.3.3/        conda create -p (likewise _gaqet_v1.17.6, _agat_v1.7.0)
├── install_manifest.json                 what was installed, when, checksums, smoke results
└── logs/install.<YYYYmmdd-HHMMSS>.log
```

**AGAT has its own env, `pnakogenes_agat_v1.7.0` (`agat=1.7.0`, the lab installer's pin).** It is
installed automatically with any tool, because every annotation goes through AGAT, so a
Helixer-only install still works. *(My call, after the builder check: tying AGAT to the
GAQET env would make "Helixer only" fail after the GPU work.)* `default.yaml` points the
`agat_gxf2gxf` step at this env; `salvia.yaml` keeps using the GAQET env.

## Recipes (pinned, v0.3.0)

One file in the repo, `install/recipes.sh`, sourced by the installer. It has one block
per `tool:version`, and it is the only place a version is defined.

| Tool | Version | How | Source |
|---|---|---|---|
| ANNEVO | 2.3.3 | conda env from the lab installer's manual-route pins (python 3.10, pytorch 2.1.0, pytorch-cuda 12.1, mkl<2024.1, numpy 1.26.4, bcbio-gff 0.7.1, h5py 3.14, torchmetrics 0.8.2, pandas 2.3.3, tqdm 4.67.1, numba 0.65.1, setuptools<80) + clone of github.com/xjtu-omics/ANNEVO at commit `42c920f70f52f96c7c06c665a639ec47d9304fff` | `sysadmin/annotation_beglab/install_annotation_beglab.sh` |
| AGAT | 1.7.0 | conda env `agat=1.7.0` (bioconda); always installed | lab installer |
| GAQET | 1.17.6 | conda env `gaqet=1.17.6` from channel `victorgcb` (+ conda-forge, bioconda) | same |
| Helixer | 0.3.8 | `apptainer/singularity pull docker://gglyptodon/helixer-docker:helixer_v0.3.8…` (exact tag to confirm on Docker Hub); models with `fetch_helixer_models.py --custom-path` run inside the image (Zenodo record 17850139 holds the same files) | Helixer and helixer-docker READMEs |
| Tiberius | 2.0.9 | pull `docker://gaiusaugustus/tiberius:<tag for 2.0.9>`; weights pre-downloaded into `models/tiberius/` so runs need no internet | Tiberius README, docs/singularity_image.md |

Helixer 0.3.4 is not in the installer: the helixer-docker README warns that images older
than v0.3.8 trust a compromised root CA (October 2026 security note).

**To confirm while building (the builder checks; the design does not depend on them):**
the exact Helixer and Tiberius image tags; where ANNEVO's `.pt` models come from at that
commit (the README uses `saved_model/ANNEVO_<lineage>.pt`; possibly Git LFS); how
Tiberius stores and finds pre-downloaded weights.

## Installer behaviour

- **Flags:** `--helixer V`, `--annevo V`, `--tiberius V`, `--gaqet V`, `--prefix DIR`
  (overrides `$PNAKOGENES_HOME`), `--list` (versions with a recipe), `--check` (re-run the
  smoke tests only), `--force` (reinstall what is already installed),
  `--helixer_models land_plant,fungi,…` (default: all four lineages; lineage models are a
  few hundred MB each).
- **Unknown version:** stop before doing anything, and list the versions that have a
  recipe.
- **Idempotent:** an item that is already installed and passes its smoke test is skipped.
  A half-made env or a partial download is removed and redone; downloads are written to
  `.partial` and renamed when complete, as in the runner.
- **Preflight:** conda/mamba ≥ 23 found; Apptainer/Singularity found if Helixer or
  Tiberius was asked for; `git` found; free disk under the prefix and under the conda
  envs dir against a per-tool estimate; NVIDIA driver version shown, with a warning if it
  is too old for the recipe's CUDA (ANNEVO's pytorch-cuda 12.1).
- **Smoke tests** (from the lab installer): AGAT `agat_convert_sp_gxf2gxf.pl --help`; ANNEVO `python -c "import torch, numba, h5py,
  torchmetrics, pandas, Bio, BCBio"` and `annotation.py` present; GAQET `GAQET -v`
  reporting the pinned version, and `agat_convert_sp_gxf2gxf.pl --help`; Helixer
  `Helixer.py --help` in the image; Tiberius `tiberius.py --help` in the image.
- **User site packages:** every smoke test and every `conda run` sets
  `PYTHONNOUSERSITE=1`, so `~/.local` cannot leak in.
- **Env names in conda:** `--register_envs` (opt-in) adds `$PNAKOGENES_HOME/envs` to
  conda's `envs_dirs` (`conda config --append envs_dirs …`), so `conda activate
  pnakogenes_annevo_v2.3.3` works by name. It is off by default because it edits
  `~/.condarc`, which is outside the tools folder. The final message always shows the
  `conda activate <path>` form.
- **Output:** a status table at the end (tool, version, installed / skipped / failed,
  smoke ok / failed) and `install_manifest.json`. The exit code is 0 only if every
  requested tool passed.
- **Bash, with `set -euo pipefail`,** and the blueprint's log/banner/quote conventions.

## Runner changes

- **Envs by path:** a registry `conda_env` value that contains `/` is a path and runs as
  `conda run -p <path>`; a bare name keeps `-n <name>`, so `salvia.yaml` is unchanged.

- **Container binds at run time** *(my call, after the builder check)*. `default.yaml` has no
  fixed `--bind /data`. The runner adds `--bind` for the directories holding the genome,
  the reference GFFs, `--output` and `$PNAKOGENES_HOME`, deduplicated and resolved. This is
  what makes Helixer and Tiberius work on servers without `/data`. `salvia.yaml` keeps its
  explicit binds; the runner's binds are added on top.
- **`$PNAKOGENES_HOME` unset:** the runner uses `~/pnakogenes_tools`, the installer's default.
  If the folder or `install_manifest.json` is missing, the error names
  `pnakogenes_install.sh` and `--registry`.

- **Default registry:** `$PNAKOGENES_REGISTRY`, else `registry/default.yaml` (was
  `salvia.yaml`). `salvia.yaml` stays for the shared Salvia paths, used with
  `--registry registry/salvia.yaml`.
- `default.yaml` holds the same tool versions as `install/recipes.sh`. A test fails if
  either has a version the other lacks.
- **Smoke test per tool** in the registry (`check:` command, same as the installer's). The
  preflight runs it once per `tool:version` in the run and stops with exit 2 and the
  command's output if it fails. `--check_registry` runs them too.
- **Databases:** if `$PNAKOGENES_HOME/gaqet_databases.yaml` exists, it is read as a GAQET
  config. Precedence becomes: profile < `gaqet_databases.yaml` < `--gaqet_config` < flags.
  The profiles in `default.yaml` hold only clade settings (BUSCO lineage, DETENGA db
  name, Analysis); the paths come from the databases file. An empty path for an analysis
  that is switched on stops the run with the file's path and the key to fill in (the
  existing validation already names the missing key).
- **Template:** the installer writes `gaqet_databases.yaml` once, never overwriting it. It
  holds only the path-type keys, each empty, with a comment on where to get it:
  - `OMARK_db`: must be the **Jul2024** `LUCA.h5` (https://omabrowser.org/All.Jul2024/LUCA.h5).
    The GAQET README warns that the OMArk bundled with GAQET fails with the May 2026 release.
  - `PROTHOMOLOGY_tags`: SwissProt (and optionally TrEMBL) DIAMOND dbs (`diamond makedb`).
  - `INTERPROSCAN`: path to `interproscan.sh`. GAQET's DeTEnGA needs InterProScan 5.72
    installed from GitHub with its data, because the conda package has no databases. That
    is tens of GB, so it is treated like a database: the runner puts its directory first on
    GAQET's `PATH`. *(My call.)*
  Name-type keys (`BUSCO_lineages`, `DETENGA_db`, `Analysis`) stay in the registry profiles.
  The databases file may contain only path keys; any other key stops the run with a
  message, so it cannot silently override a clade setting.
- **BUSCO lineages are downloaded by BUSCO at run time** into GAQET's work folder. GAQET
  1.17.6 has no offline-path key in its README. Accepted for v0.3.0, with internet needed
  for the BUSCO analysis. The builder checks whether GAQET forwards an offline BUSCO path;
  if it does, add `BUSCO_downloads` to the template.
- **Provenance:** the run summary records the `install_manifest.json` entry for each tool
  used: version, commit, image checksum and install date.

## Tests

- **Installer:** run against stub `conda`, `apptainer` and `git` executables placed first
  on `PATH`, which record their calls. Cases: unknown version, idempotent second run,
  `--force`, a smoke failure giving exit 1, the template not being overwritten, and a
  `.partial` download being redone.
- **Runner:** default registry choice; the databases file merge and its precedence; the
  smoke check stopping a run (exit 2) before any prediction; the recipes ↔ default.yaml
  version match.

## Left to the builder

- How the recipe blocks are laid out in `recipes.sh`.
- The disk estimates per tool.
- The exact wording of messages.
- Whether `--check` shares code with the runner's smoke check: the two may duplicate the
  commands, but the cross-check test must keep them equal.
