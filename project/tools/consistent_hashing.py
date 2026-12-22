"""Сравнение размещения ключей при добавлении узла."""
import argparse
from bisect import bisect_left
from collections import Counter
import hashlib
from statistics import pstdev


def h(text):
    return int.from_bytes(hashlib.md5(text.encode()).digest(), "big")


class Ring:
    def __init__(self, nodes, vnodes):
        self.points = sorted((h(f"node{node}#{i}"), node)
                             for node in range(nodes) for i in range(vnodes))
        self.keys = [point for point, _ in self.points]

    def node(self, digest):
        return self.points[bisect_left(self.keys, digest) % len(self.points)][1]


def show_load(name, load):
    mean = sum(load) / len(load)
    deviation = max(abs(n - mean) for n in load) / mean
    variation = pstdev(load) / mean
    print(f"{name}: {load}, max отклонение={deviation:.2%}, CV={variation:.2%}")


def main(nodes, n_keys, vnodes):
    keys = [h(f"key-{i}") for i in range(n_keys)]
    count = nodes + 1
    moved = sum(digest % nodes != digest % count for digest in keys)
    print(f"узлов {nodes} -> {count}, ключей {n_keys}")
    print(f"модуль: {moved}/{n_keys} = {moved/n_keys:.2%}, теория={nodes/count:.2%}")
    load = Counter(digest % count for digest in keys)
    show_load("модуль", [load[i] for i in range(count)])

    for v in vnodes:
        old, new = Ring(nodes, v), Ring(count, v)
        load = Counter()
        moved = 0
        for digest in keys:
            node = new.node(digest)
            load[node] += 1
            if old.node(digest) != node:
                assert node == nodes
                moved += 1
        print(f"кольцо ({v} виртуальных точек/узел): {moved}/{n_keys} = "
              f"{moved/n_keys:.2%}, теория≈{1/count:.2%}")
        show_load("кольцо", [load[i] for i in range(count)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("nodes", type=int, nargs="?", default=4)
    parser.add_argument("keys", type=int, nargs="?", default=100_000)
    parser.add_argument("vnodes", type=int, nargs="*", default=[1, 10, 100])
    a = parser.parse_args()
    if min([a.nodes, a.keys, *a.vnodes]) < 1:
        parser.error("количество узлов, ключей и виртуальных точек должно быть положительным")
    main(a.nodes, a.keys, a.vnodes)
