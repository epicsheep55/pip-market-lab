"""A second arithmetic check. No imports from the experiment. Reads only local released evidence."""
import hashlib
import json
from fractions import Fraction
from pathlib import Path
import struct
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
UNIT=840  # every eligible width 1..7 divides this, including a half-median


def read(path,pin):
    raw=path.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==pin
    return raw


def check(sample,vector):
    expected={1:0,0:0,-1:0}
    for x in vector:
        expected[(x>0)-(x<0)]+=1
    assert sample['signs']==dict(above=expected[1],equal=expected[0],below=expected[-1])
    if not vector:
        assert all(sample[k] is None for k in ('sum','mean','median'))
        return
    n=len(vector)
    ordered=sorted(vector)
    assert Fraction(sample['sum'])*UNIT==sum(vector)
    assert Fraction(sample['mean'])*UNIT*n==sum(vector)
    assert Fraction(sample['median'])*2*UNIT==ordered[n//2]+ordered[(n-1)//2]


def verify_summary(sheet,rows):
    matched=[q for q in rows if q['comparable']]
    assert sheet['coverage']['starts']==len(rows)
    assert sheet['coverage']['comparable']==len(matched)
    assert sheet['coverage']['unknown']==len(rows)-len(matched)
    for typ in ('gross','net'):
        totals=sheet[typ]
        original=lambda q:UNIT*next(v[typ] for v in q['alternatives'] if v['symbol']==q['selected'])
        check(totals['all_picks'],[original(q) for q in rows])
        check(totals['unmatched_picks'],[original(q) for q in rows if not q['comparable']])
        actual=[original(q) for q in matched]
        check(totals['matched_picks'],actual)
        for cls in ('including','excluding'):
            means=[]
            for q in matched:
                xs=[v[typ] for v in q['alternatives'] if cls=='including' or v['symbol']!=q['selected']]
                means.append(UNIT//len(xs)*sum(xs))
            check(totals[cls]['benchmark'],means)
            check(totals[cls]['difference'],[a-b for a,b in zip(actual,means,strict=True)])


def main(seal,report_pin):
    assert not sys.flags.optimize and sys.flags.no_site and sys.dont_write_bytecode and sys.flags.isolated
    bind=json.loads(read(HERE/'Seal.json',seal))['method']
    for src,sha in bind['sources'].items():
        read(HERE/src,sha)
    results=json.loads(read(HERE/'Report.json',report_pin))
    assert results['seal']==seal
    rows=json.loads(read(HERE/'Records.json',results['records_sha256']))
    inputs=bind['inputs']
    total=priced=checks=0
    for group in ('majors','solana'):
        def blob(ext):
            k='inputs/'+group+'.'+ext
            return read(LAB/k,inputs[k])
        meta=json.loads(blob('json'))
        tape=blob('bin')
        flags={}
        for line in blob('jsonl').splitlines():
            i,_,feats=json.loads(line)
            flags[meta['start']+i*3600]=[s for s,q in zip(meta['symbols'],feats,strict=True) if q is not None]
        for row in rows:
            if row['group']!=group:
                continue
            assert flags[row['decision']]==[v['symbol'] for v in row['alternatives']]
            assert row['entry']==row['decision']+3600
            assert row['comparable']==all(q['net'] is not None for q in row['alternatives'])
            for v in row['alternatives']:
                total+=1
                base=meta['hours']*meta['symbols'].index(v['symbol'])
                start=(row['entry']-meta['start'])//3600
                duration=row['planned_hours']
                def bar(k):
                    return struct.unpack_from('<ddd',tape,56*(base+start+k))
                entering=bar(0)[0]
                for k in range(duration+1):
                    open_,_,low=bar(k)
                    if not open_:
                        label='no_entry' if k==0 else 'exit_missing' if k==duration else 'held_missing'
                        ratio=None
                        break
                    if k==duration:
                        ratio=open_/entering
                        label='time'
                        break
                    if low<=0.85*entering:
                        ratio=min(0.85,open_/entering)
                        label='stop'
                        break
                assert v['reason']==label and v['at']==row['entry']+k*3600
                if ratio is None:
                    assert v['gross'] is None and v['net'] is None
                else:
                    principal=row['ticket']
                    assert v['gross']==int(principal*round(ratio,12))-principal
                    assert v['net']==int(principal*((10000-20)/10000)**2*ratio)-principal-2*3100
                    priced+=1
    for name in ('all_starts','without_SOL_picks'):
        selected=[v for v in rows if name=='all_starts' or v['selected'][:-4]!='SOL']
        table=results[name]
        for (key,sheet) in table['by_path'].items():
            verify_summary(sheet,[v for v in selected if v['group']==sheet['group'] and v['id']==sheet['id']])
            checks+=1
        for group,sheet in table['subsets'].items():
            verify_summary(sheet,[v for v in selected if group=='all' or v['group']==group])
            checks+=1
    assert checks==44
    print(f'Verified {len(rows)} starts, {total} name outcomes, {priced} known, {total-priced} missing. {checks} summaries rechecked at 840 units per microdollar.')


if __name__=='__main__':
    main(*sys.argv[1:])
