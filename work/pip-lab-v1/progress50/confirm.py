"""Match all simulated accounts against the independent calculator. No public or private API."""
import csv,hashlib,io,json,sys
from pathlib import Path
from decimal import Decimal as D
assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__
home=Path(__file__).resolve().parent
def sha(p):
    assert p.is_file() and p.resolve()==p
    return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    rows=list(csv.DictReader(io.StringIO(p.read_text(encoding='utf-8-sig'))))
    index={(r['rule'],r['span'],int(r['micro'])):r for r in rows}
    assert len(rows)==len(index)==200
    return index
own=home/'Accounts.csv'
peer=home/'evidence'/'calculator'/'Accounts.csv'
assert sha(peer)=='2437ef57908e45af0db6ff570503c0196d174f3b24122a7ffd9f243eddd1a934'
assert sha(home/'Nominations.csv')=='3fb75abb07f17a36e1e11271a20682714d2c054abcba83315323d19529cd5465'
screen=json.loads((home/'Screen.json').read_bytes())
assert sha(own)==screen['accounts'] and sha(home/'Sales.csv')==screen['trades']
a,b=read(own),read(peer)
assert a.keys()==b.keys()
direct='sales cash no_best no_asset drawdown positive stops passive unresolved assets busy positive_months'.split()
rename={'missing':'missing_entry','sale_months':'months_with_sales','negative_months':'losing_months','best':'best_sale',
        'no_signal':'abstain','too_late':'late','total_net':'closed_net'}
pairs={**{k:k for k in direct},**rename}
fields=0
for k,r in a.items():
    y=b[k]
    for n,m in pairs.items():
        assert D(r[n])==D(y[m]),(k,n,r[n],y[m])
        fields+=1
    assert int(r['size_fail'])==int(y['failed_close'])+int(y['failed_open'])
    assert int(y['rule_pass'])==int(screen['checks'][k[0]]['qualified'])
    assert int(r['unresolved'])==0 and D(y['outstanding_debit'])==0
    fields+=2
sets=sorted({k[0]for k in a})
roll={}
for micro in (0,200,310,3100):
    def tally(names):
        c=[a[n,'all',micro] for n in names]
        return dict(above_cash=sum(D(d['cash'])>8 for d in c),
            above_without_best=sum(D(d['no_best'])>8 for d in c),
            above_without_asset=sum(D(d['no_asset'])>8 for d in c),
            above_recent=sum(D(a[n,'recent',micro]['cash'])>8 for n in names),
            over_100=sum(int(d['sales'])>=100 for d in c),
            above_both_spans_over100_without_best=sum(int(d['sales'])>=100 and D(d['no_best'])>8 and
            D(a[d['rule'],'recent',micro]['cash'])>8 for d in c))
    roll[str(micro)]=tally([n for n in sets if n!='original'])
result=dict(sha={p.relative_to(home).as_posix():sha(p)for p in [home/'Screen.json',home/'Nominations.csv',home/'confirm.py',own,peer]},
            rows=len(a),fields=fields,per_account=fields//len(a),checked=pairs,new_rules=len(sets)-1,alternatives=roll)
print(fields,'exact',roll)
dest=home/'Agreement.json'
raw=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
assert sys.argv[1:]in (['save'],['verify'])
if sys.argv[1]=='save':
    with dest.open('xb')as stream:stream.write(raw)
assert dest.read_bytes()==raw
print(sha(dest))
