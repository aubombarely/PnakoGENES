# Changelog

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
