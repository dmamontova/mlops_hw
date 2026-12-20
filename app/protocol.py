import math

from app.model import N_FEATURES, f32

MAX_BATCH = 4096
INPUT = {'name': 'features', 'datatype': 'FP32', 'shape': [-1, N_FEATURES]}
OUTPUT = {'name': 'price', 'datatype': 'FP32', 'shape': [-1, 1]}


def parameters(obj):
    if 'parameters' in obj:
        p = obj['parameters']
        if not isinstance(p, dict) or any(
            type(v) not in (str, int, float, bool) or (type(v) is float and not math.isfinite(v))
            for v in p.values()
        ):
            raise ValueError('Invalid parameters')


def parse(payload):
    if not isinstance(payload, dict):
        raise TypeError('Expected JSON object')
    if 'id' in payload and type(payload['id']) is not str:
        raise ValueError('id must be a string')
    if 'id' in payload:
        payload['id'].encode('utf-8')
    parameters(payload)
    inputs = payload.get('inputs')
    if not isinstance(inputs, list) or len(inputs) != 1 or not isinstance(inputs[0], dict):
        raise ValueError('Exactly one input tensor is required')
    x = inputs[0]
    parameters(x)
    if x.get('name') != INPUT['name'] or x.get('datatype') != 'FP32':
        raise ValueError('Expected features of type FP32')
    shape = x.get('shape')
    if (
        not isinstance(shape, list)
        or len(shape) != 2
        or any(type(i) is not int for i in shape)
        or shape[1] != N_FEATURES
        or not 1 <= shape[0] <= MAX_BATCH
    ):
        raise ValueError(f'Expected shape [N,{N_FEATURES}], 1 <= N <= {MAX_BATCH}')
    n = shape[0]
    data = x.get('data')
    if not isinstance(data, list):
        raise TypeError('data must be an array')
    if len(data) == n and all(isinstance(row, list) and len(row) == N_FEATURES for row in data):
        rows = [[f32(v) for v in row] for row in data]
    elif len(data) == N_FEATURES * n:
        flat = [f32(v) for v in data]
        rows = [flat[i : i + N_FEATURES] for i in range(0, len(flat), N_FEATURES)]
    else:
        raise ValueError('data does not match shape')
    requested = payload.get('outputs', [{'name': 'price'}])
    if not isinstance(requested, list) or len(requested) > 1:
        raise ValueError('Invalid outputs')
    for out in requested:
        if not isinstance(out, dict) or out.get('name') != 'price':
            raise ValueError('Unknown output')
        parameters(out)
    return rows, payload.get('id'), bool(requested)


REQUEST_SCHEMA = {
    'type': 'object',
    'required': ['inputs'],
    'properties': {
        'id': {'type': 'string'},
        'parameters': {'type': 'object'},
        'inputs': {
            'type': 'array',
            'items': {
                'type': 'object',
                'required': ['name', 'datatype', 'shape', 'data'],
                'properties': {
                    'name': {'type': 'string'},
                    'datatype': {'type': 'string'},
                    'shape': {'type': 'array', 'items': {'type': 'integer'}},
                    'data': {'type': 'array', 'items': {}},
                },
            },
        },
        'outputs': {
            'type': 'array',
            'items': {
                'type': 'object',
                'required': ['name'],
                'properties': {'name': {'type': 'string'}},
            },
        },
    },
}
EXTRA = {
    'requestBody': {'required': True, 'content': {'application/json': {'schema': REQUEST_SCHEMA}}}
}
