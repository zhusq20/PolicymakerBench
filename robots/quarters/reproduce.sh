#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 JULIA_NUM_PRECOMPILE_TASKS=4
export JULIA="${JULIA:-julia}"
work="$(mktemp -d "${TMPDIR:-/tmp}/robot-quarters.XXXXXXXX")"
echo "Output directory $work"
sha256sum -c PLAN_SHA256SUMS
sha256sum -c DIRECTION_SHA256SUMS
mkdir "$work/results"
case "${1:-scores}" in
scores) ;;
model)
    "$JULIA" --startup-file=no -e 'VERSION==v"1.10.14" || error("Use Julia 1.10.14")'
    if [[ -z "${ROBOT_JULIA_PROJECT:-}" ]]; then
        git init -q "$work/Latest"
        git -C "$work/Latest" fetch -q --depth=1 https://github.com/bancaditalia/BeforeIT.jl.git a03160252203488d70661284b9a50403454c92dd
        git -C "$work/Latest" checkout -q --detach FETCH_HEAD
        cp -R ../../macro_review/env/latestenv "$work/latestenv"
        export JULIA_PROJECT="$work/latestenv"
        "$JULIA" --startup-file=no -t1 -e 'import Pkg; Pkg.instantiate()'
    else
        export JULIA_PROJECT="$ROBOT_JULIA_PROJECT"
        diff -qr ../../macro_review/env/latestenv "$JULIA_PROJECT"
    fi
    python3 model.py "$work"
    cmp data/all_forecasts.csv "$work/all_forecasts.csv"
    ;;
*) echo 'Usage: bash reproduce.sh [scores|model]' >&2; exit 2;;
esac
python3 score.py "$work/results" data/all_forecasts.csv
python3 direction.py "$work/results"
if [[ "${1:-scores}" == scores ]]; then
    cp results/carry_paths.csv "$work/results"
fi
python3 persistence.py "$work/results" "${1:-scores}"
python3 align.py "$work/results"
diff -qr results "$work/results"
python3 -m unittest -q test_quarters
sha256sum -c SHA256SUMS
