"""Black-box OIP checks; no non-standard test dependencies."""

import json
import random
import sys
import time
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8000'
PATH = '/v2/models/house-price'
SAMPLE = [5, 30, 6, 1, 900, 2.5, 37, -122]
FP32_MAX = (2**24 - 1) * 2.0**104


def req(path, data=None, raw=None):
    body = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
    request = urllib.request.Request(
        BASE + path, data=body, headers={'Content-Type': 'application/json'}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def payload(n=1, data=None):
    return {
        'id': 'test-42',
        'inputs': [
            {
                'name': 'features',
                'datatype': 'FP32',
                'shape': [n, 8],
                'data': data if data is not None else SAMPLE * n,
            }
        ],
    }


def validate(result, n):
    assert result['model_name'] == 'house-price' and result['model_version'] == '1'
    assert result['id'] == 'test-42'
    o = result['outputs'][0]
    assert o['name'] == 'price' and o['datatype'] == 'FP32' and o['shape'] == [n, 1]
    assert len(o['data']) == n and all(0 <= x <= FP32_MAX for x in o['data'])
    return o['data']


for p in (
    '/v2',
    '/v2/health/live',
    '/v2/health/ready',
    PATH,
    PATH + '/ready',
    PATH + '/versions/1',
    PATH + '/versions/1/ready',
):
    assert req(p)[0] == 200, p
m = req(PATH)[1]
assert m['inputs'] == [{'name': 'features', 'datatype': 'FP32', 'shape': [-1, 8]}]
assert m['outputs'] == [{'name': 'price', 'datatype': 'FP32', 'shape': [-1, 1]}]
status, r = req(PATH + '/infer', payload())
assert status == 200
value = validate(r, 1)[0]
assert abs(value - 330648.84) < 0.5, value
# Single-row PyTorch predictions with the published MLP and StandardScaler.
rows = [
    SAMPLE,
    [8, 30, 6, 1, 900, 2.5, 37, -122],
    [4.445, 52, 5.5346, 1.1509, 742, 2.3333, 37.77, -122.43],
    [2, 12, 4, 1, 1000, 3, 34, -118],
]
expected = [330648.84, 447336.53, 331777.34, 165559.17]
prices = validate(req(PATH + '/infer', payload(4, rows))[1], 4)
assert all(abs(a - b) < 0.5 for a, b in zip(prices, expected)), prices
# Include real rows alongside extremes: one extreme must not spoil the whole batch.
limits = [3e38, 1e-38, FP32_MAX, -FP32_MAX, 2.0**-149, -(2.0**-149)]
extremes = [SAMPLE]
for limit in limits:
    for column in range(8):
        row = SAMPLE.copy()
        row[column] = limit
        extremes.append(row)
extremes.extend([[FP32_MAX, 0, 2.0**-149, -FP32_MAX, 0, 0, 0, 0], SAMPLE])
status, result = req(PATH + '/infer', payload(len(extremes), extremes))
assert status == 200, result
edge_prices = validate(result, len(extremes))
assert edge_prices[0] == edge_prices[-1] == value
assert edge_prices[1] == FP32_MAX
for rooms in (0, -1):
    row = SAMPLE.copy()
    row[2] = rooms
    validate(req(PATH + '/infer', payload(1, row))[1], 1)
assert req(PATH + '/versions/1/infer', payload())[1] == r
for p in ('/v2/models/unknown', PATH + '/versions/2', PATH + '/versions/2/ready'):
    assert req(p)[0] == 404
for n in (1, 2, 17, 4096, 4097):
    print(f'Batch {n}', flush=True)
    start = time.perf_counter()
    a = req(PATH + '/infer', payload(n))
    mid = time.perf_counter()
    b = req(PATH + '/infer', payload(n, [SAMPLE] * n))
    end = time.perf_counter()
    assert a == b and a[0] == 200
    values = validate(a[1], n)
    assert all(abs(v - 330648.84) < 0.5 for v in values)
    print(f'  flat: {mid - start:.3f}s, nested: {end - mid:.3f}s', flush=True)
# Distinct rows exercise all workers. Check ordering across chunk boundaries.
n = 8192
large = [[i / 1000, *SAMPLE[1:]] for i in range(n)]
positions = [0, 2047, 2048, 4095, 4096, 6143, 6144, n - 1]
control = validate(
    req(PATH + '/infer', payload(len(positions), [large[i] for i in positions]))[1], len(positions)
)
start = time.perf_counter()
status, result = req(PATH + '/infer', payload(n, large))
assert status == 200, result
prices = validate(result, n)
assert [prices[i] for i in positions] == control
print(f'Batch {n} distinct: {time.perf_counter() - start:.3f}s', flush=True)
p = payload()
p.pop('id')
p['outputs'] = [{'name': 'price'}]
assert req(PATH + '/infer', p)[0] == 200
rng = random.Random(42)
for i in range(250):
    n = rng.randint(1, 32)
    data = [rng.uniform(-1e10, 1e10) for _ in range(n * 8)]
    status, result = req(PATH + '/infer', payload(n, data))
    assert status == 200, (i, status, result)
    validate(result, n)
invalid = [
    {},
    [],
    {'inputs': []},
    payload(0, []),
    payload(2, [1, 2, 3]),
    payload(1, [True] + SAMPLE[1:]),
    payload(1, ['1'] + SAMPLE[1:]),
    payload(1, [float('nan')] + SAMPLE[1:]),
    payload(1, [float('inf')] + SAMPLE[1:]),
    payload(1, [-1e39] + SAMPLE[1:]),
    payload(1, [1e300] + SAMPLE[1:]),
    payload(2, [SAMPLE[:4], SAMPLE + SAMPLE[:4]]),
    payload(4097, SAMPLE * 4096),
]
for key, value in [
    ('name', 'wrong'),
    ('datatype', 'INT64'),
    ('shape', [1, 3]),
    ('shape', [True, 8]),
    ('shape', [-1, 8]),
    ('shape', [1.0, 8]),
]:
    p = payload()
    p['inputs'][0][key] = value
    invalid.append(p)
for key, value in [
    ('id', 42),
    ('id', '\ud800'),
    ('outputs', [{'name': 'unknown'}]),
    ('outputs', None),
    ('parameters', {'x': []}),
]:
    p = payload()
    p[key] = value
    invalid.append(p)
for p in invalid:
    status, result = req(PATH + '/infer', p)
    assert status == 400 and isinstance(result['error'], str), (p, status, result)
assert req(PATH + '/infer', raw=b'{bad')[0] == 400
assert req(PATH + '/infer', raw=b' ' * (2 * 1024 * 1024 + 1))[0] == 413
assert req(PATH + '/ready')[0] == 200
print(
    f'PASS: health, metadata, versions, reference output, batching, 250 valid randomized inputs, {len(invalid) + 2} invalid cases and recovery'
)
