"""Black-box OIP checks; no non-standard test dependencies."""
import json, math, random, sys, urllib.request, urllib.error
BASE=sys.argv[1] if len(sys.argv)>1 else 'http://127.0.0.1:8000'
PATH='/v2/models/house-price'

def req(path, data=None, raw=None):
    body=raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
    request=urllib.request.Request(BASE+path, data=body,headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(request,timeout=10) as r: return r.status,json.load(r)
    except urllib.error.HTTPError as e: return e.code,json.load(e)

def payload(n=1, data=None):
    return {'id':'test-42','inputs':[{'name':'features','datatype':'FP32','shape':[n,3],'data':data if data is not None else [80,1,0]*n}]}

def validate(result,n):
    assert result['model_name']=='house-price' and result['model_version']=='1'
    assert result['id']=='test-42'
    o=result['outputs'][0]; assert o['name']=='price' and o['datatype']=='FP32' and o['shape']==[n,1]
    assert len(o['data'])==n and all(math.isfinite(x) for x in o['data'])
    return o['data']

for p in ('/v2','/v2/health/live','/v2/health/ready',PATH,PATH+'/ready',PATH+'/versions/1',PATH+'/versions/1/ready'):
    assert req(p)[0]==200,p
m=req(PATH)[1]; assert m['inputs']==[{'name':'features','datatype':'FP32','shape':[-1,3]}]
assert m['outputs']==[{'name':'price','datatype':'FP32','shape':[-1,1]}]
status, r=req(PATH+'/infer',payload()); assert status==200
value=validate(r,1)[0]; assert abs(value-148.5)<0.2,value
assert req(PATH+'/versions/1/infer',payload())[1]==r
for p in ('/v2/models/unknown',PATH+'/versions/2',PATH+'/versions/2/ready'):
    assert req(p)[0]==404
for n in (1,2,17,4096):
    a=req(PATH+'/infer',payload(n)); b=req(PATH+'/infer',payload(n,[[80,1,0]]*n)); assert a==b and a[0]==200
    validate(a[1],n)
p=payload(); p.pop('id'); p['outputs']=[{'name':'price'}]; assert req(PATH+'/infer',p)[0]==200
rng=random.Random(42)
for i in range(250):
    n=rng.randint(1,32); data=[rng.uniform(-1e10,1e10) for _ in range(n*3)]
    status,result=req(PATH+'/infer',payload(n,data)); assert status==200,(i,status,result); validate(result,n)
invalid=[{},[],{'inputs':[]},payload(0,[]),payload(2,[1,2,3]),payload(1,[True,2,3]),payload(1,['1',2,3]),payload(1,[float('nan'),2,3]),payload(1,[1e300,2,3]),payload(1,[[1],[2,3]]),payload(4097,[])]
for key,value in [('name','wrong'),('datatype','INT64'),('shape',[1,4]),('shape',[True,3]),('shape',[-1,3]),('shape',[1.0,3])]:
    p=payload(); p['inputs'][0][key]=value; invalid.append(p)
for key,value in [('id',42),('id','\ud800'),('outputs',[{'name':'unknown'}]),('outputs',None),('parameters',{'x':[]})]:
    p=payload();p[key]=value;invalid.append(p)
for p in invalid:
    status,result=req(PATH+'/infer',p); assert status==400 and isinstance(result['error'],str),(p,status,result)
assert req(PATH+'/infer',raw=b'{bad')[0]==400
assert req(PATH+'/infer',raw=b' '* (2*1024*1024+1))[0]==413
assert req(PATH+'/ready')[0]==200
print(f'PASS: health, metadata, versions, reference output, batching, 250 valid randomized inputs, {len(invalid)+2} invalid cases and recovery')
