"""Fetch the pinned HF files at build time. The running image works offline."""
import shutil
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.model import REPO, REVISION, SAMPLE, Model, verified_bytes

base = f'https://huggingface.co/{REPO}/resolve/{REVISION}/'
path = ROOT / 'artifacts'
path.mkdir(exist_ok=True)
for name in ('model.safetensors', 'config.json'):
    target = path / name
    for attempt in range(3):
        try:
            with urlopen(base + name, timeout=60) as response:
                target.write_bytes(response.read(1024 * 1024))
            verified_bytes(target)
            break
        except (URLError, TimeoutError, ValueError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

# Numerical export of the original StandardScaler, no pickle loading at runtime.
shutil.copyfile(ROOT / 'app/scaler.json', path / 'scaler.json')
value = Model(path).predict([SAMPLE])[0]
if abs(value - 330648.84) > 0.5:
    raise ValueError(f'Unexpected MLP prediction: {value}')
print('Verified HF MLP:', REVISION, value)
