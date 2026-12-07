#!/usr/bin/env python3
"""Эталонные размеры озера данных по всем вариантам (запускается в контейнере)."""
import json, os, shutil, sys
sys.path.insert(0, "/work")
import make_dataset as M
import query_cost as Q

vars_ = json.load(open("/work/vars.json"))
out = []
for i, p in enumerate(vars_, 1):
    for d in ("lake/raw", "lake/curated"):
        shutil.rmtree(d, ignore_errors=True)
    parts = M.build(p["ticker"], p["seed"], p["base_cents"], p["step_cents"], p["interval_ms"], 100000, 5)
    raw = M.write_raw(parts)
    cur = M.write_curated(parts, "snappy")
    zst_parts = parts
    shutil.rmtree("lake/curated", ignore_errors=True)
    zst = M.write_curated(zst_parts, "zstd")
    shutil.rmtree("lake/curated", ignore_errors=True)
    cur = M.write_curated(parts, "snappy")
    import glob
    day = sorted(glob.glob("lake/curated/ticks/dt=*/*.parquet"))[2]
    col = Q.parquet_column_bytes([day], ["price_cents"])
    daycsv = os.path.getsize(sorted(glob.glob("lake/raw/ticks/dt=*/*.csv"))[2])
    out.append({"v": i, "ticker": p["ticker"], "raw": raw, "snappy": cur, "zstd": zst,
                "day_csv": daycsv, "day_col": col})
    print(f"{i:2d} {p['ticker']:<8} csv {raw:>9} snappy {cur:>8} zstd {zst:>8} "
          f"день csv {daycsv:>8} столбец {col:>7}", flush=True)
json.dump(out, open("/work/lake_ref.json", "w"), ensure_ascii=False, indent=1)
