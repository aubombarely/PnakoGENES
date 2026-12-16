# PnakoGENES install recipes — sourced by scripts/pnakogenes_install.sh.
#
# The ONLY place a tool version is defined for the installer. Every entry here must
# have a matching entry in registry/default.yaml (test_installer checks both ways).
# Each recipe installs into the layout described in registry/default.yaml:
#   $PNAKOGENES_HOME/{envs,images,sw,models}/...
# Helpers used below (make_env, pull_image, clone_at, fetch_weights, link_models,
# models_added)
# are defined in the installer. A models_<tool>_<ver> function, when present, fetches
# missing models; the installer also runs it for a tool that is already installed.

RECIPE_VERSIONS=(helixer:0.3.8 tiberius:2.0.9 annevo:2.3.3 gaqet:1.17.6 gaqet:2.1.0 ahrd:3.3.3 agat:1.7.0)

# Disk needed per install, GB (estimates: env/image + models). Checked before installing.
DISK_GB_helixer=6
DISK_GB_tiberius=8
DISK_GB_annevo=12
DISK_GB_gaqet=6
DISK_GB_ahrd=2
DISK_GB_agat=1

# ── AGAT 1.7.0 ── used by the agat_gxf2gxf post-processing step for every annotation.
install_agat_1_7_0() {
    make_env pnakogenes_agat_v1.7.0 -c conda-forge -c bioconda -- agat=1.7.0
}

# ── GAQET 1.17.6 ── channel victorgcb (as in sysadmin/annotation_beglab).
# gaqet 1.17.6 brings psauron 1.1.3 itself (an exact pin); do not add a second psauron pin,
# conda cannot solve it (Salvia, 2026-12-15).
install_gaqet_1_17_6() {
    make_env pnakogenes_gaqet_v1.17.6 -c victorgcb -c conda-forge -c bioconda -- gaqet=1.17.6
}

# ── GAQET 2.1.0 ── channel victorgcb, released 2026-12-14; brings psauron 1.1.0 itself.
install_gaqet_2_1_0() {
    make_env pnakogenes_gaqet_v2.1.0 -c victorgcb -c conda-forge -c bioconda -- gaqet=2.1.0
}

# ── AHRD 3.3.3 ── functional annotation (--ahrd). AHRD has no conda package and its last
# release (v3.3.3, 2017) predates the GAF 2.2 GO regex fix, so it is built with ant at
# commit 858bcf7 (2023-06-16). GAQET2AHRD.py (stdlib only) from GenoToolBoxPlus writes
# the AHRD config from a GAQET run.
AHRD_COMMIT="858bcf74f35ebd23bf940c03da8cf444d390776e"
GTBP_COMMIT="c87a621576c36a994370c3614ab8e176522c12a1"     # GAQET2AHRD.py v0.3.1
install_ahrd_3_3_3() {
    local env="$PNK_HOME/envs/pnakogenes_ahrd_v3.3.3" src="$PNK_HOME/sw/AHRD_v3.3.3"
    make_env pnakogenes_ahrd_v3.3.3 -c conda-forge -- openjdk=17 ant python=3.11
    clone_at https://github.com/groupschoof/AHRD.git "$src" "$AHRD_COMMIT"
    run_logged conda run -p "$env" ant -f "$src/build.xml" dist
    clone_at https://github.com/aubombarely/GenoToolBoxPlus.git \
        "$PNK_HOME/sw/GenoToolBoxPlus_c87a621" "$GTBP_COMMIT"
    record ahrd 3.3.3 commit="$AHRD_COMMIT" gaqet2ahrd_commit="$GTBP_COMMIT" env="$env"
}

# ── ANNEVO 2.3.3 ── untagged; commit 42c920f. Packages from the ANNEVO README's manual
# route, as pinned in sysadmin/annotation_beglab (ANNEVO.yml needs a CUDA 13 driver).
# mkl<2024.1: pytorch-channel 2.1.0 builds break on newer MKL; setuptools<80:
# torchmetrics 0.8.2 imports pkg_resources. Models ship in the repo (saved_model/).
ANNEVO_COMMIT="42c920f70f52f96c7c06c665a639ec47d9304fff"
ANNEVO_PKGS=(python=3.10 pytorch=2.1.0 pytorch-cuda=12.1 "mkl<2024.1" numpy=1.26.4
             bcbio-gff=0.7.1 h5py=3.14 torchmetrics=0.8.2 pandas=2.3.3 tqdm=4.67.1
             numba=0.65.1 "setuptools<80")
install_annevo_2_3_3() {
    clone_at https://github.com/xjtu-omics/ANNEVO.git "$PNK_HOME/sw/ANNEVO_v2.3.3" "$ANNEVO_COMMIT"
    link_models "$PNK_HOME/sw/ANNEVO_v2.3.3/saved_model" "$PNK_HOME/models/annevo/2.3.3"
    make_env pnakogenes_annevo_v2.3.3 -c pytorch -c nvidia -c conda-forge -c bioconda -- \
        "${ANNEVO_PKGS[@]}"
    record annevo 2.3.3 commit="$ANNEVO_COMMIT" env="$PNK_HOME/envs/pnakogenes_annevo_v2.3.3"
}

# ── Helixer 0.3.8 ── helixer-docker image; lineage models fetched with the image's own
# fetch_helixer_models.py (models also on Zenodo record 17850139). Images older than
# v0.3.8 trust a compromised root CA (helixer-docker README), so 0.3.4 is not offered.
HELIXER_LINEAGES=(vertebrate invertebrate land_plant fungi)
helixer_model_file() {        # lineage → the model file registry/default.yaml expects
    case "$1" in
        vertebrate)   echo vertebrate_v0.3_m_0080.h5 ;;
        invertebrate) echo invertebrate_v0.3_m_0100.h5 ;;
        land_plant)   echo land_plant_v0.3_a_0080.h5 ;;
        fungi)        echo fungi_v0.3_a_0100.h5 ;;
        *)            return 1 ;;
    esac
}
install_helixer_0_3_8() {
    local img="$PNK_HOME/images/helixer_v0.3.8.sif"
    pull_image "$img" docker://gglyptodon/helixer-docker:helixer_v0.3.8_cuda_12.2.2-cudnn8
    models_helixer_0_3_8
    record helixer 0.3.8 image="$img" sha256_of="$img"
}
models_helixer_0_3_8() {      # fetch the selected lineage models that are missing
    local img="$PNK_HOME/images/helixer_v0.3.8.sif" lin file
    mkdir -p "$PNK_HOME/models/helixer"     # fetch_helixer_models.py asserts it exists
    for lin in $(models_for helixer "${HELIXER_LINEAGES[*]}"); do
        file="$PNK_HOME/models/helixer/$lin/$(helixer_model_file "$lin")"
        [ -s "$file" ] && continue
        run_logged "$CONTAINER" exec --bind "$PNK_HOME" "$img" fetch_helixer_models.py \
            -l "$lin" --custom-path "$PNK_HOME/models/helixer"
        [ -s "$file" ] || { log "ERROR: Helixer model $file was not downloaded"; return 1; }
        models_added "helixer $lin"
    done
}

# ── Tiberius 2.0.9 ── image from Docker Hub; weights pre-downloaded (weights_url of each
# v2.0.9 model_cfg) and extracted to models/tiberius/2.0.9/<archive stem>, passed with
# --model, so runs need no internet and nothing is downloaded into the working dir.
TIBERIUS_WEIGHTS_URL="https://bioinf.uni-greifswald.de/bioinf/tiberius/models"
TIBERIUS_MODELS=(vertebrates mammalia_nosoftmasking_v2 mammalia_softmasking_v2 angiosperms
                 chlorophyta diatoms fungi insecta)
tiberius_weights() {          # model name → weights archive (bash 3.2: no associative arrays)
    case "$1" in
        vertebrates)               echo vertebrates_weights.tar.gz ;;
        mammalia_nosoftmasking_v2) echo tiberius_nosm_weights_v2.tar.gz ;;
        mammalia_softmasking_v2)   echo tiberius_weights_v2.tar.gz ;;
        angiosperms)               echo angiosperms.tar.gz ;;
        chlorophyta)               echo chlorophyta.tar.gz ;;
        diatoms)                   echo diatoms_unmasked.tar.gz ;;
        fungi)                     echo fungi.tar.gz ;;
        insecta)                   echo insecta_unmasked_v2.tar.gz ;;
        *)                         return 1 ;;
    esac
}
install_tiberius_2_0_9() {
    local img="$PNK_HOME/images/tiberius_v2.0.9.sif"
    pull_image "$img" docker://gaiusaugustus/tiberius:2.0.9
    models_tiberius_2_0_9
    record tiberius 2.0.9 image="$img" sha256_of="$img"
}
models_tiberius_2_0_9() {     # fetch the selected weights that are missing
    local dir="$PNK_HOME/models/tiberius/2.0.9" m archive
    for m in $(models_for tiberius "${TIBERIUS_MODELS[*]}"); do
        archive="$(tiberius_weights "$m")" || { log "ERROR: unknown Tiberius model $m"; return 1; }
        [ -d "$dir/${archive%.tar.gz}" ] && continue
        fetch_weights "$TIBERIUS_WEIGHTS_URL/$archive" "$dir"
        [ -d "$dir/${archive%.tar.gz}" ] \
            || { log "ERROR: $archive did not unpack to ${archive%.tar.gz}/"; return 1; }
        models_added "tiberius $m"
    done
}
