#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1
sha256sum --quiet -c analysis.sha256
for mode in open rates; do
    options=()
    if [[ "$mode" == rates ]]; then options+=(--rates); fi
    python -B evaluate.py "${options[@]}"
    python -B ranking.py "${options[@]}"
    python -B verify.py "${options[@]}"
    if [[ "${1:-}" == --excel ]]; then python -B workbook.py "${options[@]}"; fi
done
sha256sum --quiet -c results.sha256
echo "Both comparisons reproduced."
