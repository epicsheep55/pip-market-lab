"""Frozen local study references, plan, engine and synthetic tests."""
from datetime import UTC, datetime
from pathlib import Path
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ORIG = {
    'teams/hold_extension/Protocol.md':'8594bcdec1a1d81c14a986eee84cb7df714287f902225e67ff0012a35efdb3d3',
    'teams/hold_extension/freeze.py':'3d1d0beb3bd0001f55541a76798aa6fb3d235be53f25f54d300d3866c9f3b16c',
    'teams/hold_extension/score.py':'66088f9391817a5b04ddb1bf1a35b7ea8a66c0e77cedc60bfa959d020e680868',
    'teams/extension_transfer/seal.py':'052a211d3557132f0baeb270c72639dfa3ebd64e6de1974ffb00e5dddecd7cdb',
    'teams/extension_transfer/transfer.py':'9e627f4aac37d0d0bf61a2984421c2b228ca75f91323edb1a27fa18a4e108036',
    'teams/extension_transfer/source_check.json':'c6ff540ca2641f9d4311801f64e13caeb5bd950c451a1e9bdf1e2fb0634ac549',
    'inputs/solana.bin':'f9250fff7464c3782bda5779837faffec95f7ffd750133ef550cff1461a4c6cd',
    'inputs/solana.json':'e5ee0a9524cb263600c9584324fe5a3b4f84133a5fd9482ec6382f24e40638ef',
    'inputs/solana.jsonl':'2200d05e3294855faa17a9c3b76609d588bbe0323b9e5f35fdc18e2558a239cd',
    'sectors/next.csv':'e70e69dbfbe88ad9e5f2142d7322f0752c7db923874c715c5e954e0b85e294cf',
    'sectors/upper.csv':'e22d9e6722899ce023bd8bd2a8d59abac930d5c4751aa5ea90410e60ced6278e',
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def stamp():
    return datetime.now(UTC).isoformat()


def record(path, data, create=False):
    if create and not path.exists():
        with path.open('x',encoding='ascii',newline='\n') as f:
            json.dump(dict(utc=stamp(),sealed=data),f,indent=2,sort_keys=True)
            f.write('\n')
    require(json.loads(path.read_bytes())['sealed']==data, 'receipt '+path.name)
    return sha(path)


def files():
    return {s:sha(HERE/s) for s in ('portfolio.py','preflight.py')}


def seal(stage=None):
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'Python 3.12 -B')
    for name,value in ORIG.items():
        require(sha(LAB/name)==value, 'published source '+name)
    plan = record(HERE/'plan.json',dict(sources=ORIG,design=sha(HERE/'Protocol.md'),
                  freeze=sha(HERE/'freeze59.py')),stage=='plan')
    if stage=='plan':
        return plan
    checks = json.loads((HERE/'synthetic.json').read_bytes())['sealed']
    require(checks['code']==files() and checks['passed']>=15,'synthetic checks')
    return record(HERE/'code.json',dict(plan=plan,code=files(),synthetic=sha(HERE/'synthetic.json')),
                  stage=='code')


if __name__=='__main__':
    require(sys.argv[1:] in ([],['plan'],['code']),'freeze59.py [plan|code]')
    print(seal(sys.argv[1] if len(sys.argv)>1 else None))
