# Changelog

## [v0.7.1] — 2026-12-20

### Fixed
- `--gpu N` now also reaches containers run with `--cleanenv` (Tiberius): the GPU choice
  is passed as `SINGULARITYENV_CUDA_VISIBLE_DEVICES` and `APPTAINERENV_CUDA_VISIBLE_DEVICES`
  as well as `CUDA_VISIBLE_DEVICES`. Before, `--cleanenv` dropped it, so Tiberius saw
  every GPU and always used GPU 0; with parallel runs on other GPUs it ran out of GPU
  memory there (P54 pilot on Salvia, 2026-12-19).

## [v0.7.0] — 2026-12-16

### Added
- Functional annotation with AHRD (`--ahrd`, `--ahrd_version`, `--ahrd_xmx`): after GAQET
  assesses an annotation, GAQET2AHRD.py (GenoToolBoxPlus v0.3.1) reads GAQET's SwissProt
  and TrEMBL DIAMOND commands from GAQET.log.txt, writes the AHRD config with GO term
  transfer from the UniProt GOA file, and runs AHRD. Output: `results/<label>.AHRD.tsv`
  and `<label>.AHRD.summary.txt`. Resumes like GAQET (redone when GAQET runs again or
  the AHRD settings change); a failed AHRD run keeps the other results (exit 1).
- Every AHRD input is checked before anything runs: GAQET on, PROTHOMOLOGY not skipped,
  `SWISSPROT` and `TREMBL` tags, each database's `.fasta` next to its `.dmnd`, and the
  GO file (`goa_uniprot_all.gaf` next to the SwissProt `.dmnd`, or the new `GOA_GAF` key
  of `gaqet_databases.yaml`).
- Installer `--ahrd 3.3.3`: env `pnakogenes_ahrd_v3.3.3` (openjdk 17, ant, python 3.11),
  AHRD built with `ant dist` at commit 858bcf7 (2023-06-16, after v3.3.3; GAF 2.2 GO
  regex), and GenoToolBoxPlus at commit c87a621. `--check_tools ahrd:3.3.3` smoke test.

## [v0.6.1] — 2026-12-15

### Changed
- GAQET profiles run a broad and a clade BUSCO dataset, as usual for plants:
  `embryophyta` = viridiplantae_odb12 + embryophyta_odb12; `aves` = vertebrata_odb12 +
  aves_odb12 (all on busco-data.ezlab.org, 2026-05-22). Annotations already assessed
  with one dataset are assessed again (the settings are part of the fingerprint).

## [v0.6.0] — 2026-12-15

### Added
- GAQET 2.1.0 (released 2026-12-14 on the victorgcb channel; brings PSAURON 1.1.0):
  installer recipe `--gaqet 2.1.0` (env `pnakogenes_gaqet_v2.1.0`) and registry entries
  in `default.yaml` and `salvia.yaml`. It is now the default GAQET (the highest version);
  `--gaqet_version 1.17.6` keeps the old one. Runs assessed with 1.17.6 are redone, since
  the GAQET version is part of the assessment fingerprint.
- `plot_command` placeholders `{prefix}` and `{format}` (GAQET_PLOT 2.x takes `-p/-f`),
  and an optional `plot_formats` list per GAQET version: formats it cannot draw (pdf for
  2.x) are drawn as png, with a log line.

### Changed
- An analysis that FAILED for any annotation is now left out of the plot for every
  annotation (was: only that annotation's cell emptied). GAQET_PLOT 2.x stops when an
  analysis is missing for some annotations only, and leaving it out for all keeps the
  comparison fair. The comparison table still records FAILED.

## [v0.5.4] — 2026-12-15

### Fixed
- Tools in conda envs could run a different copy of a program found earlier on PATH.
  `conda run` puts the env's `bin/` where the active env's was, so folders a shell rc
  file adds in front (on Salvia `~/.local/bin`, with an old `pip --user` PSAURON) still
  won, and PSAURON FAILED inside GAQET. Every conda-env command now runs with the env's
  `bin/` first on PATH (InterProScan's folder still goes ahead of it for GAQET).

## [v0.5.3] — 2026-12-15

### Fixed
- v0.5.2 broke the GAQET install: gaqet 1.17.6 already depends on `psauron` 1.1.3 (an
  exact pin), so the extra `psauron=1.0.6` made conda fail to solve. The pin is gone;
  the env gets PSAURON 1.1.3 from gaqet itself.
- A failed rebuild (`--force`) no longer leaves the tool with no env: the installer
  moves the old env aside, builds the new one, and puts the old env back if
  `conda create` fails.

## [v0.5.2] — 2026-12-15

### Fixed
- PSAURON FAILED in every GAQET run: the gaqet 1.17.6 conda package does not bring it,
  and GAQET then found a `~/.local` copy that cannot load. The installer now adds
  `psauron=1.0.6` to the GAQET env (GAQET2 asks for 1.0.4, not on bioconda), and the
  GAQET smoke test also imports PSAURON.
- A GAQET analysis marked `FAILED` crashed GAQET_PLOT 1.17.6 (TypeError). FAILED cells
  are now left empty in the plot input, kept in the comparison table, and named in the
  log; the assessment is not marked done, so the next run redoes it (also for runs that
  earlier versions marked done).

## [v0.5.1] — 2026-12-14

### Fixed
- GAQET was called with `--YAML` (as in GAQET2's README); GAQET 1.17.6 accepts only
  `--yaml`/`-i` and exited 2 on every annotation (Salvia, Bubo bubo). The test stand-in
  now uses GAQET's real option names.

## [v0.5.0] — 2026-12-14

### Added
- GAQET profile `aves` (birds): BUSCO `aves_odb12`, DeTEnGA `rexdb-metazoa`; give the
  species' NCBI taxid with `--taxid` for OMArk (e.g. 30461 for *Bubo bubo*).

## [v0.4.3] — 2026-12-13

### Fixed
- Helixer filled the system `/tmp` with its temporary prediction `.h5` (Bubo bubo,
  1.3 Gb genome, failed at 60 % after 5 h on Salvia). It now gets `--temporary-dir`
  pointing to the run's `workdir/tmp/<label>`, on the output disk.

### Added
- Registry placeholder `{tmpdir}`: a per-annotation scratch folder under `workdir/tmp/`,
  created before the predictor starts and deleted when it ends.

## [v0.4.2] — 2026-12-12

### Fixed
- A run crashed after Tiberius finished: the provenance record took the md5 of each
  model file, and Tiberius weights are a folder. Folders now get a digest of every
  file's relative path and content (`utils.path_digest`).
- Helixer `vertebrate`/`invertebrate` ran out of GPU memory on a 16 GB T4 (Salvia, Bubo
  bubo). Helixer now gets `--batch-size` from the registry: 8 for those 213,840-bp
  models, 32 (Helixer's default) otherwise.

## [v0.4.1] — 2026-12-11

### Fixed
- Installer: Helixer model download failed on the first install because
  `fetch_helixer_models.py` (v0.3.8 image) requires `models/helixer/` to exist; it is
  now created first. Found on Salvia.

## [v0.4.0] — 2026-12-11

### Added
- `pnakogenes_install.sh --container_exe EXE` chooses the container tool.

### Changed
- The installer prefers Singularity over Apptainer when both are installed (as the
  runs already did), and logs which one it uses.

## [v0.3.0] — 2026-12-11

### Added
- `scripts/pnakogenes_install.sh`: per-user, pinned installs of Helixer 0.3.8, Tiberius
  2.0.9, ANNEVO 2.3.3, GAQET 1.17.6 and AGAT 1.7.0 under `$PNAKOGENES_HOME` (default
  `~/pnakogenes_tools`), conda envs included (`envs/pnakogenes_<tool>_v<version>`).
  Recipes in `install/recipes.sh`; images from Docker Hub; Tiberius weights
  pre-downloaded; skips working installs, redoes interrupted ones, `--force`, `--check`,
  `--dry_run`, `--register_envs`, `install_manifest.json`.
- `registry/default.yaml` for that layout; it is now the default registry.
- Smoke tests (`check:` in the registry), run by the installer, `--check_tools`,
  `--check_registry` and before every run, so a broken environment stops a run before
  any GPU work.
- `$PNAKOGENES_HOME/gaqet_databases.yaml`: GAQET database paths filled in by the user
  (OMArk Jul2024 LUCA.h5, DIAMOND databases, InterProScan); precedence profile < this
  file < `--gaqet_config` < flags.
- Install records (`install_manifest.json`) in each annotation's run summary (`install`).

### Changed
- Containers get `--bind` for the genome, references, output, databases and
  `$PNAKOGENES_HOME` at run time, so they work on machines without `/data`.
- A registry `conda_env` with a `/` is run with `conda run -p`.
- The default registry is `registry/default.yaml` (was `salvia.yaml`; use
  `--registry registry/salvia.yaml` for the shared Salvia install).
- `--dry_run` creates the output folders (container binds need existing paths).
- `PYTHONNOUSERSITE=1` is now also set for conda and local runs, not only containers.
- `$PNAKOGENES_HOME` is resolved through symlinks, so it matches the container binds.
- GAQET: with a databases file, DETENGA needs `INTERPROSCAN` there; InterProScan's
  folder is put first on PATH inside the GAQET env (conda activation no longer hides it);
  a `PROTHOMOLOGY_tags` that is not a list is a clear error.
- A tool whose env or image is missing from `$PNAKOGENES_HOME` stops the run with the
  install command to use.
- Installer: reruns fetch missing or removed models; unknown `--helixer_models` /
  `--tiberius_models` names are rejected before anything is downloaded; weights are
  unpacked in a temp folder and moved into place; a tools folder with a space is
  rejected; a failing `nvidia-smi` or `conda --version` is no longer fatal; container
  caches and temp files go to `$PNAKOGENES_HOME/cache`; `~/.local` is ignored.

## [v0.2.1] — 2026-12-11

### Fixed
- Containers no longer load Python packages from `~/.local`: Singularity/Apptainer
  mount `$HOME`, and an old `pip --user` Helixer there broke Helixer 0.3.8 on Salvia
  (`ImportError: check_fasta_path`). `PYTHONNOUSERSITE=1` is now passed to every
  container through `SINGULARITYENV_`/`APPTAINERENV_` (conda/local tools unaffected).
- `tool_dir` paths are normalised (`$HOME` with a trailing `/` gave `ANNEVO//annotation.py`).

### Changed
- When a prediction, post-processing step, GAQET or GAQET_PLOT fails, the last 15
  lines of its log are copied into the run log, so the cause shows without opening it.

## [v0.2.0] — 2026-12-11

### Added
- `--run TOOL:VERSION:MODEL` (repeatable): several predictions on one genome,
  queued one after another on one GPU.
- `--reference_gff LABEL=FILE`: existing annotations post-processed and assessed
  alongside the predictions (seqID-overlap check, `--min_seqid_overlap`).
- Post-processing steps in the registry; AGAT `agat_convert_sp_gxf2gxf.pl` by
  default for every annotation (per-tool override, `--no_postprocess`).
- Micro-exon counts (internal exons ≤ `--microexon_max`, default 6 nt) per annotation.
- GAQET quality assessment of every annotation with the same settings: registry
  profiles (`embryophyta`), `--gaqet_config`, override flags, `--skip_gaqet`,
  `--no_gaqet`; settings fingerprint and database md5s recorded.
- `results/<genome>.GAQET.comparison.tsv` and the GAQET_PLOT figure (`--plot_format`).
- Combined summary `results/<genome>.pnakogenes.run_summary.json`.
- Disk-space check before a run (`disk_factor` per tool in the registry,
  `--skip_disk_check`).
- Resume after failure: `.partial` outputs renamed on success, `gaqet.done`
  marker with the settings fingerprint, statuses ran/skipped/redone/failed/not_run.

### Fixed
- A predictor that crashed after writing part of its GFF3 left a file that a
  rerun treated as finished.

### Changed
- Problems found before anything runs now exit with code 2 (was 1).
- One run log per invocation, `logs/Run_PnakoGENES.<genome>.<date-time>.log`.
- `--list` and `--check_registry` also cover post-processing, GAQET and profiles.

## [v0.1.0] — 2026-12-11

### Added
- `scripts/PnakoGENES.py` + `pnakogenes` package: run an ab initio gene predictor
  chosen by `--tool`, `--tool_version`, `--model` and `--gpu`.
- YAML registry (`registry/salvia.yaml`) with Helixer 0.3.8 / 0.3.4, Tiberius 2.0.9
  and ANNEVO 2.3.3 and their models; container, conda and local runtimes.
- Output `<genome>.<tool>.<version>.<model>.gff3` and a provenance
  `run_summary.json` (command, image/model/genome checksums, GPU, counts, resources).
- Pre-flight checks: registry paths, soft-masking vs model, GPU free.
- `--list`, `--check_registry`, `--dry_run`, `--force`, checkpointing, codecarbon.
- Tests with a fake predictor (`test/`), no GPU needed.
