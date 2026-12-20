"""Optional independent check, run outside the image via python -m tests.compare_pytorch."""

import hashlib
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import torch
from safetensors.torch import load_file
from torch.nn.functional import linear

from app.model import Model

# Same 1990 census data as sklearn, in the original counts format.
URL = 'https://storage.googleapis.com/tensorflow/tf-keras-datasets/california_housing.npz'
SHA256 = '1a2e3a52e0398de6463aebe6f4a8da34fb21fbb6b934cf88c3425e766f2a1a6f'


def data():
    with urlopen(URL, timeout=60) as response:
        raw = response.read(2_000_000)
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError('Dataset checksum mismatch')
    with np.load(BytesIO(raw), allow_pickle=False) as archive:
        counts = archive['x'].astype(np.float64)
        prices = archive['y'].astype(np.float64)
    # Restore the original decimal precision before computing averages.
    counts[:, :2] = counts[:, :2].round(2)
    counts[:, 7] = counts[:, 7].round(4)
    x = counts[:, [7, 2, 3, 4, 5, 6, 1, 0]]
    x[:, 2:4] /= counts[:, 6:7]
    x[:, 5] = counts[:, 5] / counts[:, 6]
    return x, prices


def engineer(x):
    return np.column_stack((x, x[:, 2], x[:, 3] / x[:, 2], x[:, 5]))


def main():
    x, y = data()
    # Reproduce the two train_test_split calls with random_state=42.
    order = np.random.RandomState(42).permutation(len(x))
    test, rest = order[:4128], order[4128:]
    train = np.random.RandomState(42).permutation(rest)[2477:]
    fit = engineer(x[train])
    mean, scale = fit.mean(axis=0), fit.std(axis=0)
    model = Model(Path('artifacts'))
    np.testing.assert_allclose(mean, model.mean, rtol=1e-12)
    np.testing.assert_allclose(scale, model.scale, rtol=1e-12)
    rows = x[test].astype(np.float32).astype(np.float64)
    tensor = torch.tensor((engineer(rows) - mean) / scale, dtype=torch.float32)
    weights = load_file('artifacts/model.safetensors')
    torch.set_num_threads(1)
    for i in (0, 3, 6, 9):
        tensor = linear(tensor, weights[f'net.{i}.weight'], weights[f'net.{i}.bias']).relu()
    reference = tensor[:, 0].numpy() * 100_000
    actual = np.asarray(model.predict(rows.tolist()))
    np.testing.assert_allclose(actual, reference, rtol=0, atol=0.5)
    error = actual - y[test]
    r2 = 1 - np.sum(error**2) / np.sum((y[test] - y[test].mean()) ** 2)
    print(f'N={len(test)}, max difference from PyTorch: {abs(actual - reference).max():.4f} USD')
    print(
        f'R2={r2:.5f}, MAE={abs(error).mean():.2f} USD, RMSE={np.sqrt(np.mean(error**2)):.2f} USD'
    )


if __name__ == '__main__':
    main()
