# PnakoGENES v0.2.0 — several predictors per run + GAQET quality assessment

Date: 2026-12-11 · Status: draft for approval · Builds on v0.1.0 (commit c45647a)

## Intent

Today PnakoGENES runs one predictor (tool × version × model) on one genome and
writes a GFF3 plus a provenance record. For a new genome the real question is
*which predictor gives the best annotation*, and that needs (1) several
predictors run on the same genome and (2) a quality assessment of each result
with **GAQET** (the lab's Genome Annotation Quality Evaluation Tool,
https://github.com/victorgcb1987/GAQET2). The user wants one command that
returns the annotations **and** the evidence to choose between them: one
comparison table and the GAQET_PLOT radar figure.

## Goals

- `--run tool:version:model` (repeatable) runs several predictions on the **one**
  `--genome` given. The v0.1.0 flags `--tool/--tool_version/--model` stay valid
  and mean one `--run`.
- Optionally run GAQET on every successful prediction, with the same clade
  settings (BUSCO lineages, OMArk db + taxid, DeTEnGA db, DIAMOND dbs) for all.
- Clade settings come from, in increasing precedence:
  1. a **GAQET profile** in the registry (`--gaqet_profile embryophyta`),
  2. a **user config file** in GAQET's own YAML keys (`--gaqet_config my.yaml`),
  3. **flags**: `--taxid`, `--busco_lineages`, `--detenga_db`, `--skip_gaqet`.
  Profile and config file use the same keys as GAQET's YAML, so a GAQET YAML
  the user already has can be passed as `--gaqet_config`.
- The user can switch off slow GAQET analyses (`--skip_gaqet OMARK,PROTHOMOLOGY`)
  or GAQET entirely (`--no_gaqet`).
- Final outputs: `results/<genome>.GAQET.comparison.tsv` (one row per prediction)
  and the GAQET_PLOT figure from it, plus a combined run summary.

## Non-goals

- Several genomes per command (one `--genome` only; loop in the shell).
- Running predictions in parallel or across GPUs.
- Scheduling GAQET on another server (e.g. Ephedra).
- Re-implementing any GAQET metric, or importing GAQET as a library.
- Choosing the "best" annotation automatically: the table and figure inform the
  user; the choice stays human.

## Anti-goals (failure even if it works)

- One failed predictor or GAQET run losing the others' results.
- GPU contention: two GPU jobs (predictor, or PSAURON inside GAQET) at the same time.
- A comparison where predictions were assessed with **different** GAQET settings.
- Silent use of a broken database (e.g. the LUCA.h5 incompatibility below).

## Constraints

- **Queued, strictly sequential.** All predictions run first, one after another,
  on the one `--gpu`; then GAQET runs one after another. Nothing overlaps
  (PSAURON inside GAQET also uses the GPU). [user decision]
- **GAQET is CPU-heavy** (BUSCO, InterProScan via DeTEnGA, DIAMOND vs TrEMBL);
  `--gaqet_threads` default 24, the Salvia per-user limit without Discord notice.
- **GAQET 1.17.6** is installed per user as conda env `GAQET` (channel victorgcb)
  by `sysadmin/annotation_beglab`; shared databases in `/data/shared_dbs`
  (BUSCO `busco_v6.1/busco_downloads`, `omark/LUCA.h5`, SwissProt/TrEMBL `.dmnd`).
- **OMArk/LUCA:** GAQET's README warns its bundled OMArk fails with the latest
  LUCA (May 2026) and needs the Jul2024 `LUCA.h5`. Which version is in
  `/data/shared_dbs/omark/` is unknown — must be verified on Salvia; the profile
  must point at a Jul2024 file.
- **BUSCO lineage dataset version:** GAQET's README lists BUSCO 5.8.3 and odb10
  names; the shared download dir is from BUSCO v6.1 (odb12). Which lineage names
  the GAQET 1.17.6 env accepts must be verified on Salvia before profiles are final.
- GAQET input YAML keys (from its README): `ID, Assembly, Annotation, Basedir,
  Threads, Analysis[AGAT,BUSCO,PSAURON,DETENGA,OMARK,PROTHOMOLOGY], OMARK_db,
  OMARK_taxid, BUSCO_lineages[], PROTHOMOLOGY_tags[{NAME: path}], DETENGA_db,
  Intron_Threshold`. Output: `Basedir/{ID}_GAQET.stats.tsv` + `*_run/` dirs +
  `GAQET.log.txt`.
- GAQET_PLOT input: a TSV with GAQET's stats header and **one row per
  annotation**; the `Species` column is the label in the figure
  (`GAQET_PLOT -i in.tsv -o fig.<ext>`, format from the extension).

## Approaches considered

1. **Call GAQET's CLI from its conda env, with a YAML PnakoGENES writes** —
   chosen. GAQET and GAQET_PLOT are registered like predictors (version, env,
   command template) so they get the same provenance.
2. Import GAQET as a Python library — rejected: ties PnakoGENES to GAQET's
   internals and Python version; the env pins are incompatible.
3. Interface options (user picked **B**): (A) all GAQET settings as flags only;
   **(B) registry profiles + `--run` flags, with config file and flag overrides**;
   (C) a per-genome plan YAML. B reuses the registry idea; the config-file
   override gives C's reusability without making it mandatory.

## Design (decided)

### CLI additions

| Flag | Meaning |
|---|---|
| `--run TOOL:VERSION:MODEL` | repeatable; one prediction each. Mutually exclusive with `--tool/--tool_version/--model` |
| `--no_gaqet` | predictions only |
| `--gaqet_profile NAME` | clade profile from the registry |
| `--gaqet_config FILE` | GAQET-style YAML; overrides the profile |
| `--taxid N` | OMArk taxid (overrides) |
| `--busco_lineages a,b` | overrides |
| `--detenga_db NAME` | overrides |
| `--skip_gaqet A,B` | remove analyses from the list |
| `--gaqet_threads N` | default 24 |
| `--gaqet_version V` | GAQET entry in the registry (default: the only/highest one) |
| `--plot_format` | GAQET_PLOT extension(s), comma-separated (default `pdf`, blueprint) |

GAQET runs when at least a profile or config is given and `--no_gaqet` is not
set; if GAQET is requested but a required key for a selected analysis is
missing after merging (e.g. OMARK without taxid), stop **before** any
prediction runs, naming the missing key and the flag that supplies it.

### Registry additions (`registry/salvia.yaml`)

```yaml
qc:
  gaqet:
    "1.17.6":
      runtime: conda
      conda_env: GAQET
      command: [GAQET, --YAML, "{config}"]
      plot_command: [GAQET_PLOT, -i, "{table}", -o, "{figure}"]
      citation: "<verified on Crossref before release>"
gaqet_profiles:
  embryophyta:                            # the only profile shipped in v0.2.0 [user]
    Analysis: [AGAT, BUSCO, PSAURON, DETENGA, OMARK, PROTHOMOLOGY]
    BUSCO_lineages: [embryophyta_odb12]   # VERIFY name accepted by GAQET 1.17.6 (odb10?)
    DETENGA_db: rexdb-plant
    OMARK_db: /data/shared_dbs/omark/LUCA.h5   # VERIFY Jul2024
    PROTHOMOLOGY_tags: [{SWISSPROT: /data/shared_dbs/swissprot/uniprot_sprot_r2026_12.dmnd}]
    Intron_Threshold: 100
```
Only **embryophyta** ships [user]; other clades (e.g. birds for P52) use
`--gaqet_config` or a profile added to the YAML later. Profiles use **SwissProt
only** for PROTHOMOLOGY [user]; TrEMBL can be added per run via `--gaqet_config`.
Profiles ship marked VERIFY (like v0.1.0) until checked on Salvia; release is not
blocked on it. Profiles hold clade settings only; `ID, Assembly, Annotation, Basedir, Threads`
are always set by PnakoGENES per prediction. `OMARK_taxid` normally comes
from `--taxid` (species-level) but a profile may hold a clade default.

### Post-processing of raw output (asked by the user)

ANNEVO's native GFF3 uses Sequence Ontology terms that some downstream tools
don't recognise; the user normally fixes it with
`agat_convert_sp_gxf2gxf.pl -g <raw> -o <checked>`. This becomes a per-tool
registry key, so it can be switched on for any tool, not hard-coded for ANNEVO:

```yaml
postprocess:                     # top level: named steps, defined once
  agat_gxf2gxf:
    runtime: conda
    conda_env: GAQET             # VERIFY: AGAT ships in the GAQET env on Salvia
    command: [agat_convert_sp_gxf2gxf.pl, -g, "{raw}", -o, "{output}"]
    citation: "<AGAT, verified on Crossref/Zenodo before release>"
postprocess_default: [agat_gxf2gxf]   # applied to every tool [user agreed]
tools:
  sometool:
    "1.0":
      postprocess: []                  # per-tool override (e.g. switch off)
```

Applied to **all** tools in v0.2.0 (user's suggestion, Claude's call): every
final GFF3 then comes out of the same converter, so the GAQET comparison and
any downstream tool see one consistent format whatever the predictor wrote.
A tool can override the default in its registry entry.

- The predictor writes to `workdir/predictions/<label>.raw.gff3`; the steps
  run in order and the last one writes the final
  `<genome>.<tool>.<version>.<model>.gff3` (through `.partial`, as below).
  A tool with no `postprocess` writes the final name directly, as in v0.1.0.
- The raw file is kept in `workdir/` and has its own checkpoint, so if AGAT
  fails, the rerun repeats only AGAT, not the GPU prediction.
- AGAT runs with `cwd` in the run's workdir (it writes its own log file
  there); its log is copied to `logs/`.
- Provenance records each step's command, the AGAT version and the raw
  file's sha256; feature counts are reported for both raw and final, so a
  conversion that drops genes shows up.
- `--no_postprocess` writes the raw output as the final file (for debugging).

### Flow

1. Parse `--run`s → resolve all against the registry; resolve GAQET settings
   (profile → config → flags); validate everything (paths, keys, GPU, soft-masking
   per model) **before** running anything.
2. Genome scan once (seqIDs, soft-masking) shared by all runs.
3. **Prediction queue:** for each run in the order given, the v0.1.0 single-run
   path unchanged (checkpoint, tool log, provenance). Failures recorded; queue
   continues.
4. **GAQET queue:** for each successful prediction, write
   `workdir/gaqet/<label>/gaqet.yaml` (ID = `<tool>.<version>.<model>`), run GAQET
   with `CUDA_VISIBLE_DEVICES=<gpu>`, Basedir `workdir/gaqet/<label>/`.
   Checkpoint: skip if `{ID}_GAQET.stats.tsv` exists and is non-empty (unless
   `--force`). Failures recorded; queue continues.
5. **Merge:** stack the stats rows (one header) into
   `results/<genome>.GAQET.comparison.tsv`, rows ordered as the `--run`s. Copy
   each per-prediction stats file to `results/<label>.GAQET.stats.tsv`.
6. **Plot:** `GAQET_PLOT` on the comparison table →
   `results/<genome>.GAQET_plot.<fmt>` for each `--plot_format`.
7. **Summary:** `results/<genome>.pnakogenes.run_summary.json` — every
   prediction's v0.1.0 record + its GAQET status/stats path/runtime + the
   merged GAQET settings actually used (single source, so the comparison is
   provably like-for-like) + GAQET image/env version + plot paths + resources
   + codecarbon for the whole run.

### Code layout (new modules, per the Python quality rules)

- `plan.py` — parse `--run`/legacy flags into a list of `Run`s.
- `gaqet.py` — settings merge (profile/config/flags), validation, YAML writing,
  GAQET + GAQET_PLOT invocation, stats merge.
- `cli.py` — orchestration only: build plan → validate → prediction queue →
  GAQET queue → merge/plot → summary. Existing single-run functions are reused.

### Exit codes

0 all predictions and all GAQET runs OK · 1 at least one failed (outputs for
the rest are kept and listed) · 2 validation error before anything ran.

### Calls settled after the builder check (Claude's calls, user to confirm)

- **Labels:** GAQET is called with `-s <label>`, and the merge step also writes
  `<label>` into the `Species` column, so every row in the table and the figure
  is distinct whatever GAQET copies there.
- **Settings fingerprint:** each GAQET run stores a sha256 of its merged
  settings (`gaqet.yaml` minus per-run keys). On resume, a stats file whose
  fingerprint differs from the current settings is **rerun automatically**
  (logged), so the comparison is always like-for-like.
- **Databases:** validation checks every database path exists; the summary
  records checksums (md5) of the OMArk db and DIAMOND dbs and the BUSCO lineage
  names. No version detection of LUCA beyond that; its version is checked once
  on Salvia and noted in the registry comment.
- **GPU for GAQET:** the queue runs GAQET with `CUDA_VISIBLE_DEVICES=<gpu>`; with
  `--gpu none` it is set to empty (PSAURON then uses CPU, or GAQET's own
  behaviour). The GPU-busy check runs again before the GAQET queue; busy →
  warning, continue (predictions may have taken hours; failing would waste them).
- **Per-prediction summaries:** `results/<label>.run_summary.json` is still
  written for each prediction. A prediction skipped by checkpoint gets its
  provenance recomputed from the existing output (checksums, counts), so the
  combined summary is complete.

### Resume after failure (asked by the user; closes a v0.1.0 gap)

Rerunning the same command redoes only what failed or never finished;
`--force` redoes everything. The rules:

- **Predictions are atomic.** Each tool writes to `<final name>.partial` (the
  `{output}` placeholder points there). Only when the tool exits 0 and the
  output passes the existing checks (non-empty, seqIDs in the genome) is it
  renamed to the final name. On a rerun, a final GFF3 means done (skipped);
  a leftover `.partial` is deleted, logged, and the prediction is redone.
  This fixes v0.1.0, where a crash that left a half-written GFF3 counted as
  done.
- **GAQET has a completion marker.** `workdir/gaqet/<label>/gaqet.done` is
  written only after GAQET exits 0 and the stats file exists. It holds the
  settings fingerprint. On a rerun the assessment is skipped only if the
  marker exists **and** its fingerprint matches the current settings;
  otherwise its GAQET workdir is cleared and it is redone. An assessment of a
  prediction that was redone in this run is always redone.
- **The merge, plot and combined summary are always rebuilt.** They are
  cheap and must reflect every row currently on disk.
- **Status per item:** each prediction and assessment gets one of `ran`,
  `skipped` (done before), `redone` (incomplete, or settings changed; the
  reason is logged) or `failed`. The statuses are logged as they happen,
  listed in a final table in the log, and recorded in the combined summary.
- **Test:** the fake predictor gets a `--crash` mode that writes part of the
  output and exits non-zero. The test runs it, checks only `.partial` is
  left and the status is `failed`, then reruns without `--crash` and checks
  the prediction is redone while a previously finished one is `skipped`.
  A matching test covers the GAQET marker with a fake GAQET command
  (including a fingerprint change → `redone`).

### Additions agreed after the design review (user approved 1–3)

**1. Existing annotations in the comparison — `--reference_gff LABEL=FILE`**
(repeatable). Each reference skips prediction and enters the queue as if it
had been predicted: it goes through the default post-processing (AGAT) into
`results/<genome>.reference.<LABEL>.gff3`, gets the same seqID check against
the genome (abort before anything runs if the overlap is below 1 %, with
example IDs from both files, per the blueprint; `--min_seqid_overlap 0.0` to
bypass), then GAQET with the same settings, and appears as one more row
(`reference.<LABEL>`) in the comparison table and plot. Its provenance holds
the input path and sha256 instead of a tool command. It counts towards exit
code 1 like any other item, and resumes in the same way. A run with only
`--reference_gff` and no `--run` is allowed (assess existing annotations
only).

**2. Micro-exon count per annotation.** After post-processing, count
transcripts that have at least one *internal* exon of ≤ 6 nt (threshold
`--microexon_max 6`), from the final GFF3 (exons grouped by parent
transcript, ordered by coordinate; first and last exons excluded). Reported
per item as `n_transcripts`, `n_microexon_transcripts` and the percentage in
the per-item summary, the combined summary and as extra columns appended to
the comparison table (after GAQET's columns). Report only, never filters.
Motivation: ANNEVO produces spurious ≤ 6-nt internal exons in ~20 % of its
models, which GAQET does not flag.

**3. Disk-space preflight.** Before anything runs, estimate the space needed
as `genome size × (number of predictions + references) × factor` and compare
with free space on the filesystem holding `--output` (`shutil.disk_usage`).
Factors live in the registry per tool (and one for GAQET), so they can be
tuned after real runs on Salvia; initial values are Claude's guesses, marked
VERIFY. Below the estimate → stop with the numbers and the flag
`--skip_disk_check`; within 20 % of it → warning and continue. The estimate
and the free space are recorded in the summary.

## Left to the builder

- Exact dataclass shapes, function split, test structure (extend the fake
  predictor; add a fake `GAQET`/`GAQET_PLOT` local entry in `registry_test.yaml`).
- Whether `--run` uses `:` or another separator if a model name contains `:`
  (none do today).
- Wording of log lines and error messages.
- README/CHANGELOG/CITATION updates for v0.2.0; GAQET citation must be checked
  on Crossref (or the repo URL used if no paper is published yet).
