#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 JULIA_NUM_PRECOMPILE_TASKS=4
export JULIA="${JULIA:-julia}"
work="$(mktemp -d "${TMPDIR:-/tmp}/robot-replay.XXXXXXXX")"
echo "Output directory $work"
data="$PWD/data"
if [[ "${1:-}" == "raw" ]]; then
    cache="${ROBOT_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/labor-policy-bench/robot-v1}"
    mkdir -p "$cache"
    python3 prices.py "$cache" "$work/ppi.csv"
    cmp "$work/ppi.csv" ppi.csv
    python3 prepare.py "${ROBOT_RAW:-$cache/main_data.dta}" "$work/data"
    diff -qr data "$work/data"
    data="$work/data"
fi
if [[ "${1:-}" == "scores" ]]; then
    mkdir -p "$work/results"
    cp results/predictions.csv "$work/results/"
else
    "$JULIA" --startup-file=no -e 'VERSION==v"1.10.14" || error("Use Julia 1.10.14")'
    if [[ -z "${ROBOT_JULIA_PROJECT:-}" ]]; then
        git init -q "$work/Latest"
        git -C "$work/Latest" fetch -q --depth=1 https://github.com/bancaditalia/BeforeIT.jl.git a03160252203488d70661284b9a50403454c92dd
        git -C "$work/Latest" checkout -q --detach FETCH_HEAD
        cp -R ../macro_review/env/latestenv "$work/latestenv"
        export JULIA_PROJECT="$work/latestenv"
        "$JULIA" --startup-file=no -t1 -e 'import Pkg; Pkg.instantiate()'
    else
        export JULIA_PROJECT="$ROBOT_JULIA_PROJECT"
        diff -qr ../macro_review/env/latestenv "$JULIA_PROJECT"
    fi
    python3 replay.py "$data" "$work/results"
fi
python3 score.py "$data" "$work/results"
python3 diagnostics.py "$data" "$work/results"
python3 -m unittest -q test_robots
diff -qr results "$work/results"
sha256sum -c SHA256SUMS
