"""Детерминированное воспроизведение гонки составных операций чтения и записи."""
import argparse

import boto3

from versioned_store import ensure_table, read, write

parser = argparse.ArgumentParser()
parser.add_argument("--symbol", default="ALFA")
parser.add_argument("--table", default="positions")
args = parser.parse_args()
table = ensure_table(boto3.resource("dynamodb"), args.table, {"symbol": "S"})
key = {"symbol": args.symbol}


def reset():
    table.put_item(Item={**key, "qty": 100, "version": 0})


print(f"инструмент {args.symbol}")
reset()
qa = read(table, key)["qty"]
qb = read(table, key)["qty"]
table.put_item(Item={**key, "qty": qa + 10, "version": 1})
table.put_item(Item={**key, "qty": qb - 30, "version": 1})
result = read(table, key)
print(f"без условия: A и B прочитали 100, затем записали 110 и 70; итог qty={result['qty']} (ожидалось 80)")
assert result["qty"] == 70


def experiment(changes):
    reset()
    pending = dict(changes)
    attempts = dict.fromkeys(pending, 0)
    while pending:
        # Каждый участник текущего раунда читает до первой записи в этом раунде.
        snapshots = {name: read(table, key) for name in pending}
        for name, delta in list(pending.items()):
            old = snapshots[name]
            attempts[name] += 1
            ok = write(table, {**key, "qty": old["qty"] + delta}, old)
            print(f"  {name}, попытка {attempts[name]}, прочитана версия {old['version']}: "
                  f"{'запись принята' if ok else 'конфликт, перечитаем'}")
            if ok:
                del pending[name]
    result = read(table, key)
    print(f"с условием ({len(changes)} участника): qty={result['qty']}, "
          f"версия={result['version']}, попытки={attempts}")
    assert result["qty"] == 100 + sum(changes.values())
    assert result["version"] == len(changes)


experiment({"A": 10, "B": -30})
experiment({"A": 10, "B": -30, "C": 20})
