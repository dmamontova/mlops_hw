"""Inference for the original HF linear layer and its preprocessing."""
import hashlib
import json
import math
import struct
from pathlib import Path
from safetensors import deserialize

REVISION = '9ffd8b983e4c871d9fea6f91068b5f3dda5c0d63'
WEIGHTS_SHA = '4f87d90c7f81d67c5ce4da4e585bad567d702ff36ebffe9e3e8747fb0f9e93ea'
FEATURES = ['m2', 'balcon', 'ascensor']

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

class Model:
    def __init__(self, path: Path, expected_sha=WEIGHTS_SHA):
        raw = (path / 'model.safetensors').read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected_sha:
            raise ValueError('Model checksum mismatch')
        cfg = json.loads((path / 'config.json').read_text())
        if cfg['entradas'] != FEATURES:
            raise ValueError('Feature order mismatch')
        self.mean = tuple(map(f32, cfg['normalizacion']['media']))
        self.std = tuple(map(f32, cfg['normalizacion']['desvio']))
        if len(self.mean) != 3 or len(self.std) != 3 or min(self.std) <= 0:
            raise ValueError('Invalid normalization')
        tensors = dict(deserialize(raw))
        def read(name, shape):
            t = tensors[name]
            if t['dtype'] != 'F32' or t['shape'] != shape:
                raise ValueError('Invalid tensor metadata')
            return tuple(map(f32, struct.unpack('<' + 'f' * math.prod(shape), t['data'])))
        self.weights = read('lineal.weight', [1,3])
        self.bias = read('lineal.bias', [1])[0]
        if set(tensors) != {'lineal.weight','lineal.bias'}:
            raise ValueError('Unexpected model tensors')

    def predict(self, rows):
        # Double precision intermediates prevent avoidable overflow;
        # input/output use the advertised FP32 representation.
        return [f32(self.bias + math.fsum(w * ((x-m)/s) for x,m,s,w in zip(row,self.mean,self.std,self.weights))) for row in rows]
