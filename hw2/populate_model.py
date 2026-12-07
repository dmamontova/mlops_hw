"""Populate the shared PVC once from the verified HF artifact in the image."""
import os
import shutil
import tempfile
from pathlib import Path
from app.model import Model

source = Path('/app/artifacts')
target = Path(os.environ['MODEL_PATH'])
target.mkdir(parents=True, exist_ok=True)
Model(source)
try:
    Model(target)
    print('Model already present and verified')
except (OSError, ValueError, KeyError):
    with tempfile.TemporaryDirectory(dir=target) as temp:
        stage = Path(temp)
        for name in ('config.json', 'model.safetensors'):
            shutil.copyfile(source / name, stage / name)
            (stage / name).chmod(0o644)
        Model(stage)
        for name in ('config.json', 'model.safetensors'):
            os.replace(stage / name, target / name)
    print('Original HF artifacts copied to PVC')
Model(target)
