#!/usr/bin/env bash
# Clone pinned revisions into scratch space. Never edit a previous source tree.
set -euo pipefail
root="$(cd "$(dirname "$0")" && pwd -P)"
work="$(mktemp -d "${TMPDIR:-/tmp}/macro-review.XXXXXXXX")"
echo "Run directory $work"
julia_bin="${JULIA:-julia}"
export OPENBLAS_NUM_THREADS=1 JULIA_NUM_PRECOMPILE_TASKS=4
"$julia_bin" --startup-file=no -t1 -e 'VERSION == v"1.10.14" || error("Use Julia 1.10.14 to reproduce these paths.")'

checkout() {
    local dest="$work/$1"
    git init -q "$dest"
    git -C "$dest" fetch -q --depth=1 "https://github.com/$2.git" "$3"
    git -C "$dest" checkout -q --detach "$3"
    test "$(git -C "$dest" rev-parse HEAD)" = "$3"
}
checkout BeforeIT bancaditalia/BeforeIT.jl f1fea1d4e6ab02f9240074895557207392f2a470
checkout Latest bancaditalia/BeforeIT.jl a03160252203488d70661284b9a50403454c92dd
checkout US MarketsReplica/US_BeforeIT.jl 6e2b99df761ae35f5562aa7c9749bbe05c22aa95
cp -R "$root/env/bench" "$work/bench"
cp -R "$root/env/latestenv" "$work/latestenv"
cp -R "$work/bench" "$work/usbench"
sed 's~path = "../BeforeIT"~path = "../US"~' "$work/bench/Manifest.toml" > "$work/usbench/Manifest.toml"
mkdir "$work/out"
for env in bench latestenv usbench US/scripts/us; do
    "$julia_bin" --project="$work/$env" --startup-file=no -t1 -e 'import Pkg; Pkg.instantiate()'
done

probe() {
    "$julia_bin" --project="$work/$1" --startup-file=no -t1 "$root/probe.jl" "$2" 64 "$3" "$work/out" > "$work/$2.log" 2>&1
    if [[ "$2" == main || "$2" == us ]]; then
        "$julia_bin" --project="$work/$1" --startup-file=no -t1 "$root/matching.jl" "$2" "$work/out" > "$work/$2-matching.log" 2>&1
    fi
    echo "Finished $2"
}
diagnostic() {
    (cd "$work/US" && "$julia_bin" --project=scripts/us --startup-file=no -t1 scripts/us/forecasting/diagnostics/stage2b/utilization_diagnostic.jl "$work/out/stage.csv") > "$work/stage.log" 2>&1
}
if [[ "${PARALLEL:-0}" == 1 ]]; then
    probe bench release 0.0001 & p1=$!
    probe bench elementwise 0.0001 & p2=$!
    probe latestenv main 0.0001 & p3=$!
    probe latestenv large 0.0002 & p4=$!
    probe usbench us 0.0001 & p5=$!
    diagnostic & p6=$!
    for job in "$p1" "$p2" "$p3" "$p4" "$p5" "$p6"; do wait "$job"; done
else
    probe bench release 0.0001
    probe bench elementwise 0.0001
    probe latestenv main 0.0001
    probe latestenv large 0.0002
    probe usbench us 0.0001
    diagnostic
fi
test -s "$work/out/stage.csv"
"$julia_bin" --project="$work/latestenv" --startup-file=no -t1 "$root/ar1.jl" "$work/out/ar1.csv"
{
    echo 'baseline,firms,workers,initial_employed,desired_if_zero_demand,pct_workers'
    "$julia_bin" --project="$work/latestenv" --startup-file=no -t1 "$root/hiring_floor.jl" main
    "$julia_bin" --project="$work/usbench" --startup-file=no -t1 "$root/hiring_floor.jl" us
} > "$work/floor.csv"
diff -u "$root/hiring_floor.csv" "$work/floor.csv"
python3 "$root/summarize.py" "$work/out" "$work/results"
echo "Comparing CSVs in $work/results to archived results"
diff -qr "$root/results" "$work/results"
