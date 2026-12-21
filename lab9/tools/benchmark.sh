#!/usr/bin/env bash
# Сначала собрать quantflow/mc-var:lab11 из docker/Dockerfile.mcvar.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
source files/quantflow/env.var07
image=quantflow/mc-var:lab11
cores=$(docker run --rm --entrypoint nproc "$image")
docker run --rm --entrypoint sh "$image" -c 'uname -m; nproc; cat /sys/fs/cgroup/cpu.max; cat /sys/fs/cgroup/cpuset.cpus.effective' > results/03-container.txt
opts=(--paths "$PATHS" --horizon "$HORIZON" --sigma "$SIGMA")
docker run --rm "$image" "${opts[@]}" --threads 1 --seed "$SEED" > results/03-warmup.txt

{
  for trial in 1 2 3; do
    while IFS= read -r threads; do
      printf 'trial=%s ' "$trial"
      docker run --rm "$image" "${opts[@]}" --threads "$threads" --seed "$SEED"
    done < <(printf '%s\n' 1 2 4 8 "$cores" 16 "$((2*cores))" | sort -nu)
  done
} > results/03-timings.txt

{
  for seed in "$SEED" "$SEED" "$((SEED+1))"; do
    printf 'seed=%s ' "$seed"
    docker run --rm "$image" "${opts[@]}" --threads "$THREADS" --seed "$seed"
  done
} > results/05-seeds.txt
