"""Isolate the operator's pre-release transport paragraph. No price read or calculation."""
from pathlib import Path
from datetime import datetime, UTC
import hashlib, sys, json
sys.path.insert(0,str(Path(__file__).resolve().parent))
import replica as original
from replica import HOME, ARCHIVE, digest, save

before=HOME/'Frozen.json'
assert digest(before)=='a9be8aff30a4e161a257ffa6c2b062c6545568e508db89c52891de30f210bede'
old=json.loads(before.read_bytes())
new=original.seal_inputs()
assert old['python']==new['python']
key='../../../venue_public/Plan.md'
assert old['sha256'].keys()==new['sha256'].keys()
assert [k for k in old['sha256'] if old['sha256'][k]!=new['sha256'][k]]==[key]
assert new['sha256'][key]=='70b19de9599b604a1545f94c5962b6402a5fa94241a33cdfbff4e056871516fd'
paragraph=b'Before collection the independent reader requested two clarifications. Each decimal has at most 72 characters including at most three exponent digits. Use a single exact Content-Length where provided, reject conflicting transfer encoding and stop on a partial response. For an oversized body record the length and digest of the bounded prefix only.\n\n'
raw=(ARCHIVE/'Plan.md').read_bytes()
assert raw.count(paragraph)==1
recovered=hashlib.sha256(raw.replace(paragraph,b'')).hexdigest()
assert recovered==old['sha256'][key]
transport=save('Transport.json',new)
bound=json.loads((HOME/'CrosscheckSeal.json').read_bytes())
assert all(digest(HOME/name)==hash_ for name,hash_ in bound['sha256'].items())
variants={}
for name in ['replica','accounting']:
    code=(HOME/(name+'.py')).read_bytes()
    assert code.count(b'Frozen.json')=={'replica':3,'accounting':2}[name]
    updated=code.replace(b'Frozen.json',b'Transport.json')
    target=HOME/(name+'_transport.py')
    if not target.exists():
        with target.open('xb') as f:
            f.write(updated)
    assert updated==target.read_bytes()
    assert updated.replace(b'Transport.json',b'Frozen.json')==code
    variants[target.name]=digest(target)
summary=dict(first_proof=digest(HOME/'transport.py'),file=key,old=digest(before),transport=transport,
             previous=old['sha256'][key],current=new['sha256'][key],recovered=recovered,
             removed=paragraph.decode('ascii'),loader=digest(Path(__file__)),
             checks=digest(HOME/'CrosscheckSeal.json'),variants=variants,
             change='Only Frozen.json references become Transport.json. The first proof script stopped before generating variants because it missed one seal command. All computation unchanged.')
print('Transport',transport,'Proof',save('TransportProof.json',summary))

