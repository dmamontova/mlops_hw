from pathlib import Path
from urllib.request import urlopen
import hashlib
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.model import REVISION, WEIGHTS_SHA
base=f'https://huggingface.co/K-B21/regresion-casas-pytorch/resolve/{REVISION}/'
path=Path('artifacts'); path.mkdir(exist_ok=True)
for name in ('model.safetensors','config.json'):
    with urlopen(base+name, timeout=60) as response:
        data=response.read(65537)
    if len(data)>65536:
        raise ValueError('Unexpected artifact size')
    if name.endswith('safetensors') and hashlib.sha256(data).hexdigest()!=WEIGHTS_SHA:
        raise ValueError('HF checksum mismatch')
    (path/name).write_bytes(data)
from app.model import Model
assert abs(Model(path).predict([[80.,1.,0.]])[0]-148.5)<0.2
print('Verified HF model:', REVISION)
