import json
import logging
import os
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from itertools import batched, chain
from multiprocessing import get_context
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.model import SAMPLE, Model
from app.protocol import EXTRA, INPUT, OUTPUT, parse

NAME, VERSION = 'house-price', '1'
MAX_BODY = 2 * 1024 * 1024
PARALLEL_BATCH = 2048
WORKERS = 4
log = logging.getLogger('uvicorn.error')


@asynccontextmanager
async def lifespan(app):
    app.state.model = Model(Path(os.environ.get('MODEL_DIR', 'artifacts')))
    app.state.model.predict([SAMPLE])
    # Processes start lazily on the first large batch and are shared across requests.
    with ProcessPoolExecutor(max_workers=WORKERS, mp_context=get_context('spawn')) as pool:
        app.state.pool = pool
        yield
    app.state.model = None


def predict_large(model, pool, rows):
    # Reuse identical predictions only within this request, preserving input order.
    keys = list(map(tuple, rows))
    unique = dict.fromkeys(keys)
    if len(unique) < PARALLEL_BATCH:
        prices = model.predict(unique)
    else:
        size = (len(unique) + WORKERS - 1) // WORKERS
        prices = chain.from_iterable(pool.map(model.predict, batched(unique, size)))
    predictions = dict(zip(unique, prices, strict=True))
    return [predictions[key] for key in keys]


app = FastAPI(title='House price OIP V2', version='1.0.0', lifespan=lifespan)


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    return JSONResponse({'error': str(exc.detail)}, status_code=exc.status_code)


@app.get('/v2')
@app.get('/v2/', include_in_schema=False)
def server_metadata():
    return {'name': 'house-price-server', 'version': '1.0.0', 'extensions': []}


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
        rows, rid, wants_output = parse(json.loads(body))
        if len(rows) == 1:
            result = app.state.model.predict(rows)
        elif len(rows) >= PARALLEL_BATCH:
            result = await run_in_threadpool(predict_large, app.state.model, app.state.pool, rows)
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
