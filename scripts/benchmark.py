"""Closed-loop HTTP benchmark; results reflect the actual execution environment."""

import argparse
import concurrent.futures
import http.client
import json
import math
import os
import platform
import time
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('--host', default='127.0.0.1')
p.add_argument('--port', type=int, default=8000)
p.add_argument('--seconds', type=int, default=10)
p.add_argument('--output', default='reports')
args = p.parse_args()
body = json.dumps(
    {
        'inputs': [
            {
                'name': 'features',
                'datatype': 'FP32',
                'shape': [1, 8],
                'data': [5, 30, 6, 1, 900, 2.5, 37, -122],
            }
        ]
    }
)


def run(concurrency, seconds):
    end = time.perf_counter() + seconds

    def worker():
        c = http.client.HTTPConnection(args.host, args.port, timeout=5)
        times = []
        errors = 0
        while time.perf_counter() < end:
            start = time.perf_counter()
            try:
                c.request(
                    'POST',
                    '/v2/models/house-price/infer',
                    body,
                    {'Content-Type': 'application/json'},
                )
                r = c.getresponse()
                data = r.read()
                if (
                    r.status == 200
                    and abs(json.loads(data)['outputs'][0]['data'][0] - 330648.84) < 0.5
                ):
                    times.append((time.perf_counter() - start) * 1000)
                else:
                    errors += 1
            except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError):
                errors += 1
                c.close()
        c.close()
        return times, errors

    start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(lambda _: worker(), range(concurrency)))
    elapsed = time.perf_counter() - start
    values = sorted(x for times, _ in results for x in times)
    errors = sum(e for _, e in results)

    def percentile(q):
        return values[max(0, math.ceil(q * len(values)) - 1)] if values else None

    return {
        'concurrency': concurrency,
        'seconds': round(elapsed, 3),
        'success': len(values),
        'errors': errors,
        'rps': round(len(values) / elapsed, 2),
        'p50_ms': percentile(0.5),
        'p95_ms': percentile(0.95),
        'p99_ms': percentile(0.99),
    }


run(1, 2)
results = [run(c, args.seconds) for c in (1, 4, 16)]
out = Path(args.output)
out.mkdir(exist_ok=True, parents=True)
meta = {
    'host_platform': platform.platform(),
    'host_cpu_count': os.cpu_count(),
    'git_sha': os.getenv('GITHUB_SHA', 'local'),
    'container_limits': os.getenv('BENCHMARK_LIMITS', 'not verified'),
    'batch_size': 1,
    'duration_per_stage_s': args.seconds,
    'results': results,
}
(out / 'load.json').write_text(json.dumps(meta, indent=2))
lines = [
    '# Отчёт о нагрузочном тестировании',
    '',
    f'Среда: {meta["host_platform"]}; CPU хоста: {meta["host_cpu_count"]}; лимиты: {meta["container_limits"]}.',
    f'Коммит: {meta["git_sha"]}. Batch=1, прогрев 2 с, каждый этап {args.seconds} с. Closed-loop HTTP, клиент и сервис на одном хосте.',
    '',
    '| Конкурентность | Успех | Ошибки | RPS | p50, мс | p95, мс | p99, мс |',
    '|---:|---:|---:|---:|---:|---:|---:|',
]
for r in results:
    fmt = lambda v: f'{v:.2f}' if v is not None else '—'
    lines.append(
        f'| {r["concurrency"]} | {r["success"]} | {r["errors"]} | {r["rps"]} | {fmt(r["p50_ms"])} | {fmt(r["p95_ms"])} | {fmt(r["p99_ms"])} |'
    )
lines += [
    '',
    'RPS — успешные ответы в секунду; перцентили рассчитаны по успешным запросам. Результаты не являются гарантией производительности на другом оборудовании.',
]
(out / 'load.md').write_text('\n'.join(lines) + '\n')
print('\n'.join(lines))
if any(r['errors'] or not r['success'] for r in results):
    raise SystemExit(1)
