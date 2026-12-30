"""Frozen trade attribution. Counts select common omissions, with no returns or replay.
Usage: bundled Python -B -X utf8 r7.py [--save|--verify].
"""
import csv, hashlib, io, json, sys
from collections import Counter
from decimal import Decimal as D
from fractions import Fraction as F
from pathlib import Path

HERE=Path(__file__).resolve().parent
DATA=HERE.parent/'director'/'validation'
RULES=('LAGGARD','RELATIVE','C02')
FILES={
'primary.csv':'f0977e63a4fb1b77b91fa9a5d77d40e6ba361ed602c2843fd88ebdd5c2584a5d',
'computed.json':'837136015c9abf903eb7d744ccfb0e37db43c56d685aa9e604d7718d2a64bf4b',
'transfer-primary.csv':'45d03ba774f989cce59600674e691d5e4243d31b7dd88ea629b8a1834c481db9',
'transfer.json':'30b28cab7f511aca1a37f14ea612f3dce262a3e33e2976dba1e1dde533803f71'}

def read(name):
    raw=(DATA/name).read_bytes()
    # Ancillary fields in the director's reports may change. Pin precisely the
    # primary control fields consumed below, and the entire CSV byte streams.
    pinned=raw
    if name.endswith('.json'):
        fields=('case','bps','lag','count','net','market','market_close','exposure_hours','by_asset')
        projection={r['rule']:{k:r[k] for k in fields} for r in json.loads(raw)['results']
                    if r['case']=='primary' and r['rule'] in RULES}
        pinned=json.dumps(projection,sort_keys=True).encode()
    if hashlib.sha256(pinned).hexdigest()!=FILES[name]:raise ValueError('Changed: '+name)
    return raw.decode('utf-8-sig')

def freeze(ids):
    """Only rule and asset identifiers are admitted. Each rule gets the same weight."""
    c={r:Counter(sym for rule,sym in ids if rule==r) for r in RULES}
    symbols=sorted(set().union(*c.values()))
    assert len(symbols)==7
    scores={s:sum(F(v[s],v.total()) for v in c.values())/len(c) for s in symbols}
    assert sum(scores.values())==1
    order=sorted(symbols,key=lambda s:(-scores[s],s))
    return order,{s:round(100*float(scores[s]),5) for s in order}

def cash(x):
    return str((D(x)/D(1000000)).quantize(D('0.000001')))

def stats(rows):
    def agg(col):return sum(int(t[col]) for t in rows)
    n=agg('net'); m=agg('market'); mc=agg('market_close')
    hrs=sum(int(t['sell'])-int(t['buy']) for t in rows)
    capital=sum(int(t['principal'])*(int(t['sell'])-int(t['buy'])) for t in rows)
    return dict(n=len(rows),hours=hrs,principal_hours_micro=capital,net=cash(n),market=cash(m),
                market_close=cash(mc),minus_market=cash(n-m),minus_market_close=cash(n-mc))

def report(cfile,jfile):
    raw=list(csv.DictReader(io.StringIO(read(cfile))))
    rows=[x for x in raw if x['rule'] in RULES]
    order,weight=freeze([(x['rule'],x['symbol']) for x in rows])
    assert (order,weight)==freeze([(x['rule'],x['symbol']) for x in reversed(rows)])
    assert (order,weight)==freeze([(x['rule'],x['symbol']) for x in rows for _ in range(2 if x['rule']=='C02' else 1)])
    controls=json.loads(read(jfile))['results']
    output={}
    for rule in RULES:
        a=[x for x in rows if x['rule']==rule]
        assert all(int(x['sell'])>int(x['buy'])>int(x['decision']) and int(x['principal'])>0 for x in a)
        assert all(int(x['sell'])<=int(y['buy']) for x,y in zip(a,a[1:]))
        baseline,=[v for v in controls if v['case']=='primary' and v['rule']==rule]
        assert baseline['bps']==20 and baseline['lag']==1
        whole=stats(a)
        assert (whole['n'],whole['hours'])==(baseline['count'],baseline['exposure_hours'])
        for col in ('net','market','market_close'):assert whole[col]==cash(baseline[col])
        parts={s:stats([x for x in a if x['symbol']==s]) for s in order}
        for s,t in parts.items():
            assert cash(baseline['by_asset'].get(s,0))==t['net']
            t['count_pct']=round(100*t['n']/whole['n'],4)
            t['capital_time_pct']=round(100*t['principal_hours_micro']/whole['principal_hours_micro'],4)
        own=sorted(order,key=lambda s:(-parts[s]['n'],s))
        changes=[]
        for k in (1,2):
            chosen=order[:k]
            rest=stats([x for x in a if x['symbol'] not in chosen])
            for col in ('net','market','market_close','minus_market','minus_market_close'):
                assert D(rest[col])+sum(D(parts[s][col]) for s in chosen)==D(whole[col])
            changes.append(dict(omit=chosen,remaining=rest,
                omitted_count_pct=round(100*(1-rest['n']/whole['n']),4),
                omitted_capital_time_pct=round(100*(1-rest['principal_hours_micro']/whole['principal_hours_micro']),4)))
        output[rule]=dict(whole=whole,by_asset=parts,most_selected=own[:2],omissions=changes)
    return dict(count_weight_pct=weight,order=order,rules=output)

if __name__=='__main__':
    if not __debug__:raise ValueError('Enable assertions')
    out=dict(sha256_full_csv_and_used_json_fields=FILES,scope='fixed-row attribution only; no reranking, reinvestment or replacement',
             design='Within each universe rank symbols by mean selection share across three rules. Omit the first one and first two for every rule. Ties by symbol. USD in decimal strings.',
             original=report('primary.csv','computed.json'),
             transfer=report('transfer-primary.csv','transfer.json'))
    data=(json.dumps(out,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    path=HERE/'r7.json'
    if sys.argv[1:]==['--save']:
        with path.open('xb') as f:f.write(data)
    elif sys.argv[1:]==['--verify']:
        assert path.read_bytes()==data
        for universe in ('original','transfer'):
            v=out[universe];print(universe,v['order'],v['count_weight_pct'])
            for rule,item in v['rules'].items():
                print(rule,'own two',item['most_selected'],'common omission % count and principal-hours',
                      [(x['omitted_count_pct'],x['omitted_capital_time_pct']) for x in item['omissions']])
                for t in [item['whole']]+[x['remaining'] for x in item['omissions']]:
                    print(t['n'],t['net'],t['minus_market'],t['minus_market_close'])
    elif not sys.argv[1:]:sys.stdout.buffer.write(data)
    else:raise ValueError('Use --save, --verify or no argument')
