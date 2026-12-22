#!/usr/bin/env bash
# Изолированный Compose-проект, отдельные тома и случайный порт.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
scratch=$(mktemp -d)
export TLS_DIR="$scratch/tls" HTTPS_PORT=0
# Не использовать пароль локальной базы в проверке.
export POSTGRES_PASSWORD=quantflow-test
export APP_IMAGE=quantflow/project:1.0 DB_IMAGE=quantflow/project-db:1.0
compose=(docker compose --project-name "quantflow-test-$$" -f "$root/compose.yaml")
cleanup() {
  result=$?
  trap - EXIT
  if [[ "$result" != 0 ]]; then
    "${compose[@]}" ps -a >&2 || true
    "${compose[@]}" logs --no-color >&2 || true
  fi
  "${compose[@]}" down --volumes --remove-orphans || true
  rm -rf -- "$scratch"
  exit "$result"
}
trap cleanup EXIT

bash "$root/scripts/tls.sh" "$TLS_DIR"
"${compose[@]}" build app db
"${compose[@]}" up -d --wait --wait-timeout 90 --no-build

function check() {
  local binding
  binding=$("${compose[@]}" port app 8443)
  python3 "$root/tests/smoke.py" "${binding##*:}" "$TLS_DIR/ca.crt" "$scratch/run.json" "$@"
}

check
"${compose[@]}" restart db app
"${compose[@]}" up -d --wait --wait-timeout 90 --no-build
check --after-restart
