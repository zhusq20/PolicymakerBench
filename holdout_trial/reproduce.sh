#!/usr/bin/env bash
# Run offline using only the six sealed submissions. Full search overwrites derived files.
set -euo pipefail
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
workers=${2:-12}
sha256sum --quiet -c protocol.sha256 -c answers.sha256 -c runner.sha256 -c analysis.sha256
case "${1:-check}" in
  full) python -B contest.py --workers "$workers" ;;
  check) sha256sum --quiet -c results.sha256 ;;
  *) echo "Usage: ./reproduce.sh [check|full] [workers]" >&2; exit 2 ;;
esac
python -B check.py --workers "$workers" | tee results/check.txt
python -B compare.py
python -B accounting.py
python -B starts.py --workers "$workers"
python -B play.py
sha256sum --quiet -c results.sha256
echo "All result digests match."
