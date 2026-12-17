#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 JULIA_NUM_PRECOMPILE_TASKS=4
export JULIA="${JULIA:-julia}"
work="$(mktemp -d "${TMPDIR:-/tmp}/robot-signals.XXXXXXXX")"
echo "Output directory $work"
sha256sum -c MODEL_SHA256SUMS
cache="${ROBOT_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/labor-policy-bench/robot-v1}"
raw="${ROBOT_RAW:-$cache/main_data.dta}"
mkdir "$work/results"
case "${1:-raw}" in
sources)
    python3 sources.py "${SIGNAL_CACHE:-$cache/signals}" "$work/data"
    diff -qr data "$work/data"
    exit 0
    ;;
scores)
    cp results/{predictions,observed,inputs,coefficients,training,early_mean,closings}.csv "$work/results/"
    ;;
raw)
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
    python3 forecast.py "$raw" "$work/results"
    ;;
*) echo 'Usage: bash reproduce.sh [raw|sources|scores]' >&2; exit 2;;
esac
python3 evaluate.py "$work/results"
if [[ "${1:-raw}" == "raw" ]]; then
    python3 closing.py "$work/results" --raw "$raw"
else
    python3 closing.py "$work/results"
fi
diff -qr results "$work/results"
python3 -m unittest -q test_signals
sha256sum -c SHA256SUMS
