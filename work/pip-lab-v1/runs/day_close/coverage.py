"""Verify indicative sale amounts and coverage across two distinct price studies."""
from pathlib import Path
import hashlib, sys, json, zipfile, io, csv
from fractions import Fraction as F

HERE=Path(__file__).resolve().parent
OUT=HERE.parents[3]/'outputs/Pip-Leap'
H=lambda b:hashlib.sha256(b).hexdigest()


def check(ok):
    if not ok:raise ValueError('source check failed')


def source(p,h):
    check(p.is_file() and p==p.resolve())
    raw=p.read_bytes()
    check(H(raw)==h)
    return raw


def get():
    book=source(OUT/'Field/Checks.zip','0346f5f7b9b2e0d38ecbc72c2a3f0445db264af2430bd3e93d4b37907256d018')
    source(OUT/'Field/Field.html','d54dd1bf104fa851522df2e50b13b098baa6fccf3232711593978413c11d551e')
    with zipfile.ZipFile(io.BytesIO(book))as z:
        check(z.testzip()is None and len(z.namelist())==len(set(z.namelist()))==30)
        def load(name):return json.loads(z.read(name+'.json'))
        quotes=load('Quotes')
        paths=load('Period-4')
        fees=load('Fee-results')
        wait=load('Wait')
        timing=load('Timing')
    check(len(quotes['rows'])==quotes['through']==fees['count']==12)
    check(quotes['halted'] is True)
    both=[]
    for x in quotes['rows']:
        if not x['paired']:
            check(x['last']is None)
            continue
        check(x['open']['reason']==x['later']['reason']=='priced'and 1080<=x['gap_seconds']<=1320)
        fee_micro=2*50000*F('61.29')/1000
        check(fee_micro.denominator==1)
        s=[t for t in x['scenarios'] if t['fee']==50000 and t['storage']==0]
        check(len(s)==1 and s[0]['bounds']and s[0]['base_ok'])
        at_min=x['last']-620000-int(fee_micro)
        stated=x['later_stated']-620000-int(fee_micro)
        check(F(s[0]['later_cents'])*10000==at_min and F(s[0]['stated_later_cents'])*10000==stated)
        both.append(dict(asset=x['asset'],elapsed=x['gap_seconds'],quoted=x['later_stated'],minimum=x['last'],
                         quoted_net_micro=stated,minimum_net_micro=at_min,no_network_micro=x['last']-620000))
    check(len(both)==fees['later']['n'] and fees['missing']+len(both)==12)
    check(F(fees['later']['normal']['total'])*10000==sum(q['minimum_net_micro'] for q in both))
    two=json.loads(source(HERE/'DayTwo.json','258c3480d24a111c25b4c55363dc25225b215b047866e8f124bda860d56ab336'))
    data={n:source(OUT/'DayTwo'/n,h)for n,h in two['paths'].items()}
    rows=list(csv.DictReader(io.StringIO(data['Markets.csv'].decode())))
    picks={row['symbol']:[row[x]for x in ('first_day_net_pct','new_entry_net_pct','hold_both_days_net_pct')]for row in rows if row['sample']=='pilot'}
    check(len(picks)==8)
    check(len([x for x in picks.values()if F(x[0])>0])==two['earlier_eight']['first']['positive'])
    check(len([x for x in picks.values()if F(x[1])>0])==two['earlier_eight']['fresh']['positive'])
    check(len([x for x in picks.values()if F(x[2])>0])==two['earlier_eight']['held']['positive'])
    return dict(quote_coverage=[len(both),len(quotes['rows'])],examples=both,public_samples=timing['through'],
                scan_coverage=[wait['study']['complete'],wait['study']['through']],
                three_price_coverage=[paths['summary']['statuses']['matched'],paths['through']],
                unavailable_spot=len([r for r in rows if not r['last_bid']]),picks=picks,
                public_minimum=str(min(F(y['original_minimum'])for y in rows)),
                field=H(book),two=two['paths'],code=H(Path(__file__).read_bytes()))
if __name__=='__main__':
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    info=get()
    p=HERE/'Coverage.json'
    b=(json.dumps(info,indent=2,sort_keys=True)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    check(p.read_bytes()==b)
    print(H(b),info['examples'],info['public_minimum'])
