import hashlib,json,csv,sys
from pathlib import Path
from decimal import Decimal as D
assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)
here=Path(__file__).resolve().parent
peer=here.parent/'evidence/calculator/rerank'
def sha(f):
    assert f.resolve()==f and f.is_file()
    return hashlib.sha256(f.read_bytes()).hexdigest()
def gather(p):
    rows=list(csv.DictReader((p/'Accounts.csv').read_text('utf-8-sig').splitlines()))
    d={tuple(row[k]for k in ['period','omitted','rule','micro']):row for row in rows}
    assert len(rows)==len(d)==84
    return d
own=json.loads((here/'Receipt.json').read_bytes())
ref=json.loads((peer/'Checks.json').read_bytes())
assert sha(here/'Receipt.json')=='b6c5d7dd72ed057a6ca3e0969885be7db2c065b8831b7b8d4d836db4af57b2aa'
assert sha(here/'Accounts.csv')==own['accounts']
assert sha(peer/'Accounts.csv')==ref['account_sha256']=='eb245e61305f6473017b56d9aa7525ae9dfb8d5145a5eccfae9831d899a4174d'
assert sha(peer/'rerank.py')==ref['code_sha256']
a,b=gather(here),gather(peer)
assert a.keys()==b.keys()
n=0
for k,t in a.items():
    u=b[k]
    name='|'.join(k[:3])
    assert own['assignments'][name]==u['nominations_sha256']
    assert own['nonempty'][name]==int(u['nominations'])
    assert int(u[k[1]+'_sales'])==0
    for x in 'sales cash no_best no_asset drawdown positive stops passive unresolved'.split():
        assert D(t[x])==D(u[x]),(k,x)
        n+=1
    assert D(t['missing'])==D(u['missing_entry'])==0
    n+=1
result=dict(source=sha(here/'Receipt.json'),peer=sha(peer/'Checks.json'),code=sha(here/'compare.py'),
      fields=n,matched=len(own['assignments']),accounts=len(a),omitted_selected=0)
raw=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
p=here/'Agreement.json'
assert sys.argv[1:] in (['save'],['verify'])
if sys.argv[1]=='save':
    with p.open('xb') as out:out.write(raw)
assert raw==p.read_bytes()
print(result)
