import asyncio
import json
import logging
import math
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.model import Model, f32
from app.feature_store import get_features

NAME = os.environ.get('MODEL_NAME', 'house-price')
VERSION = os.environ.get('MODEL_VERSION', '1')
MAX_BATCH, MAX_BODY = 4096, 2 * 1024 * 1024
INPUT = {'name':'features','datatype':'FP32','shape':[-1,3]}
OUTPUT = {'name':'price','datatype':'FP32','shape':[-1,1]}
log = logging.getLogger('uvicorn.error')

@asynccontextmanager
async def lifespan(app):
    model_path = Path(os.environ.get('MODEL_PATH', os.environ.get('MODEL_DIR', 'artifacts')))
    # The Job may still be populating the volume when the Pod starts.
    for _ in range(100):
        if all((model_path / name).is_file() for name in ('config.json', 'model.safetensors')):
            break
        await asyncio.sleep(1)
    app.state.model = Model(model_path)
    app.state.model.predict([[80.,1.,0.]])
    yield
    app.state.model = None

app = FastAPI(title='House price OIP V2', version='1.0.0', lifespan=lifespan)

@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    return JSONResponse({'error':str(exc.detail)}, status_code=exc.status_code)

@app.get('/v2')
@app.get('/v2/', include_in_schema=False)
def server_metadata():
    return {'name':'house-price-server','version':VERSION,'extensions':[]}

@app.get('/v2/health/live')
def live():
    return {'live':True}

def require_ready():
    if getattr(app.state,'model',None) is None:
        raise HTTPException(503,'Model is not ready')

@app.get('/v2/health/ready')
def ready():
    require_ready()
    return {'live':True,'ready':True}

def check_model(model_name, model_version):
    if model_name != NAME or (model_version is not None and model_version != VERSION):
        raise HTTPException(404,'Unknown model or version')

@app.get('/v2/models/{model_name}')
@app.get('/v2/models/{model_name}/versions/{model_version}')
def metadata(model_name: str, model_version: str | None = None):
    check_model(model_name,model_version)
    return {'name':NAME,'versions':[VERSION],'platform':'python_safetensors','inputs':[INPUT],'outputs':[OUTPUT]}

@app.get('/v2/models/{model_name}/ready')
@app.get('/v2/models/{model_name}/versions/{model_version}/ready')
def model_ready(model_name: str, model_version: str | None = None):
    check_model(model_name,model_version)
    require_ready()
    return {'name':NAME,'ready':True}

def parameters(obj):
    if 'parameters' in obj:
        p = obj['parameters']
        if not isinstance(p,dict) or any(type(v) not in (str,int,float,bool) or (type(v) is float and not math.isfinite(v)) for v in p.values()):
            raise ValueError('Invalid parameters')

def parse(payload):
    if not isinstance(payload,dict):
        raise ValueError('Expected JSON object')
    if 'id' in payload and type(payload['id']) is not str:
        raise ValueError('id must be a string')
    if "id" in payload:
        payload["id"].encode("utf-8")
    parameters(payload)
    inputs = payload.get('inputs')
    if not isinstance(inputs,list) or len(inputs) != 1 or not isinstance(inputs[0],dict):
        raise ValueError('Exactly one input tensor is required')
    x = inputs[0]
    parameters(x)
    if x.get('name') != INPUT['name'] or x.get('datatype') != 'FP32':
        raise ValueError('Expected features of type FP32')
    shape = x.get('shape')
    if not isinstance(shape,list) or len(shape)!=2 or any(type(i) is not int for i in shape) or shape[1]!=3 or not 1<=shape[0]<=MAX_BATCH:
        raise ValueError('Expected shape [N,3], 1 <= N <= 4096')
    n = shape[0]
    data = x.get('data')
    if not isinstance(data,list):
        raise ValueError('data must be an array')
    if len(data)==n and all(isinstance(row,list) and len(row)==3 for row in data):
        rows = [[f32(v) for v in row] for row in data]
    elif len(data)==3*n:
        flat = [f32(v) for v in data]
        rows = [flat[i:i+3] for i in range(0,len(flat),3)]
    else:
        raise ValueError('data does not match shape')
    requested = payload.get('outputs', [{'name':'price'}])
    if not isinstance(requested,list) or len(requested)>1:
        raise ValueError('Invalid outputs')
    for out in requested:
        if not isinstance(out,dict) or out.get('name')!='price':
            raise ValueError('Unknown output')
        parameters(out)
    return rows, payload.get('id'), bool(requested)

REQUEST_SCHEMA = {'type':'object','required':['inputs'],'properties':{'id':{'type':'string'},'parameters':{'type':'object'},'inputs':{'type':'array','items':{'type':'object','required':['name','datatype','shape','data'],'properties':{'name':{'type':'string'},'datatype':{'type':'string'},'shape':{'type':'array','items':{'type':'integer'}},'data':{'type':'array','items':{}}}}},'outputs':{'type':'array','items':{'type':'object','required':['name'],'properties':{'name':{'type':'string'}}}}}}
EXTRA = {'requestBody':{'required':True,'content':{'application/json':{'schema':REQUEST_SCHEMA}}}}

@app.post('/v2/models/{model_name}/infer',openapi_extra=EXTRA)
@app.post('/v2/models/{model_name}/versions/{model_version}/infer',openapi_extra=EXTRA)
async def infer(request: Request, model_name: str, model_version: str | None = None):
    check_model(model_name,model_version)
    require_ready()
    start=time.perf_counter()
    try:
        body=bytearray()
        async for chunk in request.stream():
            if len(body)+len(chunk)>MAX_BODY:
                raise HTTPException(413,'Request body too large')
            body.extend(chunk)
        payload = json.loads(body)
        rows, rid, wants_output = parse(payload)
        feature_id = payload.get('parameters', {}).get('feature_id')
        if feature_id is not None:
            if not isinstance(feature_id, str) or not feature_id or len(rows) != 1:
                raise ValueError('feature_id requires one row and a non-empty string')
            from starlette.concurrency import run_in_threadpool
            rows = [await run_in_threadpool(get_features, feature_id)]
        result=app.state.model.predict(rows)
    except (ValueError,TypeError,OverflowError,RecursionError) as exc:
        raise HTTPException(400,'Invalid inference request: '+str(exc)[:200]) from None
    response={'model_name':NAME,'model_version':VERSION,'outputs':[]}
    if rid is not None:
        response['id']=rid
    if wants_output:
        response['outputs']=[{'name':'price','datatype':'FP32','shape':[len(rows),1],'data':result}]
    log.debug('request_id=%s model_version=%s duration_ms=%.3f',uuid4().hex, VERSION,(time.perf_counter()-start)*1000)
    return response
