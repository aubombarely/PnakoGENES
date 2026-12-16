# Registry format

A registry is a YAML file listing the installed predictors. PnakoGENES reads
`registry/default.yaml` by default: it describes the per-user install made by
`scripts/pnakogenes_install.sh`, with every path under `$PNAKOGENES_HOME`
(default `~/pnakogenes_tools` when the variable is unset). `registry/salvia.yaml`
describes the shared Salvia install. Point `--registry` or `$PNAKOGENES_REGISTRY`
at another file for another machine.

When you add a version to `default.yaml`, add its recipe to `install/recipes.sh`
too; a test checks that both list the same versions.

```yaml
registry_version: 1
tools:
  <tool>:                      # lower-case name used with --tool
    "<version>":               # quoted, used with --tool_version
      runtime: container       # container | conda | local
      image: /path/tool.sif    # container only
      container_args: [exec, --nv]   # PnakoGENES adds --bind for the genome, output,
                               # references, databases and $PNAKOGENES_HOME
      conda_env: ENVNAME       # conda only: a name (conda run -n) or a path with
                               # a '/' (conda run -p), e.g. $PNAKOGENES_HOME/envs/x
      check: [prog, --help]    # smoke test (optional); {tool_dir} is filled in. Run by
                               # the installer, --check_tools, --check_registry and
                               # before every run (exit 2 if it fails)
      tool_dir: ~/00_software/TOOL   # optional, available as {tool_dir}
      command: [prog, --in, "{genome}", --out, "{output}", --model, "{model_path}"]
      output_format: gff3      # extension of the output file
      defaults: {batch_size: 32}     # placeholder values for every model
      citation: "Harvard citation + DOI (checked on Crossref)"
      models:
        <model>:               # used with --model
          description: "shown by --list"
          files:  {model_path: /path/model.h5}   # files: checked to exist, md5 recorded
          params: {lineage: Aves}                # other placeholder values
          softmasking: false   # true → refuse genomes that are not soft-masked
          extra_args: [--flag] # appended to the command for this model only
```

**Placeholders** in `command`: `{genome}`, `{output}`, `{species}`, `{threads}`,
`{tool_dir}`, `{tmpdir}` (a scratch folder `workdir/tmp/<label>`, created before the
tool starts and deleted when it ends — use it for tools that would fill `/tmp`), plus every key in `defaults`, `params` and `files`. An undefined
placeholder stops the run with an error naming it. `~` and `$VARS` are expanded
in paths and in the command.

**YAML anchors** let a new version reuse an older entry and change only what
differs (see Helixer 0.3.4 in `salvia.yaml`).

After editing, run `python3 scripts/PnakoGENES.py --check_registry` on the
target machine to confirm every image, directory and model file exists.

## Post-processing, GAQET and profiles (v0.2.0)

Four more top-level keys sit beside `tools:`:

```yaml
postprocess:                   # named steps, defined once
  agat_gxf2gxf:
    version: "1.4.1"           # recorded in the provenance
    runtime: conda             # container | conda | local, as for tools
    conda_env: GAQET
    command: [agat_convert_sp_gxf2gxf.pl, -g, "{raw}", -o, "{output}"]
    citation: "..."
postprocess_default: [agat_gxf2gxf]   # applied to every tool and --reference_gff
qc:
  gaqet:
    "<version>":               # chosen with --gaqet_version (default: highest)
      runtime: conda
      conda_env: GAQET
      command: [GAQET, --YAML, "{config}", -s, "{label}"]
      plot_command: [GAQET_PLOT, -i, "{table}", -o, "{figure}"]
      # GAQET 2.x: plot_command: [GAQET_PLOT, -i, "{table}", -p, "{prefix}", -f, "{format}"]
      #            plot_formats: [png, jpeg, svg]   # formats it can draw; others are drawn as png
      disk_factor: 2.0         # workdir space per assessment, × genome size
gaqet_profiles:
  <name>:                      # chosen with --gaqet_profile; GAQET's own YAML keys
    Analysis: [AGAT, BUSCO, PSAURON, DETENGA, OMARK, PROTHOMOLOGY]
    BUSCO_lineages: [embryophyta_odb12]
    ...
```

Per tool version, two optional keys:

- `postprocess: [step, ...]` overrides the default (`[]` switches it off).
- `disk_factor: 3.0` — space the tool needs in `workdir/`, as a multiple of the
  genome size; used by the disk-space check before a run (default 1.0).

**Placeholders:** steps use `{raw}` (input), `{output}`, `{threads}`; GAQET uses
`{config}` (the per-annotation YAML) and `{label}`; the plot uses `{table}` and
`{figure}` (`<prefix>_plot.<format>`), or `{prefix}` and `{format}` for GAQET 2.x. `--check_registry` also checks step/GAQET images and the database
paths in the profiles (`OMARK_db`, `PROTHOMOLOGY_tags`).

**Functional annotation (`functional: ahrd:`):** one entry per AHRD version, like a GAQET
version: `runtime`, `conda_env`, `check` and a `command` with the placeholders
`{gaqet_log}` (GAQET.log.txt of the assessed annotation), `{outdir}`, `{java_xmx}`
(`--ahrd_xmx`) and `{goa_gaf}` (the GO annotation file). Used with `--ahrd`.
