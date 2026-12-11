# PnakoGENES v0.3.0 Installer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A per-user installer (`scripts/pnakogenes_install.sh`) that puts pinned tool builds under `$PNAKOGENES_HOME`, and a runner that finds them through `registry/default.yaml`, smoke-tests them before any GPU work, binds the data folders into containers, and reads GAQET database paths from a user-filled file.

**Architecture:** The two scripts share a naming rule, not generated files. Smoke tests are defined once, as `check:` commands in the registry. The installer runs them through `PnakoGENES.py --check_tools`, so bash never parses YAML. JSON bookkeeping (`install_manifest.json`) is done by a small Python module that the installer calls.

**Tech Stack:** Python 3.10+ (pyyaml), bash (`set -euo pipefail`), conda/mamba ≥ 23, Apptainer/Singularity; tests with unittest and stub executables on `PATH`.

**Spec:** `docs/superpowers/specs/2026-12-11-installer-design.md`

## Global Constraints

- Layout: `$PNAKOGENES_HOME` (default `~/pnakogenes_tools`) holds `images/<tool>_v<ver>.sif`, `sw/ANNEVO_v<ver>/`, `models/<tool>/…`, `envs/pnakogenes_<tool>_v<ver>/` (conda `-p`), `gaqet_databases.yaml`, `install_manifest.json`, `logs/install.<YYYYmmdd-HHMMSS>.log`.
- Recipes v0.3.0: helixer 0.3.8, tiberius 2.0.9, annevo 2.3.3 (commit `42c920f70f52f96c7c06c665a639ec47d9304fff`, the lab installer's `PIN_ANNEVO_PKGS`), gaqet 1.17.6 (`gaqet=1.17.6`, channel `victorgcb`), agat 1.7.0 (`agat=1.7.0`, always installed). No Helixer 0.3.4.
- Nothing is written outside `$PNAKOGENES_HOME`, except `~/.condarc` with `--register_envs`.
- `PYTHONNOUSERSITE=1` for every smoke test and every `conda run`.
- Databases file: path keys only (`OMARK_db`, `PROTHOMOLOGY_tags`, `INTERPROSCAN`). Any other key stops the run. Empty values are ignored.
- Precedence: profile < `gaqet_databases.yaml` < `--gaqet_config` < flags.
- `salvia.yaml` behaviour is unchanged: named envs use `-n`, and its own `--bind /data` stays.
- Exit codes: runner unchanged (2 = validation, which includes a failed smoke check). Installer: 0 only if every requested tool installed and passed its smoke test; 1 if any failed; 2 for bad arguments or a failed preflight.
- Follow the blueprint: VERSION, quote banner, run log, `--dry_run` (installer: print the plan, install nothing).
- Run the tests with `cd test && python3 -m unittest`.

## Review Focus

1. **`$PNAKOGENES_HOME` given as a relative path, with a trailing `/`, or with spaces.** Expected: the installer and the runner both resolve it to the same absolute, normalised path. Tests in Tasks 1 and 6.
2. **An install interrupted mid `conda create` or mid image pull.** Expected: the next run sees a failed smoke test or a `.partial` file, removes it and redoes that item. Test in Task 6.
3. **A container bind for a path that doesn't exist yet,** e.g. the output folder before it is created. Apptainer refuses to bind it. Expected: binds are computed after the output dirs are created and include only existing, deduplicated, resolved dirs. Test in Task 2.
4. **A databases file left as the empty template while GAQET is on.** Expected: the run stops with exit 2, naming the file and the key, before any prediction. If only analyses that don't need paths are on, it runs. Test in Task 4.
5. **Running with `--registry registry/salvia.yaml` after these changes.** Expected: commands are identical to v0.2.1, and there are no `check:` entries, so no smoke checks run. Test in Task 3.

---

### Task 1: Registry: `$PNAKOGENES_HOME`, envs by path, `check:`, default.yaml

**Files:**
- Modify: `pnakogenes/registry.py`, `pnakogenes/runner.py` (`wrap_runtime` conda branch)
- Create: `registry/default.yaml`
- Test: `test/test_registry_v3.py`

**Interfaces:**
- Produces:
  - `registry.pnakogenes_home() -> Path`: `$PNAKOGENES_HOME` resolved, else `~/pnakogenes_tools`; always absolute and normalised.
  - `ToolSpec.check`, `StepSpec.check`, `QcSpec.check`: each `list[str] | None`.
  - `registry.default_registry_path(repo_root)`: `$PNAKOGENES_REGISTRY` else `repo_root/registry/default.yaml`.
  - `runner.conda_prefix_args(env: str) -> list[str]`: `["-p", env]` if `"/"` in env, else `["-n", env]`.

- [ ] **Step 1: Write failing tests** in `test/test_registry_v3.py`:
  - `test_home_default_and_env`:
    - with the variable unset, `pnakogenes_home() == Path("~/pnakogenes_tools").expanduser()`;
    - with `PNAKOGENES_HOME="rel/dir/"`, it equals `Path.cwd() / "rel" / "dir"`;
    - a YAML `tool_dir: $PNAKOGENES_HOME/sw/X` loads as `str(pnakogenes_home() / "sw" / "X")` even when the variable is unset.
  - `test_conda_env_by_path`:
    - `wrap_runtime` of a conda spec with `conda_env="/h/envs/pnakogenes_annevo_v2.3.3"` gives `["conda","run","--no-capture-output","-p","/h/envs/pnakogenes_annevo_v2.3.3", …]`;
    - with `conda_env="GAQET"` it gives `-n GAQET`.
  - `test_check_field_parsed`: a tool with `check: [python, -c, "import numba"]` loads with that list; a tool without one loads with `None`.
  - `test_default_registry_is_default_yaml`: with `PNAKOGENES_REGISTRY` unset, the path ends with `registry/default.yaml`.
  - `test_default_yaml_layout`: `load_registry` and `load_extras` on `registry/default.yaml` (with `PNAKOGENES_HOME=/h`) give:
    - `annevo 2.3.3` with `conda_env == "/h/envs/pnakogenes_annevo_v2.3.3"`;
    - `helixer 0.3.8` with `image == "/h/images/helixer_v0.3.8.sif"`;
    - the `agat_gxf2gxf` step with env `/h/envs/pnakogenes_agat_v1.7.0`;
    - GAQET `1.17.6` with env `/h/envs/pnakogenes_gaqet_v1.17.6`;
    - every tool, step and GAQET entry having a non-empty `check`;
    - no container entry with `/data` in `container_args`;
    - no profile with path-type keys (`OMARK_db`, `PROTHOMOLOGY_tags`).
- [ ] **Step 2: Run** `cd test && python3 -m unittest test_registry_v3`. Expected: FAIL (AttributeError `pnakogenes_home`, default path is `salvia.yaml`).
- [ ] **Step 3: Implement.**
  - `_expand` replaces `$PNAKOGENES_HOME` and `${PNAKOGENES_HOME}` with `str(pnakogenes_home())` before `expandvars`.
  - `check` is parsed through `_optional_list` in `_parse_tool`, `_parse_step` and `_parse_qc`, with each item `_expand`ed.
  - `default.yaml` is copied from `salvia.yaml`'s structure, with these changes:
    - paths are under `$PNAKOGENES_HOME`, following the Global Constraints layout;
    - Helixer models are at `$PNAKOGENES_HOME/models/helixer/<lineage>/<file>.h5`;
    - ANNEVO models are at `$PNAKOGENES_HOME/models/annevo/2.3.3/ANNEVO_<lineage>.pt`;
    - container_args have no binds: helixer `[exec, --nv]`, tiberius `[run, --nv, --cleanenv]`;
    - the embryophyta profile keeps only Analysis, BUSCO_lineages, DETENGA_db and Intron_Threshold.
  - `check:` commands:
    - helixer `[Helixer.py, --help]`;
    - tiberius `[/usr/bin/python3, /opt/Tiberius/tiberius.py, --help]`;
    - annevo `[python, -c, "import os, sys, torch, numba, h5py, torchmetrics, pandas, Bio, BCBio; sys.exit(0 if os.path.isfile('{tool_dir}/annotation.py') else 1)"]`. Check commands are filled with `runner.fill_template` using `{tool_dir}` only;
    - agat `[agat_convert_sp_gxf2gxf.pl, --help]`;
    - gaqet `[GAQET, -v]`.
  - Comments mark the values to confirm while building in Task 6 (image tags, ANNEVO model source).
- [ ] **Step 4: Run** the full suite. Expected: all pass. Tests that relied on the salvia default must pass `--registry` explicitly; fix them in this step.
- [ ] **Step 5: Commit** `Registry: PNAKOGENES_HOME layout, envs by path, check commands, default.yaml`.

### Task 2: Container binds at run time

**Files:**
- Modify: `pnakogenes/runner.py` (`wrap_runtime`), `pnakogenes/preflight.py`, `pnakogenes/pipeline.py` (`Context`, `predictor_command`, the GAQET calls), `pnakogenes/postprocess.py`, `pnakogenes/gaqet.py` (`command`, `plot_command`), `pnakogenes/cli.py` (`prepare`)
- Test: `test/test_binds.py`

**Interfaces:**
- Consumes: `registry.pnakogenes_home()` (Task 1).
- Produces:
  - `preflight.container_binds(dirs: list[Path]) -> list[str]`: resolved, existing, deduplicated, sorted; a dir already inside another listed dir is dropped.
  - `wrap_runtime(spec, command, container_exe, binds: list[str] = ())`: for containers gives `[exe, *container_args, "--bind", ",".join(binds), image, *command]`, adding nothing when `binds` is empty.
  - `Context.binds: list[str]` (default `[]`).
  - `postprocess.run_steps(..., binds=())`, `gaqet.command(..., binds=())`, `gaqet.plot_command(..., binds=())`.

- [ ] **Step 1: Write failing tests:**
  - `test_binds_dedup_nested_missing`: dirs `[a, a/b, c-missing, symlink→a]` give `[str(a.resolve())]`.
  - `test_wrap_runtime_binds`: a container spec gives `--bind`, `"/x,/y"` right before the image; a conda spec is unchanged.
  - `test_dry_run_shows_binds`: a test-registry tool `fakecont` with runtime container, `image: $PNAKOGENES_TEST/fake.sif` and container_exe a stub. Its `--dry_run` predict line contains `--bind` with the genome's dir, the output dir and `pnakogenes_home()` if it exists.
- [ ] **Step 2: Run.** Expected: FAIL (no `container_binds`).
- [ ] **Step 3: Implement.** `prepare` creates results/workdir/logs before computing the binds, from:
  - the genome's parent;
  - each reference's parent;
  - `--output`;
  - `pnakogenes_home()`;
  - each GAQET database path's parent, when GAQET is on.

  `ctx.binds` is then passed through every `wrap_runtime` caller.
- [ ] **Step 4: Run** the full suite. Expected: all pass.
- [ ] **Step 5: Commit** `Runner: bind genome, output, references and tools folder into containers`.

### Task 3: Smoke checks in the runner

**Files:**
- Modify: `pnakogenes/preflight.py`, `pnakogenes/cli.py`, `test/registry_test.yaml`
- Create: `test/fake_check.py` (exits 3 and prints `fake check failed` when `FAKECHECK_FAIL=1`, else exits 0)
- Test: `test/test_checks_run.py`

**Interfaces:**
- Consumes: `.check` fields (Task 1), `Context.binds` and the `wrap_runtime` binds (Task 2).
- Produces:
  - `preflight.run_checks(targets: list[tuple[str, ToolSpec | StepSpec | QcSpec]], container_exe: str, binds: list[str], logger) -> None`. Each target with a `check` runs once (label `tool version`), through `runner.run_logged` into `$TMPDIR` with `PYTHONNOUSERSITE=1` for conda/local. On failure it raises `ValidationError` with the label, the exit code and `utils.tail_lines` of the output.
  - CLI `--check_tools TOOL:VERSION[,TOOL:VERSION…]`: runs the checks for those tools, plus the default post-processing steps and the latest GAQET when `gaqet` is named; prints `tool version: OK|FAILED`; exits 0, or 2 on any failure.
  - `--check_registry` also runs every check.
  - `prepare` runs the checks for the items' tools, their steps and the GAQET run, after `check_paths` and before the GPU check.
  - **Not installed:** when `check_paths` finds missing paths under `pnakogenes_home()`, the error adds: `tools not installed in <home>: run scripts/pnakogenes_install.sh --<tool> <version>, or use --registry for another registry`.

- [ ] **Step 1: Write failing tests.** `registry_test.yaml` gives `fakepred 1.0` and `fake_agat` the check `[python3, $PNAKOGENES_TEST/fake_check.py]`.
  - `test_failed_check_stops_before_prediction`: with `FAKECHECK_FAIL=1`, a run exits 2, stderr contains `fake check failed` and `fakepred 1.0`, and `$FAKE_CALLS` has no `pred` line.
  - `test_not_installed_hint`: with `--registry registry/default.yaml`, `PNAKOGENES_HOME` an empty temp dir and `--run annevo:2.3.3:Magnoliopsida`, the run exits 2 and stderr contains `pnakogenes_install.sh --annevo 2.3.3`.
  - `test_check_tools_cli`: `--check_tools fakepred:1.0` exits 0 and prints `fakepred 1.0: OK`. With `FAKECHECK_FAIL=1` it exits 2. An unknown `nope:1` exits 2, naming the versions available.
  - `test_salvia_unchanged`: `--registry registry/salvia.yaml --dry_run` with `--run helixer:0.3.8:land_plant` on the test genome prints a predict line equal to v0.2.1's (`exec --nv --bind /data <image> Helixer.py …`, with no extra `--bind` beyond the runtime binds, which only appear when they exist). It runs no check. Skip the test if the salvia paths are missing, as on a laptop, and instead assert on `wrap_runtime` output built from the salvia spec.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** as in the Interfaces above.
- [ ] **Step 4: Run** the full suite. Expected: all pass.
- [ ] **Step 5: Commit** `Runner: smoke checks before any GPU work; --check_tools`.

### Task 4: GAQET databases file

**Files:**
- Modify: `pnakogenes/gaqet.py`, `pnakogenes/runner.py` (`run_logged` gains `path_prepend: str | None = None`), `pnakogenes/pipeline.py` (`assess_item` passes it)
- Create: `install/gaqet_databases.template.yaml`
- Test: `test/test_gaqet_databases.py`

**Interfaces:**
- Consumes: `registry.pnakogenes_home()`.
- Produces:
  - `gaqet.DB_KEYS = ("OMARK_db", "PROTHOMOLOGY_tags", "INTERPROSCAN")`.
  - `gaqet.databases_path() -> Path | None`: `pnakogenes_home()/gaqet_databases.yaml` if it exists.
  - `resolve_settings(..., databases: Path | None = None)` merges after the profile and before `--gaqet_config`. Empty values and an empty file are ignored; a non-`DB_KEYS` key raises `ValidationError` naming the file and the key.
  - `validate_settings(settings, databases: Path | None = None)`: when a required path key is missing and a databases file was used, the message names that file.
  - `write_config` drops `INTERPROSCAN`.
  - `db_paths` includes `INTERPROSCAN`.
  - `run_logged(..., path_prepend)` puts `Path(INTERPROSCAN).parent` first on `PATH`.

- [ ] **Step 1: Write failing tests:**
  - `test_precedence_with_databases`: the profile has no OMARK_db, the databases file sets it, and `--gaqet_config` overrides it, in that order.
  - `test_empty_template_ignored_but_reported`: copying the template and running `testprofile` with OMARK on gives exit 2, with the template path and `OMARK_db` in stderr and no `pred` call.
  - `test_name_key_rejected`: `BUSCO_lineages: [x]` in the databases file gives a ValidationError naming `BUSCO_lineages`.
  - `test_interproscan_dropped_and_on_path`: the written gaqet.yaml has no INTERPROSCAN. The fake GAQET (extend it: append `PATH` head to `$FAKE_CALLS`) sees the interproscan dir first on `PATH`.
  - `test_template_parses`: `yaml.safe_load` of the template gives exactly the `DB_KEYS`, all empty.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** The template's comments:
  - `OMARK_db`: must be the Jul2024 LUCA.h5, https://omabrowser.org/All.Jul2024/LUCA.h5. The GAQET README warns that later releases fail with the bundled OMArk.
  - `PROTHOMOLOGY_tags`: `- SWISSPROT: /path/uniprot_sprot.dmnd`, built with `diamond makedb`.
  - `INTERPROSCAN`: path to `interproscan.sh` of InterProScan 5.72, installed from GitHub with its data, as GAQET's README requires for DeTEnGA.
- [ ] **Step 4: Run** the full suite. Expected: all pass.
- [ ] **Step 5: Commit** `GAQET: user databases file (path keys only), InterProScan on PATH`.

### Task 5: Install manifest and provenance

**Files:**
- Create: `pnakogenes/manifest.py` (with a `python3 -m pnakogenes.manifest` CLI)
- Modify: `pnakogenes/pipeline.py` (`provenance`)
- Test: `test/test_manifest.py`

**Interfaces:**
- Produces:
  - `manifest.record(home: Path, tool: str, version: str, **fields: str) -> None`: upserts `{tool: {version: {...fields, "installed": iso-time}}}` in `home/install_manifest.json`, writing to `.partial` then renaming.
  - `manifest.entry(home, tool, version) -> dict | None`.
  - CLI: `python3 -m pnakogenes.manifest record --home H --tool T --version V [--field k=v …] [--sha256-of PATH]`. `--sha256-of` stores `sha256` computed with `utils.file_digest`.
  - The per-item summary's `provenance` gains `"install": manifest.entry(pnakogenes_home(), tool, version)` (`None` when it is absent).

- [ ] **Step 1: Write failing tests:**
  - `test_record_upsert_and_entry`: two records for different tools are both kept; re-recording replaces the entry; the file is valid JSON.
  - `test_cli_sha256`: the CLI with `--sha256-of` on a temp file stores its sha256.
  - `test_provenance_has_install`: a run with `PNAKOGENES_HOME` set to a temp dir containing a manifest entry for `fakepred 1.0` has that entry under `provenance.install`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the full suite. Expected: all pass.
- [ ] **Step 5: Commit** `Install manifest; installs recorded in provenance`.

### Task 6: The installer

**Files:**
- Create: `scripts/pnakogenes_install.sh`, `install/recipes.sh`
- Create: `test/stubs/{conda,apptainer,git,nvidia-smi}`, as executable Python stubs
- Test: `test/test_installer.py`

**Interfaces:**
- Consumes:
  - `PnakoGENES.py --check_tools` (Task 3), `--registry` default `registry/default.yaml`;
  - `python3 -m pnakogenes.manifest` (Task 5);
  - `install/gaqet_databases.template.yaml` (Task 4).
- Produces:
  - `recipes.sh` defines `RECIPE_VERSIONS=(helixer:0.3.8 tiberius:2.0.9 annevo:2.3.3 gaqet:1.17.6 agat:1.7.0)`, `DISK_GB_<tool>` estimates (helixer 6, tiberius 8, annevo 12, gaqet 6, agat 1; mark them as estimates) and one `install_<tool>_<ver with . → _>` function per entry.
  - `pnakogenes_install.sh`: flags `--helixer V --annevo V --tiberius V --gaqet V --prefix DIR --list --check --force --dry_run --register_envs --helixer_models L1,L2 --registry FILE --version`.

**Behaviour (from the spec):**
- **Preflight (exit 2 on failure):**
  - `python3` with yaml (else: create the `pnakogenes` env from `envs/pnakogenes.yaml`);
  - conda or mamba ≥ 23 (else: how to install Miniforge);
  - apptainer or singularity, if helixer or tiberius was asked for;
  - git;
  - free disk ≥ the sum of the `DISK_GB` values;
  - the NVIDIA driver shown, with a warning if it is below 525.60 (pytorch-cuda 12.1);
  - unknown versions rejected with the list of recipes.
- **Per tool:** if `--check_tools tool:ver` passes and `--force` is not set, the tool is `skipped`. Otherwise any half-made env, image or `.partial` is removed, the tool is installed, the manifest is recorded and the check is run; a failed check means `failed`. `agat:1.7.0` is added whenever any tool is requested.
- **Installs:**
  - envs: `conda create -y -p $HOME/envs/pnakogenes_<tool>_v<ver> --override-channels --strict-channel-priority -c conda-forge -c bioconda [...]`;
  - images: `pull` into `images/<name>.sif.partial`, then renamed;
  - ANNEVO: `git clone`, then `git -C … checkout <commit>`, into `sw/ANNEVO_v2.3.3`, with its models copied or linked into `models/annevo/2.3.3/`;
  - Helixer models: `fetch_helixer_models.py --custom-path $HOME/models/helixer` inside the image, for the chosen lineages.
- **Databases template:** copied to `$HOME/gaqet_databases.yaml` only if it is absent.
- **End:** a status table and the `conda activate <path>` hint. `--register_envs` runs `conda config --append envs_dirs $HOME/envs`.
- **Look up and ledger as rulings before coding the recipes:**
  - the exact Helixer and Tiberius Docker tags for 0.3.8 and 2.0.9;
  - where ANNEVO's `.pt` files are at that commit (`saved_model/`? Git LFS?);
  - how Tiberius 2.0.9 finds pre-downloaded weights (if there is no offline mechanism, weights download on first use; document that);
  - whether `fetch_helixer_models.py` takes a lineage filter.

  Use public GitHub and Docker Hub pages only.

- [ ] **Step 1: Write failing tests** (stubs first on `PATH`, `PNAKOGENES_HOME` a temp dir with a space in its name; the stubs append their argv to `$STUB_CALLS`, `conda create -p X` makes `X/bin`, `pull` writes the target, `git clone` makes the dir with `annotation.py` and `saved_model/ANNEVO_Magnoliopsida.pt`, and `conda run`/`apptainer exec` exit `$STUB_SMOKE_RC` (default 0)):
  - `test_unknown_version`: `--annevo 9.9` exits 2, listing `annevo:2.3.3`, with no stub calls.
  - `test_install_then_skip`: `--annevo 2.3.3 --gaqet 1.17.6` exits 0; the envs annevo/gaqet/agat exist under `envs/`; the manifest has the three entries; `gaqet_databases.yaml` exists. A second run exits 0 with all `skipped` and no `conda create` calls.
  - `test_force_reinstalls`: `--force` gives `conda create` calls again.
  - `test_smoke_failure`: with `STUB_SMOKE_RC=1` it exits 1, and the status table shows `failed`.
  - `test_template_not_overwritten`: an edited `gaqet_databases.yaml` is unchanged after a run.
  - `test_partial_image_redone`: a pre-existing `images/helixer_v0.3.8.sif.partial` is replaced; the final `.sif` exists and the `.partial` doesn't.
  - `test_recipes_match_default_yaml`: the `RECIPE_VERSIONS` parsed from `recipes.sh` (regex on that line) equal the set of `tool:version` in `default.yaml` tools ∪ `agat:<step version>` ∪ `gaqet:<qc versions>`.
  - `test_relative_home`: `PNAKOGENES_HOME=rel` (cwd = temp) installs into the absolute `temp/rel`, and `--check_tools` from another cwd with the same absolute value passes.
  - `test_dry_run_installs_nothing`: `--dry_run` exits 0 with no create/pull/clone calls.
- [ ] **Step 2: Run.** Expected: FAIL (no script).
- [ ] **Step 3: Implement** `recipes.sh` and the installer (logging helpers, quote banner, run log under `$HOME/logs/`).
- [ ] **Step 4: Run** the full suite, plus `bash -n scripts/pnakogenes_install.sh` and `shellcheck` if available. Expected: all pass.
- [ ] **Step 5: Commit** `pnakogenes_install.sh: per-user pinned installs under PNAKOGENES_HOME`.

### Task 7: Docs and release v0.3.0

**Files:**
- Modify: `README.md` (new "Installation" section before Usage, with the installer synopsis, layout tree, databases file, `--register_envs`, Salvia note `--registry registry/salvia.yaml`; options table: `--check_tools`), `registry/README.md` (`check:`, `$PNAKOGENES_HOME`, envs by path), `CHANGELOG.md` `[v0.3.0] — 2026-12-11`, `CITATION.cff`, `pnakogenes/__init__.py` `VERSION="v0.3.0"`, README badge, `envs/pnakogenes.yaml` comment (tools come from the installer), `test/README.md` (stubs)
- Test: the existing suite

- [ ] **Step 1:** Update the docs as listed. Run the blueprint's dependency-audit and secret-scan greps from CLAUDE.md. Expected: no new third-party imports (yaml only) and no secret hits.
- [ ] **Step 2: Run** the full suite. Expected: all pass.
- [ ] **Step 3: Commit** `v0.3.0: per-user installer, default registry, smoke checks, databases file`.
