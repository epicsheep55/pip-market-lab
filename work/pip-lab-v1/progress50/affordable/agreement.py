"""Reconcile an independently prepared tenured history without reranking anything."""
from pathlib import Path
import csv,io,hashlib,json,sys
from decimal import Decimal as D
assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
HERE=Path(__file__).resolve().parent
OTHER=HERE.parent/'evidence/round5/calculator'
FIRST='f0ffdf0e2d7e151d825bd5eb7fe0de97df06bfff8a0a72e99eb18d6aa7da5bc1'
KEYS='period strategy micro'.split()
AMOUNTS='sales cash no_best no_asset drawdown positive stops passive usual missing unresolved'.split()
DATES='decision symbol entry exit reason'.split()
VALUES='units buy sell debit credit net settled'.split()
def raw(p):
    assert p.is_file() and p.resolve()==p and p.is_relative_to(HERE.parent)
    return p.read_bytes()
def sha(p):return hashlib.sha256(raw(p)).hexdigest()
def read(p):
    f=csv.DictReader(io.StringIO(raw(p).decode('utf-8-sig')),strict=True)
    assert len(set(f.fieldnames))==len(f.fieldnames)
    for r in f:
        assert None not in r and None not in r.values()
        key=tuple(r[x]for x in KEYS)
        assert key[0] in ('early','later','recent') and key[1]in ('usual','rotate','size','both') and key[2] in ('0','200','310','3100')
        yield key,r
def total(p):
    result={}
    for k,row in read(p):
        assert k not in result
        result[k]=tuple(D(row[n])for n in AMOUNTS)
        assert all(x.is_finite()for x in result[k]) and result[k][-2:]==(0,0)
    assert len(result)==48
    return result
def check(p,totals):
    cash={k:D(8)for k in totals}
    count={k:0 for k in totals}
    last={}
    result={}
    for k,r in read(p):
        row=tuple(r[n]for n in DATES)+tuple(D(r[n])for n in VALUES)
        assert (k,row[0]) not in result and row[0]<row[2]<=row[3]
        assert row[4] in ('time','stop') and row[5]>0 and row[6]>0 and row[7]>0
        assert row[6]*row[5]>=D('.42') and row[8]<=min(D('.62'),cash[k]/10)
        assert row[9]-row[8]==row[10] and cash[k]+row[10]==row[11]
        if k in last:
            assert last[k][3]<row[0]
            if k[1]in ('rotate','both'):assert last[k][1]!=row[1]
        last[k]=row
        result[k,row[0]]=row
        cash[k]=row[11]
        count[k]+=1
    assert all(totals[k][:2]==(count[k],cash[k]) for k in totals)
    return result
def compare(mode,acct,sale):
    assert mode in ('save','verify') and sha(HERE/'Receipt.json')==FIRST
    source=json.loads(raw(HERE/'Receipt.json'))['files']
    independent={'Accounts.csv':acct,'Sales.csv':sale}
    for path,dig in ((HERE,source),(OTHER,independent)):
        for n,h in dig.items():assert sha(path/n)==h,n
    a,b=[total(folder/'Accounts.csv')for folder in (HERE,OTHER)]
    assert a==b,[(k,a[k],b[k]) for k in a if a[k]!=b[k]][:1]
    c,d=[check(folder/'Sales.csv',a)for folder in (HERE,OTHER)]
    assert c==d,[(k,c[k],d.get(k))for k in c if c[k]!=d.get(k)][:1]
    out=dict(receipt=FIRST,second=independent,verifier=sha(HERE/'agreement.py'),
             accounts=len(a),account_fields=AMOUNTS,numbers=len(a)*len(AMOUNTS),sales=len(c),
             sale_fields=DATES+VALUES,trade_fields_checked=len(c)*len(DATES+VALUES),match=True)
    path=HERE/'Agreement.json'
    blob=(json.dumps(out,indent=2,sort_keys=True)+'\n').encode()
    if mode=='save':
        with path.open('xb')as f:f.write(blob)
    assert raw(path)==blob
    print(sha(path),len(a),len(c),out['trade_fields_checked'],out['numbers'])
if __name__=='__main__':compare(*sys.argv[1:])
