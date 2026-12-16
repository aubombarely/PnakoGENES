<p align="center"><img src="assets/PnakoGENES_logo.svg" width="260"/></p>

<p align="center">
<img src="https://img.shields.io/badge/version-v0.7.0-teal"/>
<img src="https://img.shields.io/badge/python-3.10%2B-blue"/>
<img src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS-lightgrey"/>
· <a href="CHANGELOG.md">Changelog</a>
</p>

**PnakoGENES** runs one or several deep-learning *ab initio* gene predictors
(Helixer, Tiberius, ANNEVO, …) on one genome — each chosen by **tool, version
and model** from a registry, on the GPU you name — normalises every GFF3 with
AGAT, counts micro-exons, assesses every annotation (and any existing one you
add) with **GAQET**, and returns one comparison table, the GAQET_PLOT figure and
a provenance record of everything that ran. An interrupted run resumes where it
stopped.

*Name:* the **Pnakotic Manuscripts**, Lovecraft's oldest record of lost
knowledge, + **GENES**. The registry is the manuscript: every installed tool,
version and model, written down once and read by every run.

## Overview

| Module | What | Output |
|---|---|---|
| Registry | resolve tool / version / model, steps, GAQET, profiles | `--list`, `--check_registry` |
| Pre-flight | every check before anything runs: paths, genome soft-masking, GPU, reference seqIDs, GAQET settings, disk space | log (exit 2 on a problem) |
| Prediction queue | each `--run` in order, one at a time on one GPU | `workdir/predictions/<label>.raw.gff3` |
| Post-processing | AGAT `agat_convert_sp_gxf2gxf.pl` on every annotation (default; per-tool override) | `results/<label>.gff3` |
| Micro-exons | transcripts with an internal exon ≤ 6 nt (ANNEVO artifact) | run summaries, comparison table |
| GAQET queue | GAQET on every final annotation, same settings for all | `results/<label>.GAQET.stats.tsv` |
| Comparison | stacked GAQET rows + micro-exon columns; GAQET_PLOT | `results/<genome>.GAQET.comparison.tsv`, `<genome>.GAQET_plot.<fmt>` |
| Functional annotation (`--ahrd`) | AHRD descriptions + GO terms from GAQET's SwissProt/TrEMBL DIAMOND searches, via GAQET2AHRD.py (GenoToolBoxPlus) | `results/<label>.AHRD.tsv`, `<label>.AHRD.summary.txt` |
| Provenance | checksums, versions, statuses, resources | `results/<label>.run_summary.json`, `<genome>.pnakogenes.run_summary.json` |

`<label>` is `<genome>.<tool>.<version>.<model>` for a prediction and
`<genome>.reference.<LABEL>` for an existing annotation.

## Requirements

```bash
conda env create -f envs/pnakogenes.yaml
conda activate pnakogenes
```

| Dependency | Version | Why |
|---|---|---|
| Python | ≥ 3.10 | |
| pyyaml | 6.0.3 | read the registry |
| codecarbon | 3.3.2 (optional) | carbon footprint |
| singularity / apptainer | — | container tools (Helixer, Tiberius) |
| conda | ≥ 23 | conda tools (ANNEVO, AGAT, GAQET) |
| git, curl | — | the installer (ANNEVO code, Tiberius weights) |
| nvidia-smi | — | GPU checks |

The predictors, AGAT and GAQET are **not** in this environment: install them with
`scripts/pnakogenes_install.sh` (next section).

## Installation of the tools

`scripts/pnakogenes_install.sh` installs pinned builds of the tools **for your user**,
all under one folder, `$PNAKOGENES_HOME` (default `~/pnakogenes_tools`). The runner
finds them through `registry/default.yaml`.

```bash
conda activate pnakogenes
bash scripts/pnakogenes_install.sh --list            # versions with a recipe
bash scripts/pnakogenes_install.sh --helixer 0.3.8 --annevo 2.3.3 --tiberius 2.0.9 --gaqet 2.1.0 --ahrd 3.3.3
bash scripts/pnakogenes_install.sh --check           # rerun the smoke tests later
```

```
$PNAKOGENES_HOME/
├── envs/pnakogenes_annevo_v2.3.3/       conda envs, created by path
├── envs/pnakogenes_gaqet_v2.1.0/        (AGAT 1.7.0 is always installed)
├── images/helixer_v0.3.8.sif            Apptainer/Singularity images
├── images/tiberius_v2.0.9.sif
├── sw/ANNEVO_v2.3.3/                    ANNEVO code at its pinned commit
├── models/{helixer,annevo,tiberius}/…   model files and pre-downloaded weights
├── gaqet_databases.yaml                 GAQET database paths — you fill this in
├── install_manifest.json                what was installed, when, checksums
└── logs/install.<date>.log
```

- Every tool ends with its **smoke test** (the registry's `check:`). A failed test
  is a failed install, and PnakoGENES runs the same tests before every run, so a
  broken environment stops a run in seconds, before any GPU work.
- Rerunning skips what is installed and working; `--force` reinstalls. An
  interrupted install is redone. A rerun still fetches any selected Helixer or
  Tiberius model that is missing, so `--helixer_models fungi` on an existing install
  adds that model, and a deleted model is fetched again (the status shows
  `models-added`).
- Helixer and Tiberius images are pulled and tested with **Singularity** when it is
  installed, otherwise Apptainer; `--container_exe apptainer` forces the other. Runs
  use the same default (`--container_exe singularity`).
- The tools folder must not contain spaces (conda envs break there). Container
  caches and temp files go to `$PNAKOGENES_HOME/cache`, which can be deleted.
- `--prefix DIR` installs somewhere else (e.g. a large disk); then run PnakoGENES with
  `PNAKOGENES_HOME=DIR`. Deleting the folder uninstalls everything.
- `--helixer_models land_plant,fungi` and `--tiberius_models angiosperms` limit the
  model downloads (default: all).
- `--register_envs` adds the envs folder to conda's `envs_dirs` (it edits
  `~/.condarc`), so `conda activate pnakogenes_annevo_v2.3.3` works by name.
  Without it: `conda activate $PNAKOGENES_HOME/envs/pnakogenes_annevo_v2.3.3`.

**GAQET databases are not installed.** Fill in `$PNAKOGENES_HOME/gaqet_databases.yaml`
(written once, never overwritten). It takes only paths:

- `OMARK_db`: OMArk's `LUCA.h5`. It must be the **Jul2024** release
  (https://omabrowser.org/All.Jul2024/LUCA.h5): the GAQET README warns that the bundled
  OMArk fails with later releases.
- `PROTHOMOLOGY_tags`: DIAMOND protein databases, e.g. `- SWISSPROT: /path/uniprot_sprot.dmnd`.
- `INTERPROSCAN`: `interproscan.sh` of InterProScan 5.72 installed from GitHub with its
  data (DeTEnGA needs it). Its folder is put first on GAQET's `PATH`.

BUSCO downloads its lineage during the GAQET run, so that step needs internet.

**Shared Salvia install.** To use the images and envs already on Salvia
(`/data/shared_dbs/genemodels`, set up by `sysadmin/annotation_beglab`), run with
`--registry registry/salvia.yaml` or `export PNAKOGENES_REGISTRY=…/registry/salvia.yaml`.

## Usage

```bash
python3 scripts/PnakoGENES.py --list                 # tools, steps, GAQET, profiles
python3 scripts/PnakoGENES.py --check_registry       # do all registry paths exist and work?
python3 scripts/PnakoGENES.py --check_tools annevo:2.3.3,gaqet:2.1.0   # smoke tests

python3 scripts/PnakoGENES.py \
    --genome genome.fasta \
    --run helixer:0.3.8:land_plant \
    --run tiberius:2.0.9:angiosperms \
    --run annevo:2.3.3:Magnoliopsida \
    --reference_gff v1=current_annotation.gff3 \
    --gaqet_profile embryophyta --taxid <species taxid> \
    --gpu 0 --output genome_abinitio/
```

A single prediction still works with the v0.1.0 flags
(`--tool tiberius --tool_version 2.0.9 --model angiosperms`). `--tool_version`
is used instead of `--version`, which prints PnakoGENES's own version.

**GAQET settings** come from, in increasing precedence: a registry profile
(`--gaqet_profile`), `$PNAKOGENES_HOME/gaqet_databases.yaml` (database paths only),
a GAQET-style YAML (`--gaqet_config`; per-annotation keys
such as `Assembly` or `Annotation` in it are ignored), and the flags `--taxid`,
`--busco_lineages`, `--detenga_db`, `--skip_gaqet`. All annotations of a run are
assessed with the same settings.

## Options

| Option | Default | Description |
|---|---|---|
| `--genome` | — | Genome FASTA (plain text) |
| `--run` | — | `TOOL:VERSION:MODEL`; repeat for several predictions |
| `--reference_gff` | — | `LABEL=FILE`, an existing (uncompressed) annotation to assess alongside; repeatable |
| `--tool` / `--tool_version` / `--model` | — | One prediction (v0.1.0 form); not with `--run` |
| `--gpu` | — | GPU index, or `none` |
| `--output` | — | Output directory |
| `--species` | genome stem | Species name (Helixer writes it into the GFF3) |
| `--threads` | 8 | CPU threads for predictors and post-processing |
| `--registry` | `$PNAKOGENES_REGISTRY` or `registry/default.yaml` | Registry YAML (`registry/salvia.yaml` for the shared Salvia install) |
| `--container_exe` | `singularity` | Container executable |
| `--no_postprocess` | | Keep the raw output as the final GFF3 (no AGAT) |
| `--microexon_max` | 6 | Internal exons of this length or shorter count as micro-exons |
| `--min_seqid_overlap` | 0.01 | Minimum fraction of a reference's seqIDs found in the genome (0.0 disables) |
| `--skip_disk_check` | | Run even if the free space looks too small |
| `--gaqet_profile` | — | Registry profile: `embryophyta` (plants) or `aves` (birds); turns GAQET on |
| `--gaqet_config` | — | GAQET-style YAML (turns GAQET on; overrides the profile) |
| `--taxid` | — | NCBI taxonomy ID for OMArk |
| `--busco_lineages` | — | Comma-separated BUSCO lineages |
| `--detenga_db` | — | DeTEnGA database, e.g. `rexdb-plant` |
| `--skip_gaqet` | — | Analyses to leave out, e.g. `OMARK,PROTHOMOLOGY` |
| `--no_gaqet` | | Predictions only |
| `--gaqet_threads` | 24 | GAQET threads (Salvia: above 24, post on Discord first) |
| `--gaqet_version` | highest in registry | GAQET version |
| `--plot_format` | `pdf` | GAQET_PLOT format(s), comma-separated. GAQET 2.x draws png/jpeg/svg only: pdf becomes png. An analysis that FAILED for any annotation is left out of the plot for all of them (kept as FAILED in the comparison table) |
| `--ahrd` | | Descriptions + GO terms with AHRD for every assessed annotation. Needs GAQET with PROTHOMOLOGY against `SWISSPROT` and `TREMBL`, each database's `.fasta` next to its `.dmnd`, and `goa_uniprot_all.gaf` next to the SwissProt `.dmnd` (or `GOA_GAF` in `gaqet_databases.yaml`) |
| `--ahrd_version` | highest in registry | AHRD version |
| `--ahrd_xmx` | `16g` | Java heap for AHRD |
| `--list` | | List tools, versions, models, steps, GAQET, profiles and exit |
| `--check_registry` | | Report missing registry paths, run every smoke test, and exit |
| `--check_tools` | | `TOOL:VERSION[,…]`: run these tools' smoke tests; exit 0 or 2 |
| `--allow_busy_gpu` | | Run even if the GPU already has load |
| `--skip_softmask_check` | | Allow a soft-masking model on an unmasked genome |
| `--force` | | Rerun every step even if its output exists |
| `--dry_run` | | Validate everything, print the plan, exit |
| `--disable_co2_tracking` | | Turn off codecarbon |
| `--version` | | PnakoGENES version |

Exit codes: `0` everything succeeded · `1` at least one prediction,
post-processing, assessment, plot or AHRD run failed (the others are kept) · `2` a
problem found before anything ran.

## Output

```
{output}/
├── results/
│   ├── <label>.gff3                         final (post-processed) annotation
│   ├── <label>.run_summary.json             per-annotation provenance
│   ├── <label>.GAQET.stats.tsv              GAQET row of each annotation
│   ├── <genome>.GAQET.comparison.tsv        one row per annotation + micro-exon columns
│   ├── <label>.AHRD.tsv (+ .summary.txt)    descriptions + GO terms (--ahrd)
│   ├── <genome>.GAQET_plot.<fmt>            GAQET_PLOT figure (GAQET 2.x adds
│   │                                         _longest_isoform_plot and _CAP*.tsv scores)
│   └── <genome>.pnakogenes.run_summary.json the whole run
├── workdir/
│   ├── predictions/<label>.raw.gff3         predictor output before post-processing
│   ├── postprocess/<label>/                 intermediate step files
│   ├── gaqet/<label>/                       GAQET Basedir: gaqet.yaml, gaqet.done, *_run/
│   └── ahrd/<label>/                        AHRD config, output, ahrd.done
└── logs/
    ├── Run_PnakoGENES.<genome>.<date-time>.log   one per invocation
    ├── <label>.tool.log                     predictor console
    ├── <label>.<step>.log (+ the step's own logs)
    ├── <label>.GAQET.log, <genome>.GAQET_PLOT.<fmt>.log, <label>.AHRD.log
    └── <genome>.emissions.csv               codecarbon
```

## Run log, run summary and carbon footprint

- **Run log** — one per invocation, with date and time in its name, so a
  resumed run never overwrites the log of the run that failed: header with
  date, user, server, command; the plan; each step; a final status table.
- **Per-annotation summary** (`<label>.run_summary.json`) — tool, version,
  runtime, image + sha256, conda env, model + parameters + file md5, genome +
  sha256 + soft-masked fraction, GPU, threads, the exact command, exit code,
  post-processing steps with versions and commands, feature counts before and
  after post-processing, micro-exon counts, seqIDs not in the genome, statuses,
  citation. For `--reference_gff`: the input path and sha256.
- **Combined summary** (`<genome>.pnakogenes.run_summary.json`) — every
  annotation's statuses, the GAQET version, the merged settings and their
  fingerprint, database md5s, table and plot paths, disk estimate, wall clock,
  peak memory and CO₂.
- **Carbon footprint** — codecarbon, on by default when installed; only the
  run's GPU is measured.

## Resume after failure

Run the same command again: only what failed or never finished is redone.

- A predictor writes to `<label>.raw.partial.gff3`, renamed only when it exits
  cleanly; a leftover `.partial` file is deleted and that prediction redone.
- If only post-processing failed, the raw file is kept and only AGAT reruns.
  Changing the post-processing (e.g. adding `--no_postprocess`) redoes it.
- GAQET writes `gaqet.done` with a fingerprint of its settings when it finishes.
  An assessment is skipped only if that marker matches the current settings and
  the annotation did not change in this run.
- The log, the status table and the summaries say what happened to each step:
  `ran`, `skipped`, `redone` (with the reason), `failed` or `not_run`.
- `--force` redoes everything.

## Recommended workflow

1. `--list` to pick tools, versions and models for your clade, and the GAQET profile.
2. On a new machine: `scripts/pnakogenes_install.sh` for the tools you need, then fill in
   `gaqet_databases.yaml`. `--check_registry` after editing a registry.
3. `--dry_run` with the full command: checks every input, GAQET setting and the
   disk space, and prints what would run.
4. Run inside `screen` on one free GPU (Salvia: 3 × T4, check `nvidia-smi`).
5. If something fails, fix it and rerun the same command; finished steps are kept.
6. Compare the annotations with `results/<genome>.GAQET.comparison.tsv` and the
   GAQET_PLOT figure; use the run summaries for the Methods.

Adding a tool, version, model, step or profile: edit the registry — see
[registry/README.md](registry/README.md).

### Quick test (no GPU needed)

```bash
conda activate pnakogenes
python3 test/make_test_data.py
python3 -m unittest discover -s test -v
PNAKOGENES_TEST=$PWD/test python3 scripts/PnakoGENES.py \
    --registry test/registry_test.yaml --genome test/test_pnakogenes.fasta \
    --run fakepred:1.0:demo --run fakepred_raw:1.0:demo \
    --gaqet_profile testprofile --taxid 1 --gpu none --output test_run/
```

## Third-party tools and citations

Citations checked on Crossref / DataCite (2026-12-11).

| Tool | Citation |
|---|---|
| Helixer | Holst, F., Bolger, A., Kindel, F. et al., 2025. Helixer: ab initio prediction of primary eukaryotic gene models combining deep learning and a hidden Markov model. *Nature Methods*, 23(4), 732–739. [doi:10.1038/s41592-025-02939-1](https://doi.org/10.1038/s41592-025-02939-1) |
| Tiberius | Gabriel, L., Becker, F., Hoff, K.J. and Stanke, M., 2024. Tiberius: end-to-end deep learning with an HMM for gene prediction. *Bioinformatics*, 40(12), btae685. [doi:10.1093/bioinformatics/btae685](https://doi.org/10.1093/bioinformatics/btae685) |
| ANNEVO | Zhang, P., Xu, T., Wang, S., Yang, X. et al., 2026. Highly accurate ab initio gene annotation with ANNEVO. *Nature Methods*, 23(4), 740–748. [doi:10.1038/s41592-026-03036-7](https://doi.org/10.1038/s41592-026-03036-7) |
| AGAT | Dainat, J., Cannoodt, R., Soares, A., García Ruano, D., Hereñú, D. et al. NBISweden/AGAT. *Zenodo*. [doi:10.5281/zenodo.3552717](https://doi.org/10.5281/zenodo.3552717) (concept DOI for all versions; cite the version used) |
| GAQET | Genome Annotation Quality Evaluation Tool, https://github.com/victorgcb1987/GAQET2 (no published article found on Crossref, 2026-12-11) |
| AHRD | Automated assignment of Human Readable Descriptions, https://github.com/groupschoof/AHRD, commit 858bcf7 (no published article found on Crossref or OpenAlex, 2026-12-16) |
| GAQET2AHRD.py | GenoToolBoxPlus, https://github.com/aubombarely/GenoToolBoxPlus, commit c87a621 (v0.3.1 of the script) |
| codecarbon | https://github.com/mlco2/codecarbon |
