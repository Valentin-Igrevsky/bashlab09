#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
DATA_DIR=${DC_DATA_DIR:-$ROOT/.cache/dependency-check}
OUT_DIR=${SCA_OUT_DIR:-$ROOT/pipeline/sca/reports}
DC_BIN=${DC_BIN:-dependency-check}
mkdir -p "$DATA_DIR" "$OUT_DIR"
args=(--project lab09 --scan "$ROOT/app" --out "$OUT_DIR" --data "$DATA_DIR"
      --hints "$ROOT/pipeline/sca/hints.xml" --format JSON --format HTML --enableExperimental --disableOssIndex
      --disableRetireJS --disableKnownExploited --failOnCVSS 9)
if [[ ${DC_UPDATE:-0} == 1 ]]; then
  if [[ -n ${NVD_API_KEY:-} ]]; then args+=(--nvdApiKey "$NVD_API_KEY"); fi
else
  test -s "$DATA_DIR/odc.mv.db" || { echo 'Missing NVD database; restore the documented seed or use DC_UPDATE=1.' >&2; exit 3; }
  args+=(--noupdate)
fi
set +e
"$DC_BIN" "${args[@]}" 2>&1 | tee "$OUT_DIR/scan.log"
status=${PIPESTATUS[0]}
set -e
printf '%s\n' "$status" > "$OUT_DIR/exit-code.txt"
test -s "$OUT_DIR/dependency-check-report.json" || exit "${status:-3}"
if (( status != 0 && status != 1 )); then exit "$status"; fi
if [[ ${SCA_GATE:-audit} == block ]]; then exit "$status"; fi
