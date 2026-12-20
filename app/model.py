"""California Housing MLP inference with the original Safetensors weights."""

import hashlib
import json
import math
import struct
from itertools import pairwise
from pathlib import Path

from safetensors import deserialize

REPO = 'shalev396/california-housing'
REVISION = '3b04cdba5f8f9433bb135dfc3be2ef5c64ff5179'
CHECKSUMS = {
    'model.safetensors': '9ba86a3eca5919bd6355f6ba81ce720fe507cf48eebcd77095da4d0e37ca0938',
    'config.json': '54123721e71f830ecf3891fcaffd85c68cf06e68fa66b5b4bb8179924093cf30',
    'scaler.json': '7721d60d59e59c90625df9831dd3360133878c860611c071a7f4cd783526c787',
}
FEATURES = [
    'MedInc',
    'HouseAge',
    'AveRooms',
    'AveBedrms',
    'Population',
    'AveOccup',
    'Latitude',
    'Longitude',
]
ENGINEERED = ['rooms_per_household', 'bedrooms_per_room', 'population_per_household']
SAMPLE = [5, 30, 6, 1, 900, 2.5, 37, -122]
N_FEATURES = len(FEATURES)
FP32_MAX = float.fromhex('0x1.fffffep+127')


def f32(value):
    if type(value) not in (int, float):
        raise ValueError('FP32 requires numeric values')
    try:
        result = struct.unpack('<f', struct.pack('<f', value))[0]
    except (OverflowError, struct.error):
        raise ValueError('FP32 value out of range') from None
    if not math.isfinite(result):
        raise ValueError('FP32 value must be finite')
    return result


def computed_f32(value):
    """Saturate computed values only. Input validation stays strict."""
    if abs(value) > FP32_MAX:
        return math.copysign(FP32_MAX, value)
    return f32(value)


def verified_bytes(path: Path):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != CHECKSUMS[path.name]:
        raise ValueError(f'Checksum mismatch for {path.name}')
    return data


class Model:
    def __init__(self, path: Path):
        cfg = json.loads(verified_bytes(path / 'config.json'))
        if cfg['raw_features'] != FEATURES or cfg['features'] != FEATURES + ENGINEERED:
            raise ValueError('Feature order mismatch')
        self.unit = cfg['target_unit_usd']
        scaler = json.loads(verified_bytes(path / 'scaler.json'))
        self.mean, self.scale = scaler['mean'], scaler['scale']
        tensors = dict(deserialize(verified_bytes(path / 'model.safetensors')))

        def read(name, shape):
            t = tensors.pop(name)
            if t['dtype'] != 'F32' or t['shape'] != shape:
                raise ValueError(f'Invalid tensor {name}')
            return list(struct.iter_unpack(f'<{shape[-1]}f', t['data']))

        # In eval mode, dropout is disabled. Linear layers have indices 0, 3, 6, 9.
        widths = [cfg['in_features'], *cfg['hidden_units'], 1]
        self.layers = []
        for i, (n_in, n_out) in enumerate(pairwise(widths)):
            weights = read(f'net.{3 * i}.weight', [n_out, n_in])
            bias = read(f'net.{3 * i}.bias', [n_out])[0]
            self.layers.append(list(zip(weights, bias, strict=True)))
        if tensors:
            raise ValueError('Unexpected tensors')

    def predict_one(self, row):
        # A nonpositive room count is outside the training domain. Use the
        # training mean so the derived ratio is defined for these inputs.
        if row[2] <= 0:
            row = list(row)
            row[2] = self.mean[2]
        features = [*row, row[2], row[3] / row[2], row[5]]
        x = [
            computed_f32((v - m) / s)
            for v, m, s in zip(features, self.mean, self.scale, strict=True)
        ]
        # ReLU on the hidden layers and a zero floor on the final price.
        for layer in self.layers:
            x = [max(0.0, math.sumprod(w, x) + b) for w, b in layer]
        return computed_f32(x[0] * self.unit)

    def predict(self, rows):
        return [self.predict_one(row) for row in rows]
