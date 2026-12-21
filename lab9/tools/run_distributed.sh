#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
dc=(docker compose --env-file files/quantflow/env.var07 -f files/quantflow/compose.yaml)
"${dc[@]}" up -d --wait moto
"${dc[@]}" --profile jobs build distributed
msg() { "${dc[@]}" run --rm --no-deps -T distributed "$@"; }
msg optimistic_lock.py --symbol GOLF > results/01-optimistic-lock.txt

run=$(date +%s)
stream="lab11-$run"
table="window_stats_$run"
{
  msg /previous/kinesis_producer.py --variant 7 --shards 5 --per-symbol 60 --stream "$stream"
  msg project_windows.py --stream "$stream" --table "$table"
  msg project_windows.py --stream "$stream" --table "$table"
  msg project_race.py --table "race_$run"
} > results/project-windows.txt
"${dc[@]}" run --rm --no-deps -T risk-job > results/project-risk-job.txt
