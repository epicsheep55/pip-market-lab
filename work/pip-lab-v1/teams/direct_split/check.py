"""Operator-invoked replay of a single closed PIP-83 period. No raw record output."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
PROJECT=LAB.parents[1]
VISITS=LAB/'visits'
STUDY=LAB/'direct_gate'
RUNTIME=PROJECT/'outputs/crypto_consensus/runtime'
FILES={RUNTIME/'mainnet'/name for name in ('decisions.jsonl','decisions.1.jsonl','decisions.2.jsonl','decisions.3.jsonl')}
PIN='c1d8e88a9f720f74f808d4c61d7855f523bc221b286ec805f31e6e9fdbcd0b0a'
PUBLIC='44630ae1539bac431bf395dc45a9111ef59cdc0df5d055e88014216af891814d'
PARSER='537036f5ae567d443d16b5be98d037c5eeacdf67d9f7cfe86ab04aa96de4557d'
METHODS='42977f943f97585b44521957d9d50aa62199b4094cf00d66991483e0151ba828'
QUOTES='a6d4e67b2d62987aa88696da6a072bc1207c17c257de3e40b362172de5b65563'
sys.path.insert(0,str(HERE))
import logic as m


def guard(event,args):
    if event in ('socket.connect','socket.getaddrinfo','urllib.Request','subprocess.Popen'):
        raise PermissionError()
    if event=='open' and type(args[0]) is str:
        path=Path(args[0]).resolve()
        if path.is_relative_to(RUNTIME) and path not in FILES:
            raise PermissionError()
        if args[2] & (os.O_CREAT|os.O_APPEND|os.O_RDWR|os.O_WRONLY|os.O_TRUNC) and path.parent!=HERE:
            raise PermissionError()


def initialize():
    m.demand(sys.version_info[:2]==(3,12) and __debug__ and sys.dont_write_bytecode
             and sys.flags.isolated and sys.flags.no_site,'interpreter')
    sys.addaudithook(guard)


def file(p):
    m.demand(p==p.resolve() and p.is_file() and 0<p.stat().st_size<=2_000_000,'local input')
    return p.read_bytes()


def read(p,expected):
    raw=file(p)
    m.demand(m.digest(raw)==expected,'digest')
    def unique(pairs):
        d=dict(pairs)
        m.demand(len(d)==len(pairs),'duplicate field')
        return d
    return json.loads(raw,object_pairs_hook=unique)


def load_module(path,pin):
    code=file(path)
    m.demand(m.digest(code)==pin,'reader')
    module=importlib.util.module_from_spec(importlib.util.spec_from_file_location('fixed_'+path.stem,path))
    exec(compile(code,str(path),'exec'),module.__dict__)
    return module


def load_reader():
    reader=load_module(VISITS/'review.py',PARSER)
    m.demand(reader.STATE==RUNTIME/'mainnet' and tuple(reader.INTERVALS)==m.INTERVALS,'reader path')
    m.demand(tuple(reader.NAMES)==m.ROLES and reader.MINIMUM==m.MANDATORY and
             set(reader.VETOES)==m.RISK and set(reader.WAIT)==m.WAIT and reader.VERSION==m.VERSION,'roster')
    return reader


def sources():
    original=read(VISITS/'Design.json',PUBLIC)['plan']
    m.equal([list(x) for x in m.INTERVALS],original['intervals'])
    study=read(STUDY/'Design.json',PIN)['design']
    m.demand(study['parent']==METHODS,'plan')
    screen=read(LAB/'screen_size/Design.json',METHODS)['method']
    for directory,files in ((VISITS,original['sources']),(STUDY,study['files']),
                            (LAB/'screen_size',screen['files'])):
        for name,digest in files.items():
            m.demand(m.digest(file(directory/name))==digest,'source changed')
    m.demand(m.digest(file(LAB/'quote_lots/quantities.py'))==QUOTES,'quote rules')
    read(LAB/'quote_lots/Design.json',screen['quote_methods'])
    return dict(operator=PIN,public_parser=PARSER,public_design=PUBLIC,public_methods=METHODS,
                quote_rules=QUOTES,public_definitions=screen['public_definitions'],
                scripts={k:m.digest(file(HERE/k)) for k in ('check.py','logic.py','synthetic.py')})


def labels(pin):
    # Static, pinned public constants only. Do not import any application package.
    definitions=file(PROJECT/'outputs/crypto_consensus/live/tokens.py')
    m.demand(m.digest(definitions)==pin,'denomination definitions')
    values={}
    for statement in ast.parse(definitions).body:
        if isinstance(statement,ast.Assign) and len(statement.targets)==1:
            key=getattr(statement.targets[0],'id',None)
            if key in ('USDC','WSOL'):
                text=ast.literal_eval(statement.value)
                m.demand(key not in values and type(text) is str and 32<=len(text)<=44,'label')
                values[key]=text
    m.demand(len(set(values.values()))==2,'labels')
    return {values['USDC']:'direct',values['WSOL']:'wrapped'}


def store(filename,data):
    path=HERE/filename
    raw=(json.dumps(data,indent=2,sort_keys=True)+'\n').encode('ascii')
    m.demand(path.parent==HERE and path.resolve()==path,'local output')
    if not path.exists():
        with path.open('xb') as handle:
            handle.write(raw)
    m.demand(file(path)==raw,'preserved receipt')
    return m.digest(raw)


def release(index,public_pin,operator_pin):
    m.demand(type(index) is int and 0<=index<5,'period')
    m.demand(time.time()>=m.INTERVALS[index][1]+25,'closed period')
    for digest in (public_pin,operator_pin):
        m.demand(type(digest) is str and re.fullmatch('[0-9a-f]{64}',digest),'argument')
    public=read(VISITS/f'window-{index}.json',public_pin)
    result=read(STUDY/f'Split-{index}.json',operator_pin)
    m.demand(public['pin']==PUBLIC and (public['summary']['start'],public['summary']['end'])==m.INTERVALS[index],
             'public window')
    m.demand(result['pin']==PIN and result['source']==public_pin and result['index']==index,'split source')
    return public,result


def run(index,pub,op):
    code=sources()
    proof=HERE/'Synthetic.json'
    preflight=m.digest(file(proof))
    m.equal(code,read(proof,preflight)['sources'])
    public,operator=release(index,pub,op)
    assets=labels(code['public_definitions'])
    reader=load_reader()
    decode=reader.parse
    def decorate(raw):
        item=decode(raw)
        item['category']=m.category(item['pool'],assets)
        item['bound']=m.bound(raw,item['category'])
        return item
    reader.parse=decorate
    try:
        rows,bad=reader.source(*m.INTERVALS[index])
    finally:
        reader.parse=decode
    full,groups,extra=m.aggregate(rows,bad,index)
    del rows,bad
    # Refuse to emit even a partial split on any historical mismatch.
    public_fields=m.equal(dict(pin=PUBLIC,summary=full),public)
    split_fields=m.equal(dict(index=index,source=pub,pin=PIN,groups=groups),operator)
    m.equal(code,sources())
    m.demand(m.digest(file(proof))==preflight,'preflight changed')
    release(index,pub,op)
    data=dict(index=index,operator=op,source=pub,operator_design=PIN,synthetic=preflight,
              checked_public_fields=public_fields,checked_split_fields=split_fields,
              groups=groups,diagnostics=extra)
    return store(f'Check-{index}.json',data)


if __name__=='__main__':
    try:
        initialize()
        m.demand(len(sys.argv)==4 and sys.argv[1] in ('0','1','2','3','4'),'arguments')
        print('matched',sys.argv[1],run(int(sys.argv[1]),sys.argv[2],sys.argv[3]))
    except Exception as exc:
        # Never echo runtime records, exception strings, paths or identifying values.
        fixed={'digest','source changed','reader','reader path','roster','closed period','public window',
               'split source','preflight changed','field type','field value','fields','arguments','interpreter',
               'preserved receipt','local input','denomination definitions'}
        reason=str(exc) if type(exc) is ValueError and str(exc) in fixed else 'source or consistency check'
        print('unavailable',reason)
        raise SystemExit(1)
