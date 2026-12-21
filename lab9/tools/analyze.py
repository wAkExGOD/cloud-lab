"""Расчёт ускорения, эффективности и оценки Монте-Карло по сырым результатам."""
import csv
from collections import defaultdict
from math import exp, sqrt
from pathlib import Path
from statistics import NormalDist

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


def records(name):
    for line in (RESULTS / name).read_text().splitlines():
        yield {key: float(value) for key, value in (pair.split("=") for pair in line.split())}


def benchmark():
    trials = defaultdict(list)
    for row in records("03-timings.txt"):
        trials[int(row["threads"])].append(row)
    assert all(len(group) == 3 for group in trials.values())
    assert len({(row["VaR99"], row["ES99"]) for group in trials.values() for row in group}) == 1
    best = {p: min(rows, key=lambda row: row["total_ms"]) for p, rows in trials.items()}
    t1 = best[1]["total_ms"]
    f = best[1]["serial_ms"] / t1
    rows = []
    for p, row in sorted(best.items()):
        s = t1 / row["total_ms"]
        kf = (1/s - 1/p) / (1 - 1/p) if p > 1 else None
        rows.append(dict(threads=p, best_ms=row["total_ms"], serial_ms=row["serial_ms"],
                         speedup=s, efficiency=s/p, amdahl=1/(f + (1-f)/p), karp_flatt=kf))
    with (RESULTS / "04-speedup.csv").open("w", newline="") as file:
        csv_out = csv.DictWriter(file, fieldnames=rows[0])
        csv_out.writeheader()
        csv_out.writerows(rows)

    lines = [
        "# Замеры Monte Carlo · вариант 7", "",
        "Mac16,7, 14 физических ядер (10 производительных + 4 эффективных). "
        "Контейнер видел 14 vCPU ARM64. Три замера на точку, в таблице минимум total_ms. "
        "Время запуска контейнера в замер программы не входит.", "",
        "| Потоков | Время, мс | serial_ms | Ускорение | Эффективность | Амдал | Карп — Флатт |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        kf = "—" if row["karp_flatt"] is None else f'{row["karp_flatt"]:.2%}'
        lines.append(
            f'| {row["threads"]} | {row["best_ms"]:.1f} | {row["serial_ms"]:.1f} | '
            f'{row["speedup"]:.3f} | {row["efficiency"]:.2%} | {row["amdahl"]:.3f} | {kf} |'
        )
    lines.extend(["", f"Доля последовательной части f = {best[1]['serial_ms']:.1f}/{t1:.1f} "
                  f"= {f:.4%}. Предел Амдала 1/f = {1/f:.2f}×.", "",
                  "График и команды приведены в [README](../README.md). "
                  "Все три серии сохранены в [03-timings.txt](../results/03-timings.txt).", ""])
    (ROOT / "docs" / "measurements.md").write_text("\n".join(lines))


def reproducibility():
    first, repeated, changed = list(records("05-seeds.txt"))
    fields = ("VaR99", "ES99")
    assert tuple(first[f] for f in fields) == tuple(repeated[f] for f in fields)
    assert first["seed"] != changed["seed"]
    assert all(first[f] != changed[f] for f in fields)

    # В модели независимо суммируются нормальные дневные лог-доходности.
    # Хвост потерь L соответствует нижнему 1 % лог-доходности.
    alpha, value = 0.01, 1_000_000
    n = first["paths"]
    mean = first["horizon"] * 0.0002
    std = sqrt(first["horizon"]) * 0.012
    normal = NormalDist()
    z = normal.inv_cdf(alpha)
    cutoff = exp(mean + std*z)
    e1 = exp(mean + std**2/2) * normal.cdf(z - std) / alpha
    e2 = exp(2*mean + 2*std**2) * normal.cdf(z - 2*std) / alpha
    var = value * (1 - cutoff)
    es = value * (1 - e1)
    var_se = value * cutoff * std / normal.pdf(z) * sqrt(alpha * (1-alpha) / n)
    tail_mean = alpha * value * (cutoff - e1)
    tail_second = alpha * value**2 * (cutoff**2 - 2*cutoff*e1 + e2)
    es_se = sqrt(tail_second - tail_mean**2) / (alpha*sqrt(n))
    with (RESULTS / "05-statistical-check.txt").open("w") as out:
        for name, reference, se in (("VaR99", var, var_se), ("ES99", es, es_se)):
            difference = abs(first[name] - changed[name])
            limit = 3 * sqrt(2) * se
            assert difference <= limit
            assert all(abs(run[name] - reference) <= 3*se for run in (first, changed))
            print(f"{name}: аналитически={reference:.2f}, Monte Carlo SE≈{se:.2f}, "
                  f"|seed1259−seed1260|={difference:.2f}, порог 3√2×SE≈{limit:.2f}", file=out)


if __name__ == "__main__":
    benchmark()
    reproducibility()
