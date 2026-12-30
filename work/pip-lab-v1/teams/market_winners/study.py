"""Aggregate long-only momentum replay. Supply a matching lawful local ZIP to reproduce."""
import datetime as dt
import json
from math import fsum
from pathlib import Path
from statistics import median
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from engine import (HERE, CALENDAR, KIND, COST, PAY, RECENT, START, Observation,
                    counts,decline,eras,latest,load_file,load_json,omission,range_stats,reinvest,sha,
                    snapshot,spend,spend_stats)

def collect(table,kind,cost):
    saved={n:[] for n in (12,16,126)}
    spending={66:[],126:[]}
    removed={1:[],3:[]} if kind!='drift' else {}
    history={}
    for i in range(len(table)-11):
        path,gains=reinvest(table,kind,cost,i)
        ratios={k:omission(gains[:126],k) for k in removed} if len(path)>=126 else {}
        for months,series in saved.items():
            if len(path)<months:
                continue
            end=path[months-1]
            loss=decline(path[:months])
            extras=[end*ratios[k] for k in removed] if months==126 else []
            series.append(Observation(i,end,loss,*extras))
        for save in spending:
            if len(path)>=save+60:
                spending[save].append(spend(path,save))
        if len(path)>=186:
            for k in removed:
                removed[k].append(spend(path,126,ratios[k]))
        if i==RECENT:
            history=latest(path)
            history['spend']=spending[66][-1]
            history['draw']=decline(path[:126])[0]
            history['drop']={str(k):path[125]*ratios[k] for k in ratios}
            if kind!='drift':
                history['monthly_signs']=[''.join('H' if now-prev>=PAY else 'G' if now>prev else 'L' if now<prev else 'F'
                                      for now,prev in zip(path[j:j+12],([START]+path)[j:j+12]))
                                      for j in range(0,len(path),12)]
    out={'recent':history}
    for months,rows in saved.items():
        out[str(months)]=snapshot(rows,months)
        out[str(months)]['groups']={name:snapshot([rows[i] for i in ix],months) for name,ix in eras(months)}
    left=saved[12][:-12]
    right=saved[12][12:]
    pairs=[(a,b) for a,b in zip(left,right) if a.end>=88000 and b.end>=88000]
    out['paired_12']=dict(n=len(left),hits=len(pairs),starts=[CALENDAR[a.i] for a,b in pairs])
    for save,rows in spending.items():
        section=spend_stats(rows)
        section['groups']={name:spend_stats([rows[i] for i in ix]) for name,ix in eras(save+60)}
        out['spend_'+str(save)]=section
    for k,rows in removed.items():
        out['spend_126']['drop'+str(k)]=spend_stats(rows)
    return out,saved

def paired_results(cases):
    out={}
    for months,rows in cases['top'].items():
        blend=cases['blend'][months]
        drift=cases['drift'][months]
        assert len(rows)==len(blend)==len(drift)
        def compare(ix):
            section=dict(n=len(ix),beat=sum(rows[i].end>blend[i].end for i in ix),
                         beat_drift=sum(rows[i].end>drift[i].end for i in ix),
                         median_paired_difference=median(rows[i].end-blend[i].end for i in ix))
            if months==126:
                for k in (1,3):
                    new=[getattr(rows[i],'drop'+str(k)) for i in ix]
                    section[f'beat_after_{k}_removed']=sum(v>blend[i].end for i,v in zip(ix,new))
                    section[f'median_share_lost_{k}']=median(1-v/rows[i].end for i,v in zip(ix,new))
            return section
        res=compare(range(len(rows)))
        res['groups']={label:compare(ix) for label,ix in eras(months)}
        out[str(months)]=res
    return out

def crossover(cases):
    top=cases['top'][126]
    blend=cases['blend'][126]
    drag=[1-(b.end/t.end)**(1/126) for b,t in zip(blend,top)]
    out=range_stats(drag)
    out.update(recent=drag[RECENT],positive=sum(d>0 for d in drag),
               groups={name:range_stats([drag[i] for i in ix]) for name,ix in eras(126)})
    return out

def evaluate(tables):
    total=len(CALENDAR)
    result={'coverage':dict(start=CALENDAR[0],end=CALENDAR[-1],months=total,
                            observed_per_table=10*total,missing=0,duplicates=0),
            'breadth':dict(entire=counts(tables['count']),
                           matched=counts(tables['count'][RECENT:RECENT+126])),
            'cases':{},'drag':{},'paired':{}}
    for style in ('VW','EW'):
        table=tables[style]
        for scenario in COST:
            cases={}
            for rule in KIND:
                designation=f'{style}/{scenario}/{rule}'
                result['cases'][designation],cases[rule]=collect(table,rule,scenario)
            result['paired'][f'{style}/{scenario}']=paired_results(cases)
            if scenario=='free':
                result['drag'][style]=crossover(cases)
    return result

def check_code():
    frozen=load_json('Code.json')
    assert all(sha((HERE/p).read_bytes())==v for p,v in frozen['files'].items())
    assert sha((HERE/'Plan.md').read_bytes())==load_json('Protocol.json')['plan_sha256']

def main():
    check_code()
    if len(sys.argv)!=2:
        raise SystemExit('Supply a matching locally authorized ZIP file as the sole argument.')
    now=lambda: dt.datetime.now(dt.UTC).isoformat()
    start=now()
    try:
        tables=load_file(sys.argv[1])
    except ValueError as error:
        print('Withheld, invalid source',error)
        raise
    report=evaluate(tables)
    data=json.dumps(report,indent=2,allow_nan=False).encode()+b'\n'
    path=HERE/'Summary.json'
    if path.exists():
        assert data==path.read_bytes()
        print('Reproduced summary exactly.')
        return
    with path.open('xb') as f:
        f.write(data)
    receipt={'started_utc':start,'finished_utc':now(),'summary_sha256':sha(data),
             'sealed_code_sha256':sha((HERE/'Code.json').read_bytes()),
             'source_sha256':load_json('Source.json')['zip_sha256'],'python':sys.version.split()[0]}
    with (HERE/'Evidence.json').open('x',encoding='utf8') as f:
        json.dump(receipt,f,indent=2)
    print(receipt)

if __name__=='__main__':
    main()
