#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1 JULIA_NUM_PRECOMPILE_TASKS=4
if [[ "${1:-}" == hours ]]; then
    python3 careers/test_hours.py
    python3 careers/evaluate_hours.py
    (cd careers && sha256sum -c HOURS_SHA256SUMS)
    exit 0
fi
julia_bin="${JULIA:-julia}"
"$julia_bin" --startup-file=no -e 'VERSION == v"1.10.14" || error("Use Julia 1.10.14")'
python3 panel.py
work="${LABOR_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/labor-policy-bench/v1}"
mkdir -p "$work"
work="$(cd "$work" && pwd -P)"
checkout() {
    local dest="$work/$1"
    if [[ ! -d "$dest/.git" ]]; then
        mkdir "$dest"
        git init -q "$dest"
        git -C "$dest" fetch -q --depth=1 "https://github.com/$2.git" "$3"
        git -C "$dest" checkout -q --detach "$3"
    fi
    test "$(git -C "$dest" rev-parse HEAD)" = "$3"
    git -C "$dest" diff --exit-code HEAD -- src Project.toml data
}
checkout Latest bancaditalia/BeforeIT.jl a03160252203488d70661284b9a50403454c92dd
checkout US MarketsReplica/US_BeforeIT.jl 6e2b99df761ae35f5562aa7c9749bbe05c22aa95
if [[ ! -d "$work/latestenv" ]]; then
    cp -R ../macro_review/env/latestenv "$work/latestenv"
fi
diff -qr ../macro_review/env/latestenv "$work/latestenv"
run_julia() {
    "$julia_bin" --project="$work/latestenv" --startup-file=no -t1 "$@"
}
us="$work/US/data/us/baselines/US_2024Q4_structural.jld2"
run_julia -e 'import Pkg; Pkg.instantiate()'
if [[ "${1:-}" == careers ]]; then
    python3 careers/test_careers.py
    python3 careers/validate.py
    run_julia careers/tests.jl "$us"
    run_julia careers/run.jl "$us"
    python3 careers/summary.py
    (cd careers && sha256sum -c SHA256SUMS)
    exit 0
fi
run_julia tests/runtests.jl "$us"
run_julia backtest.jl
run_julia duration_test.jl
run_julia simulate.jl "$us"
python3 summarize.py
sha256sum -c SHA256SUMS
