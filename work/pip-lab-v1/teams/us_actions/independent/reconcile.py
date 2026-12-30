"""Row-by-row check of artificial histories, insensitive only to formatting and order."""
from pathlib import Path
import csv,sys,io,json
from decimal import Decimal
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from basis import SYMBOLS,COLUMNS,check,stamp,encode,write_or_check
from sessions import sessions
from datetime import date
PINS={
  '../ArtificialCheck.csv':'e8d38224374f49bed28c1909588704b2b7f6bfd3a20c88554860a9a31d9c2880',
  '../EngineSeal.json':'8be4c8107eba6b598402cf63d7a9c989e7094b8c500ec21c16d3695f4302ea4d',
  '../Synthetic.csv':'391750f60f9941305c5bd63f7ff63993dd1cf0a4bae8d79478b247d195315822',
  'FixtureResults.csv':'4c1492a8a9b17061c740e3cfd039d20744fbd7d1a6ada700563145bf84e5c9a0',
  'SyntheticReceipt.json':'712449fd73137b62bc233958af32b31d697c8eac2d383ddd844f6d9f5187f022',
  'Method.json':'8852e4bb7065fcd1cb041c017762d28d2cfbc7e5d114e36c2749822e4ad6f2e3',
  'BranchInput.json':'0454eaef08b1f71917a75a9dfcf545c54284e29330a67a4b9c1578bc4289aad5'}
D=Decimal
def parse(b):
    table=csv.reader(io.StringIO(b.decode('ascii')),strict=True)
    check(next(table)==COLUMNS,'header')
    result={}
    for r in table:
        check(len(r)==len(COLUMNS),'columns')
        key=tuple(r[:6])
        vv=tuple(D(v)for v in r[6:])
        check(key not in result and all(v.is_finite()for v in vv),'unique finite')
        result[key]=vv
    check(len(result)==2128,'count')
    return result
def main():
    for f,h in PINS.items():
        check(stamp((HERE/f).read_bytes())==h,'pin '+f)
    a=parse((HERE/'../ArtificialCheck.csv').read_bytes())
    b=parse((HERE/'FixtureResults.csv').read_bytes())
    check(set(a)==set(b),'key agreement')
    errors=[]
    checks=0
    for key in sorted(a):
        for k,x,y in zip(COLUMNS[6:],a[key],b[key],strict=True):
            if x!=y:
                errors.append(dict(key=key,field=k,lead=str(x),reviewer=str(y)))
        v=dict(zip(COLUMNS[6:],b[key],strict=True))
        check(v['proceeds']==v['initial_cash']+v['paid']+v['sale'],'proceeds')
        check(v['end_value']==v['proceeds']+v['unpaid'],'mark')
        check(v['net']==v['end_value']-D(key[1]),'net')
        check(0<=v['loss_months']+v['hits']<=(12 if key[3]=='year' else 143),'months')
        check(all(v[w]>=0 and v[w].to_integral_value()==v[w]for w in ('spy','nvda','googl')),'units')
        checks+=5
    out={'part':'entirely synthetic','combined_rows':len(a),'keys_per_row':6,'numeric_fields_per_row':14,
         'total_keys_checked':len(a)*6,'numeric_fields_checked':len(a)*14,'field_checks':len(a)*20,
         'other_checks':checks,'disagreements':len(errors),'examples':errors[:10],
         'source':stamp(Path(__file__).read_bytes()),'pins':PINS}
    f='Compared.json'if not errors else 'Disagreement.json'
    print(f,write_or_check(f,encode(out)),len(errors),errors[:1])
    check(not errors,'resolve withheld figures')
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,'runtime')
    main()
