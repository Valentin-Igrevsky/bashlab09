#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
ZAP_IMAGE=${ZAP_IMAGE:-zaproxy/zap-stable@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c}
TARGET_URL=${TARGET_URL:-http://127.0.0.1:8080}
OUT_DIR="$ROOT/pipeline/dast/reports"
mkdir -p "$OUT_DIR"
set +e
docker run --rm --network host --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$ROOT/pipeline/dast:/zap/wrk:rw" "$ZAP_IMAGE" \
  zap-baseline.py -t "$TARGET_URL" -c zap-baseline.conf \
  -J reports/zap-report.json -r reports/zap-report.html -x reports/zap-report.xml \
  -z '-silent' 2>&1 | tee "$OUT_DIR/scan.log"
status=${PIPESTATUS[0]}
set -e
printf '%s\n' "$status" > "$OUT_DIR/exit-code.txt"
test -s "$OUT_DIR/zap-report.json" || exit 3
if (( status > 2 )); then exit "$status"; fi
if [[ ${DAST_GATE:-audit} == block ]]; then exit "$status"; fi
