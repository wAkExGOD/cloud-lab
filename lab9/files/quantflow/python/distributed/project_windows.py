"""Расчёт окон из конечного набора Kinesis и запись итогов с проверкой версии."""
import argparse
from collections import defaultdict
from decimal import Decimal
import json

import boto3

from versioned_store import ensure_table, read, write

KEY_TYPES = {"symbol": "S", "window_start": "N"}


def snapshots(table):
    params = {"ConsistentRead": True}
    while True:
        response = table.scan(**params)
        yield from response["Items"]
        if "LastEvaluatedKey" not in response:
            return
        params["ExclusiveStartKey"] = response["LastEvaluatedKey"]


def calculate(kin, stream, width, wanted=None):
    rows = defaultdict(lambda: {"count": 0, "total": 0, "volume": 0})
    for page in kin.get_paginator("list_shards").paginate(StreamName=stream):
        for shard in page["Shards"]:
            cursor = kin.get_shard_iterator(
                StreamName=stream, ShardId=shard["ShardId"], ShardIteratorType="TRIM_HORIZON"
            )["ShardIterator"]
            while cursor:
                batch = kin.get_records(ShardIterator=cursor, Limit=1000)
                for record in batch["Records"]:
                    tick = json.loads(record["Data"])
                    ts = tick["ts_ms"]
                    key = tick["symbol"], ts - ts % width
                    if wanted is not None and key != wanted:
                        continue
                    row = rows[key]
                    price = tick["price_cents"]
                    row["count"] += 1
                    row["total"] += price
                    row["volume"] += tick["volume"]
                    row["min"] = min(price, row.get("min", price))
                    row["max"] = max(price, row.get("max", price))
                if not batch["Records"] and not batch.get("MillisBehindLatest", 0):
                    break
                cursor = batch.get("NextShardIterator")
    return rows


def fields(pair, stats):
    return {
        "symbol": pair[0], "window_start": pair[1], "count": stats["count"],
        "avg_price": (Decimal(stats["total"]) / stats["count"] / 100).quantize(Decimal("0.0001")),
        "min_price": Decimal(stats["min"]) / 100, "max_price": Decimal(stats["max"]) / 100,
        "volume": stats["volume"],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stream", required=True)
    parser.add_argument("--table", required=True)
    parser.add_argument("--window-ms", type=int, default=60000)
    args = parser.parse_args()
    if args.window_ms <= 0:
        parser.error("--window-ms должен быть положительным")

    kin = boto3.client("kinesis")
    table = ensure_table(boto3.resource("dynamodb"), args.table, KEY_TYPES)

    # Версии фиксируем до чтения потока. При конфликте повторяем чтение версии
    # и расчёт окна, чтобы старый снимок котировок не затёр новый результат.
    previous = {(item["symbol"], item["window_start"]): item for item in snapshots(table)}
    rows = calculate(kin, args.stream, args.window_ms)
    count_written = count_conflict = 0
    for pair, stats in sorted(rows.items()):
        key = {"symbol": pair[0], "window_start": pair[1]}
        old = previous.get(pair, {})
        for attempt in range(1, 9):
            item = fields(pair, stats)
            if all(old.get(name) == value for name, value in item.items()) and "version" in old:
                break
            if write(table, item, old):
                count_written += 1
                break
            count_conflict += 1
            if attempt == 8:
                raise RuntimeError(f"не удалось обновить окно {pair} после {attempt} попыток")
            old = read(table, key)
            stats = calculate(kin, args.stream, args.window_ms, wanted=pair)[pair]
    print(f"прочитано={sum(item['count'] for item in rows.values())}, окон={len(rows)}, "
          f"изменено={count_written}, конфликтов={count_conflict}")
    if rows:
        pair = min(rows)
        print("пример:", read(table, {"symbol": pair[0], "window_start": pair[1]}))


if __name__ == "__main__":
    main()
