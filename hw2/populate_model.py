"""Populate the shared PVC once from the verified HF artifact in the image."""

import os
import shutil
import tempfile
from pathlib import Path

from app.model import CHECKSUMS, Model

source = Path(__file__).resolve().parent / 'artifacts'
target = Path(os.environ['MODEL_PATH'])
target.mkdir(parents=True, exist_ok=True)
Model(source)
try:
    Model(target)
    print('Model already present and verified')
except (OSError, ValueError, KeyError):
    with tempfile.TemporaryDirectory(dir=target) as temp:
        stage = Path(temp)
        for name in CHECKSUMS:
            shutil.copyfile(source / name, stage / name)
            (stage / name).chmod(0o644)
        Model(stage)
        for name in CHECKSUMS:
            os.replace(stage / name, target / name)
    print('Original HF artifacts copied to PVC')
Model(target)
