"""Local, immutable design records for PIP-58."""
import csv, datetime, hashlib, json, sys
from pathlib import Path

HOME = Path(__file__).resolve().parent
LAB = HOME.parents[1]
PRIOR = LAB/'teams/extension_transfer/results'
PRIMARY = {
    'sectors/next.csv':'e70e69dbfbe88ad9e5f2142d7322f0752c7db923874c715c5e954e0b85e294cf',
    'sectors/upper.csv':'e22d9e6722899ce023bd8bd2a8d59abac930d5c4751aa5ea90410e60ced6278e',
    'teams/extension_transfer/results/receipt.json':'b4d6990b187dbd8d32ee034c0359a4a829ca148d4d07ad39780642aecb04c88c',
    'teams/extension_transfer/Protocol.md':'936fb90e708ffdca2646e202927617d74a5b02454d09709f266b7455eddfd9b1',
    'teams/extension_transfer/transfer.py':'9e627f4aac37d0d0bf61a2984421c2b228ca75f91323edb1a27fa18a4e108036',
    'teams/hold_extension/score.py':'66088f9391817a5b04ddb1bf1a35b7ea8a66c0e77cedc60bfa959d020e680868',
    'teams/refund_test/README.md':'e8a8df58e4334a527e9322904d4cb7365fd85dbd5bf3f512046e0bed6f540046',
    'teams/fee_tests/README.md':'39d94ba0b96e90cfb6a8964b6784b760e750b446073c03d7bcde19b647d197c6',
}
VARIABLE=(0,5,10,20,50)
FLAT=(0,310,1000,3100,6200)
RATES=[(b,f,0) for b in VARIABLE for f in FLAT]+[(20,3100,15)]
BASE={'standard':(20,3100,0),'stress':(50,6200,0),'lower':(10,310,0),'sale15':(20,3100,15)}
GROUPS={'next':'DOGE DOT ICP LINK MATIC TON TRX'.split(),'upper':'ADA AVAX BNB BTC ETH SOL XRP'.split()}
NAMES={g:tuple(k+'USDT' for k in items) for g,items in GROUPS.items()}
PERIODS={'full':('2024-02','2026-12'),'early':('2024-02','2025-07'),'late':('2025-07','2026-12')}
SETUP={'existing':0,'new':46242}

def check(condition,message):
    if not condition: raise ValueError(message)

def when():
    return datetime.datetime.now(datetime.UTC).isoformat()

def canonical(obj):
    return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()

def sha(blob):
    return hashlib.sha256(blob).hexdigest()

def signature(path):
    check(path==path.resolve() and path.is_file() and path.is_relative_to(LAB),'source '+str(path))
    with path.open('rb') as src:
        return hashlib.file_digest(src,'sha256').hexdigest()

def once(name,blob):
    path=HOME/name
    check(path.parent==HOME and path==path.resolve(),'destination')
    if not path.exists():
        with path.open('xb') as dst: dst.write(blob)
    check(signature(path)==sha(blob),'immutable '+name)
    return sha(blob)

def design():
    check(sys.version_info[:2]==(3,12),'Python 3.12')
    for name,h in PRIMARY.items(): check(signature(LAB/name)==h,'identity '+name)
    prior=json.loads((PRIOR/'receipt.json').read_bytes())['sealed']
    check(prior['decision']['both_pass'] is False and not any(prior['decision']['by_group'].values()),'prior failed')
    for group in NAMES:
        name=group+'.csv'
        check(prior['inputs'][name]['sha256']==PRIMARY['sectors/'+name],'same tape')
    for name,data in prior['output'].items():
        check(signature(PRIOR/name)==data['sha256'],'historical output '+name)
    return dict(sources=PRIMARY,prior=prior['output'],protocol=signature(HOME/'Protocol.md'),seal=signature(HOME/'seal.py'),
                rosters=NAMES,periods=PERIODS,rates=RATES,setup=SETUP,original=BASE,seed=8000000,
                fixed_charge_intervals=dict(group='next',bp=VARIABLE[:-1],min=0,max=3100),
                currency='integer microdollars',research_only=True)

def locked(name,payload,create=False):
    path=HOME/name
    if create:
        check(not path.exists(),'sealed '+name)
        return once(name,canonical(dict(utc=when(),sealed=payload)))
    doc=json.loads(path.read_bytes())
    check(canonical(doc['sealed'])==canonical(payload),'seal mismatch '+name)
    return signature(path)

def plan(create=False):
    return locked('Plan.json',design(),create)

def code(create=False):
    return locked('Code.json',dict(plan=plan(),scripts={s:signature(HOME/s) for s in ('replay.py','test_replay.py','audit.py','Synthetic.json')}),create)

if __name__=='__main__':
    choices={'plan':plan,'code':code}
    name,mode=sys.argv[1:]
    check(mode in ('freeze','verify'),'mode')
    print(name,mode,choices[name](mode=='freeze'))
