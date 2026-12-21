#!/usr/bin/env bash
# Запуск из любого каталога после docker compose up.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
compose=(docker compose --env-file "$root/files/env.var07" -f "$root/files/compose.yaml")
url=http://127.0.0.1:8007
scratch=$(mktemp -d)
stopped=
trap 'if [[ -n "$stopped" ]]; then docker start "$stopped" >/dev/null; fi; rm -rf "$scratch"' EXIT

function sample() {
  local path=$1 code instance upstream n
  for n in {1..6}; do
    code=$(curl -sS --max-time 10 -D "$scratch/headers" -o "$scratch/body" -w '%{http_code}' "$url$path")
    instance=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["instance"])' "$scratch/body")
    upstream=$(awk 'tolower($1)=="x-upstream:" {sub(/^[^:]*: +/, ""); sub(/\r$/, ""); print}' "$scratch/headers")
    printf '%s | %s | %-12s | %s\n' "$n" "$code" "$instance" "$upstream"
    [[ "$code" == 200 ]]
  done
}

function experiment() {
  local service=$1 path=$2 target
  target=$("${compose[@]}" ps -q "$service" | awk 'NR==1 {print}')
  printf '\n%s — соответствие адресов\n' "$service"
  "${compose[@]}" ps -q "$service" | xargs docker inspect -f \
    '{{.Config.Hostname}} {{.Name}} {{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}'
  printf '\n%s — до остановки\n' "$service"
  sample "$path"
  printf '\n%s — после остановки %s\n' "$service" "$(docker inspect -f '{{.Name}}' "$target")"
  docker stop "$target" >/dev/null
  stopped=$target
  sample "$path"
  docker start "$target" >/dev/null
  stopped=
  sleep 12
  printf '\n%s — после возврата\n' "$service"
  sample "$path"
}

experiment indicators-api /health
experiment signal-api /v1/signal/GOLF
