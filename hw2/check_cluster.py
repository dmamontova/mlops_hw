import concurrent.futures
import json
import math
import sys
import time
import urllib.request
from pathlib import Path


def request(host, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        f'http://{host}:8000{path}',
        data=data,
        headers={'Content-Type': 'application/json', 'Connection': 'close'},
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)


def payload(income=5, n=1, db=False):
    p = {
        'id': 'check',
        'inputs': [
            {
                'name': 'features',
                'datatype': 'FP32',
                'shape': [n, 8],
                'data': [income, 30, 6, 1, 900, 2.5, 37, -122] * n,
            }
        ],
    }
    if db:
        p['parameters'] = {'feature_id': '1'}
    return p


def predict(host='inference', name='house-price', income=5, n=1, db=False):
    result = request(host, f'/v2/models/{name}/infer', payload(income, n, db))
    assert result['model_name'] == name and result['id'] == 'check'
    out = result['outputs'][0]
    assert out['shape'] == [n, 1] and out['datatype'] == 'FP32'
    assert len(out['data']) == n and all(math.isfinite(x) for x in out['data'])
    return result['model_version'], out['data'][0]


mode = sys.argv[1]
if mode == 'service':
    name, version = sys.argv[2:4]
    host = sys.argv[4] if len(sys.argv) > 4 else 'inference'
    assert request(host, '/v2/health/ready')['ready']
    m = request(host, f'/v2/models/{name}')
    assert m['name'] == name and m['versions'] == [version]
    assert m['inputs'][0]['shape'] == [-1, 8]
    actual, price = predict(host, name)
    assert actual == version and abs(price - 330648.84) < 0.5
elif mode == 'feature':
    case = json.loads(sys.argv[2])
    expected = case[sys.argv[3]]
    assert case['before'] != case['after']
    assert case['key'] == 'feature:' + case['request']['parameters']['feature_id']
    result = request('inference', '/v2/models/house-price/infer', case['request'])
    output = next(o for o in result['outputs'] if o['name'] == case['output'])
    assert output['data'] == expected, (output['data'], expected)
    print('ConfigMap Redis prediction:', output['data'])
elif mode == 'db':
    expected = int(sys.argv[2])
    direct = predict(income=expected)[1]
    via_db = predict(income=5, db=True)[1]
    assert math.isclose(direct, via_db, rel_tol=1e-6)
    if expected != 5:
        assert not math.isclose(via_db, predict(income=5)[1])
    print('DB prediction:', via_db)
elif mode == 'load':
    stop = Path('/tmp/stop-load')
    deadline = time.monotonic() + 330

    def worker(_):
        count = 0
        while not stop.exists() and time.monotonic() < deadline:
            try:
                predict(n=16)
                count += 1
            except (OSError, ValueError):
                pass
        return count

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        print('Successful load requests:', sum(pool.map(worker, range(16))))
