#!/usr/bin/env bash
# Выполняется после запуска композиции и сборки профиля jobs.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
dc=(docker compose --env-file files/env.var07 -f files/compose.yaml)
url=http://127.0.0.1:8007
series="$url/v1/series/GOLF?sma=12&ema=16&rsi=21&count"
mkdir -p results

function msg() {
  "${dc[@]}" run --rm --no-deps -T messaging "$@"
}

"${dc[@]}" ps > results/01-ps.txt
curl -fsS "$url/health" > results/01-health.json
curl -fsS "$series=1000" > results/01-series.json
curl -fsS "$url/risk/health" > results/01-risk-health.json
"${dc[@]}" logs --tail 5 gateway > results/01-gateway.log

"${dc[@]}" exec -T quote-service quote-client --target 127.0.0.1:50051 --only unary \
  --symbol GOLF --seed 1259 --base 10250 --step 7 --interval 500 --count 1000 --sma 12 --rsi 21 > results/01-grpc.txt
"${dc[@]}" exec -T tick-feed tick-client --host 127.0.0.1 --port 9001 --sma 12 --rsi 21 > results/01-tcp.txt
bash tools/check_balance.sh > results/02-03-13-balance.txt
"${dc[@]}" logs --tail 50 gateway | awk '/upstream_status="(502|504), 200"/' | tail -2 > results/03-gateway.log
curl -fsS "$url/v1/signal/GOLF" > results/13-signal.json
curl -fsS "$series=130" > results/13-reference-series.json
[[ $(curl -sS -o /dev/null -w '%{http_code}' "$url/v1/signal/ALFA") == 404 ]]
"${dc[@]}" exec -T signal-api id > results/13-user.txt
python3 - <<'PY' > results/13-validation.txt
import json
import math
from pathlib import Path

def read(name):
    return json.loads(Path("results", name).read_text())

reference = read("13-reference-series.json")
signal = read("13-signal.json")
for key, value in (("last", reference["last"]), ("sma", reference["sma"]["value"]),
                   ("rsi", reference["rsi"]["value"])):
    assert math.isclose(signal[key], value, rel_tol=1e-12)
assert signal["symbol"] == "GOLF" and signal["count"] == 130
assert signal["rsi_low"] == 41 and signal["rsi_high"] == 56
assert signal["decision"] == ("buy" if signal["rsi"] < 41 else "sell" if signal["rsi"] > 56 else "hold")
assert signal["trend"] == ("up" if signal["last"] > signal["sma"] else "down")
series = read("01-series.json")
old = Path("../lab6/results/01-launch.txt").read_text().splitlines()
assert series == next(json.loads(line) for line in old if line.startswith('{"count":1000,'))
print("Ряд из 1000 котировок полностью совпал с результатом lab6.")
print("last, sma и rsi для 130 котировок совпали между signal-api и indicators-api.")
print("Пороговые условия, направление тренда и код 404 для ALFA проверены.")
PY

msg inspect_lab.py subscribe > results/04-subscription.txt
{
  "${dc[@]}" run --rm --no-deps -T reporter
  "${dc[@]}" run --rm --no-deps -T reporter
} > results/04-reporter.txt
msg inspect_lab.py report cloud-lab-var07 GOLF > results/04-s3.txt
msg inspect_lab.py notifications > results/04-notifications.txt

# Свежие имена изолируют набор котировок от предыдущих запусков.
run_id=$(date +%s)
stream="ticks-lab10-07-$run_id"
table="window_stats_60_$run_id"
table30="window_stats_30_$run_id"
msg kinesis_producer.py --variant 7 --shards 5 --per-symbol 300 --stream "$stream" > results/06-kinesis.txt
grep -q 'MD5: 0' results/06-kinesis.txt
msg kinesis_consumer.py --stream "$stream" --table "$table" > results/07-windows-60.txt
msg inspect_lab.py table "$table" > results/07-table-first.json
msg kinesis_consumer.py --stream "$stream" --table "$table" > results/07-windows-repeat.txt
msg inspect_lab.py table "$table" > results/07-table-repeat.json
cmp results/07-table-first.json results/07-table-repeat.json > results/07-repeat.txt
printf 'Снимки DynamoDB после первого и повторного чтения побайтно совпали.\n' >> results/07-repeat.txt
msg kinesis_consumer.py --stream "$stream" --table "$table30" --window-ms 30000 > results/07-windows-30.txt
grep -q 'окон записано: 40$' results/07-windows-60.txt
grep -q 'окон записано: 80$' results/07-windows-30.txt
msg sqs_sns_demo.py > results/08-fifo.txt
msg dlq_filter_demo.py --symbol GOLF --max-receive 2 > results/08-09-dlq-2.txt
msg dlq_filter_demo.py --symbol GOLF --max-receive 3 > results/08-09-dlq-3.txt
msg lambda_handler.py --variant 7 > results/10-handler.txt
{
  msg register_lambda.py --stream "$stream" --parallel 5
  msg register_lambda.py --stream "$stream" --parallel 11
  msg register_lambda.py --stream "$stream" --parallel 5
} > results/10-mapping.txt
{
  msg kinesis_producer.py --variant 7 --shards 10 --per-symbol 10 --stream "project-$run_id"
  msg kinesis_consumer.py --stream "project-$run_id" --table "project_windows_$run_id"
} > results/project-stream.txt
