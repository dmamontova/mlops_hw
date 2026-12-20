import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from app.feature_store import get_features
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.model import CHECKSUMS, SAMPLE, Model
from app.protocol import EXTRA, INPUT, OUTPUT, parse

NAME = os.environ.get('MODEL_NAME', 'house-price')
VERSION = os.environ.get('MODEL_VERSION', '1')
MAX_BODY = 2 * 1024 * 1024
log = logging.getLogger('uvicorn.error')


@asynccontextmanager
async def lifespan(app):
    model_path = Path(os.environ.get('MODEL_PATH', os.environ.get('MODEL_DIR', 'artifacts')))
    # The Job may still be populating the volume when the Pod starts.
    for _ in range(100):
        if all((model_path / name).is_file() for name in CHECKSUMS):
            break
        await asyncio.sleep(1)
    app.state.model = Model(model_path)
    app.state.model.predict([SAMPLE])
    yield
    app.state.model = None


app = FastAPI(title='House price OIP V2', version='1.0.0', lifespan=lifespan)


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    return JSONResponse({'error': str(exc.detail)}, status_code=exc.status_code)


@app.get('/v2')
@app.get('/v2/', include_in_schema=False)
def server_metadata():
    return {'name': 'house-price-server', 'version': VERSION, 'extensions': []}


@app.get('/v2/health/live')
def live():
    return {'live': True}


def require_ready():
    if getattr(app.state, 'model', None) is None:
        raise HTTPException(503, 'Model is not ready')


@app.get('/v2/health/ready')
def ready():
    require_ready()
    return {'live': True, 'ready': True}


def check_model(model_name, model_version):
    if model_name != NAME or (model_version is not None and model_version != VERSION):
        raise HTTPException(404, 'Unknown model or version')


@app.get('/v2/models/{model_name}')
@app.get('/v2/models/{model_name}/versions/{model_version}')
def metadata(model_name: str, model_version: str | None = None):
    check_model(model_name, model_version)
    return {
        'name': NAME,
        'versions': [VERSION],
        'platform': 'python_safetensors',
        'inputs': [INPUT],
        'outputs': [OUTPUT],
    }


@app.get('/v2/models/{model_name}/ready')
@app.get('/v2/models/{model_name}/versions/{model_version}/ready')
def model_ready(model_name: str, model_version: str | None = None):
    check_model(model_name, model_version)
    require_ready()
    return {'name': NAME, 'ready': True}


@app.post('/v2/models/{model_name}/infer', openapi_extra=EXTRA)
@app.post('/v2/models/{model_name}/versions/{model_version}/infer', openapi_extra=EXTRA)
async def infer(request: Request, model_name: str, model_version: str | None = None):
    check_model(model_name, model_version)
    require_ready()
    start = time.perf_counter()
    try:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY:
                raise HTTPException(413, 'Request body too large')
            body.extend(chunk)
        payload = json.loads(body)
        rows, rid, wants_output = parse(payload)
        feature_id = payload.get('parameters', {}).get('feature_id')
        if feature_id is not None:
            if not isinstance(feature_id, str) or not feature_id or len(rows) != 1:
                raise ValueError('feature_id requires one row and a non-empty string')
            rows = [await run_in_threadpool(get_features, feature_id)]
        if len(rows) == 1:
            result = app.state.model.predict(rows)
        else:
            result = await run_in_threadpool(app.state.model.predict, rows)
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise HTTPException(400, 'Invalid inference request: ' + str(exc)[:200]) from None
    response = {'model_name': NAME, 'model_version': VERSION, 'outputs': []}
    if rid is not None:
        response['id'] = rid
    if wants_output:
        response['outputs'] = [
            {'name': 'price', 'datatype': 'FP32', 'shape': [len(rows), 1], 'data': result}
        ]
    log.debug(
        'request_id=%s model_version=%s duration_ms=%.3f',
        uuid4().hex,
        VERSION,
        (time.perf_counter() - start) * 1000,
    )
    return response
