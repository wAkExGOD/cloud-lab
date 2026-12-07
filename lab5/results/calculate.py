"""Reproduce the lab cost estimates from the measured volumes in this directory."""
from pathlib import Path
import re
from math import ceil

RESULTS = Path(__file__).resolve().parent
MIB = 2**20
GIB = 2**30
TIB = 2**40
DAY = 8_640_000
YEAR = 365 * DAY
S3_RATES = (0.023, 0.004)
GLUE = 0.44 * 10 / 60


def extract(filename, pattern):
    data = (RESULTS / filename).read_text()
    return [int(value) for value in re.findall(pattern, data, flags=re.MULTILINE)]


def price(byte_count):
    billed_mib = max(10, ceil(byte_count / MIB))
    return billed_mib, billed_mib * MIB * 5 / TIB


def metrics():
    ser = [extract('01-benchmarks.txt', pattern)[-1] / 100_000 for pattern in
           (r'^json +bytes +(\d+)', r'^proto +bytes +(\d+)')]
    sample = extract('04-datasets.txt', r'^(?:raw \(CSV\)|curated \(Parquet\)) +(\d+) байт')
    assert len(sample) == 6 and sample[0] == sample[2] == sample[4]
    formats = dict(zip(('CSV', 'Parquet Snappy', 'Parquet ZSTD', 'Parquet без сжатия'),
                       (sample[0], sample[1], sample[3], sample[5])))
    scan = extract('05-query-cost.txt', r'^[1-4]\. .*? +(\d+) байт')
    assert len(scan) == 4 and scan[0] == formats['CSV']
    annual_scan = [scan[0] * YEAR / 500_000, *(n * DAY / 100_000 for n in scan[1:])]
    storage = {name: n / 500_000 * YEAR / GIB for name, n in formats.items()}
    return ser, formats, scan, annual_scan, storage


def lifecycle(daily_count, formats):
    gib = (formats['CSV'] + formats['Parquet Snappy']) / 500_000 * daily_count * 365 / GIB
    regular = gib * S3_RATES[0]
    with_policy = gib / 365 * (30 * S3_RATES[0] + 335 * S3_RATES[1])
    return gib, regular, with_policy, (1 - with_policy / regular) * 100


if __name__ == '__main__':
    ser, formats, scan, annual_scan, storage = metrics()
    for name, per_tick in zip(('JSON', 'Protobuf'), ser):
        print(f'{name:17s} {per_tick:.5f} B/tick, {per_tick * DAY:,.1f} B/day, '
              f'{per_tick * YEAR / GIB:.6f} GiB/year-volume')
    print('\nAthena: sample then annual inventory (scan bytes, billed MiB, USD)')
    for i, (n, scaled) in enumerate(zip(scan, annual_scan), 1):
        m, c = price(n)
        mm, cc = price(scaled)
        print(f'{i}. {n:,} B / {m:,} MiB / {c:.9f} USD | {scaled:,.1f} B / {mm:,} MiB / {cc:.9f} USD')
    print(f'Annual billed price ratio: {price(annual_scan[0])[1] / price(annual_scan[-1])[1]:.3f}x')
    print('\nS3: yearly inventory GiB, Standard/Glacier IR monthly, Standard/Glacier IR for 12 months')
    for name, gib in storage.items():
        std, ir = (gib * rate for rate in S3_RATES)
        print(f'{name:20s} {gib:.6f} GiB   {std:.6f} / {ir:.6f} USD/month   '
              f'{std*12:.6f} / {ir*12:.6f} USD / 12 months')
    for name in ('Parquet Snappy', 'Parquet ZSTD'):
        saving = (storage['CSV'] - storage[name]) * S3_RATES[0]
        print(f'{name}: Glue {GLUE:.6f} USD / {saving:.6f} USD/month = {GLUE/saving:.6f} months; '
              f'if each of two operations takes 10 minutes: {2*GLUE/saving:.6f} months')
    print('\nLifecycle (both zones, CSV and Snappy):')
    for daily_count in (100_000, DAY):
        gib, regular, policy, saving = lifecycle(daily_count, formats)
        print(f'{daily_count:,} ticks/day: {gib:.6f} GiB, {regular:.6f} -> '
              f'{policy:.6f} USD/month, reduction {saving:.2f}%')
