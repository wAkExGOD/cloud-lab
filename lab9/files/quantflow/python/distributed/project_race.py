"""Два параллельных обновления счётчика окна через ту же условную запись."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import boto3

from project_windows import KEY_TYPES
from versioned_store import ensure_table, read, write

parser = argparse.ArgumentParser()
parser.add_argument("--table", required=True)
parser.add_argument("--symbol", default="GOLF")
a = parser.parse_args()
table = ensure_table(boto3.resource("dynamodb"), a.table, KEY_TYPES)
key = {"symbol": a.symbol, "window_start": 1767225600000}
# Формат старой таблицы: поле version отсутствует.
table.put_item(Item={**key, "count": 60})
barrier = Barrier(2, timeout=30)


def worker(delta):
    worker_table = boto3.session.Session().resource("dynamodb").Table(a.table)
    for attempt in range(1, 9):
        old = read(worker_table, key)
        if attempt == 1:
            barrier.wait()
        if write(worker_table, {**old, **key, "count": old["count"] + delta}, old):
            return delta, attempt
    raise RuntimeError("исчерпаны попытки обновления")


with ThreadPoolExecutor(max_workers=2) as pool:
    attempts = list(pool.map(worker, (7, 11)))
for delta, attempt in attempts:
    print(f"добавили {delta} котировок, попыток={attempt}")
result = read(table, key)
print(f"было=60, добавили 7 и 11, итог={result['count']}, версия={result['version']}")
assert result["count"] == 78 and result["version"] == 2
assert sorted(attempt for _, attempt in attempts) == [1, 2]
