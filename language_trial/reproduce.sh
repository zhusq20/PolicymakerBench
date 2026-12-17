#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1
sha256sum --quiet -c analysis.sha256
python -B enact.py
python -B score.py
python -B analyze.py
python -B verify.py
sha256sum --quiet -c results.sha256
if [[ "${1:-}" == --excel ]]; then python -B sheets.py; fi
echo "All three stages reproduced and checked."
