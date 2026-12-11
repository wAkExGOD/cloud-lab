"""Estimate deployment cost using the measured mean response time."""
import json
from math import ceil
from pathlib import Path

HOURS = 730
REQUESTS = 500_000
FARGATE_CPU = 0.04048
FARGATE_MEMORY = 0.004445
ALB_HOUR = 0.0225
ALB_LCU_HOUR = 0.008
HTTP_API_MILLION = 1.00
LAMBDA_REQUESTS_MILLION = 0.20
LAMBDA_GIB_SECOND = 0.0000166667


def estimates(mean_ms):
    fargate = HOURS * 2 * (0.5 * FARGATE_CPU + FARGATE_MEMORY)
    alb = HOURS * (ALB_HOUR + ALB_LCU_HOUR)
    fixed = fargate + alb
    billed_ms = ceil(mean_ms)
    for mib in (512, 128):
        compute_per_million = (mib / 1024) * (billed_ms / 1000) * LAMBDA_GIB_SECOND * 1_000_000
        per_million = HTTP_API_MILLION + LAMBDA_REQUESTS_MILLION + compute_per_million
        yield {
            'memory_mib': mib, 'billed_ms': billed_ms, 'fargate': fargate, 'alb': alb, 'fixed': fixed,
            'compute': compute_per_million * REQUESTS / 1_000_000,
            'serverless': per_million * REQUESTS / 1_000_000,
            'break_even_requests': fixed / per_million * 1_000_000,
        }


if __name__ == '__main__':
    source = Path(__file__).with_name('06-benchmark-summary.json')
    mean_ms = json.loads(source.read_text())['1000']['mean_ms']
    print(f'Measured mean at count=1000: {mean_ms:.6f} ms')
    for scenario in estimates(mean_ms):
        for name, value in scenario.items():
            print(f'{name:>21s}: {value:.6f}')
        print()
