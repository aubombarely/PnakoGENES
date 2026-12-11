# Registry format

A registry is a YAML file listing the installed predictors. PnakoGENES reads
`registry/salvia.yaml` by default; point `--registry` or `$PNAKOGENES_REGISTRY`
at another file for another machine.

```yaml
registry_version: 1
tools:
  <tool>:                      # lower-case name used with --tool
    "<version>":               # quoted, used with --tool_version
      runtime: container       # container | conda | local
      image: /path/tool.sif    # container only
      container_args: [exec, --nv, --bind, /data]
      conda_env: ENVNAME       # conda only (run with `conda run -n`)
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
`{tool_dir}`, plus every key in `defaults`, `params` and `files`. An undefined
placeholder stops the run with an error naming it. `~` and `$VARS` are expanded
in paths and in the command.

**YAML anchors** let a new version reuse an older entry and change only what
differs (see Helixer 0.3.4 in `salvia.yaml`).

After editing, run `python3 scripts/PnakoGENES.py --check_registry` on the
target machine to confirm every image, directory and model file exists.
