"""PIP-464. Structural decisions only. No simulation or monetary arithmetic."""
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import runpy
import sys

HOME=Path(__file__).resolve().parent
BASE=HOME.parents[2]/'relay128/ideas'
LABELS='c677d74917681bfa219f19b42227f728488f0cedf553120c023cb99fbd15af2a'
RECEIPT='34dcae56ba9e06e6d2c0164f3f47428c5694a9a072d54e439e62ddbef97dc4b8'
CROSS='6a9d530ef185f7e793a5007279d0b2a74f4611bd6ac4d1be9db1640b11ccbfe0'
SALES='8dfc16e99398660b1169ae42c9a47f1a8448a5fefff9f717b1ae3c96370c66b9'


def sealed(path,digest):
    data=path.read_bytes()
    assert hashlib.sha256(data).hexdigest()==digest
    return data


def index(raw,source):
    groups=defaultdict(dict)
    for row in csv.DictReader(io.StringIO(raw.decode('ascii')),strict=True):
        key=row['window'],row[source],int(row['micro'])
        decision=row['decision']
        assert decision not in groups[key]
        groups[key][decision]=(row['symbol'],row['status'])
    return groups


def difference(a,b):
    assert a.keys()==b.keys()
    assert all(a[t][0]==b[t][0] for t in a)
    def purchases(d):
        return {(t,s) for t,(s,status) in d.items() if status=='bought'}
    left,right=purchases(a),purchases(b)
    def summary(d):
        return Counter(state for _,state in d.values())
    return dict(reviews=len(a),equal_counts=summary(a)==summary(b),matched_buys=len(left&right),
                original_only=sorted(left-right),crossed_only=sorted(right-left),
                changed=[[t,a[t][0],a[t][1],b[t][1]] for t in sorted(a) if a[t]!=b[t]])


def render():
    # Identical counts can conceal both changed purchases and changed refusals.
    a=dict(t1=('A','bought'),t2=('B','busy'),t3=('C','close'),t4=('D','open'))
    b=dict(t1=('A','busy'),t2=('B','bought'),t3=('C','open'),t4=('D','close'))
    demo=difference(a,b)
    assert demo['equal_counts'] and len(demo['changed'])==4
    assert demo['original_only']==[('t1','A')] and demo['crossed_only']==[('t2','B')]
    labels=HOME/'labels.py'
    sealed(labels,LABELS)
    result=runpy.run_path(str(labels))['check_exports']()
    assert result['reviews_sha256']==CROSS and result['sales_sha256']==SALES
    source=json.loads(sealed(BASE/'retest/Receipt.json',RECEIPT))['files']['Reviews.csv']
    old=index(sealed(BASE/'Reviews.csv',source),'feed')
    new=index(sealed(HOME.parent/'Reviews.csv',CROSS),'signal')
    assert len(old)==len(new)==8 and old.keys()==new.keys()
    opposite={'kucoin':'binance','binance':'kucoin'}
    cases=[dict(window=w,signal=f,execution=opposite[f],micro=m,
                **difference(old[w,f,m],new[w,f,m])) for w,f,m in sorted(old)]
    assert sum(r['reviews'] for r in cases)==result['reviews']
    assert sum(r['matched_buys']+len(r['crossed_only']) for r in cases)==result['sales']
    doc=dict(task='PIP-464',program=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
             labels=LABELS,original_receipt=RECEIPT,original_reviews=source,check=result,
             changed_fields=['decision','symbol','original_status','crossed_status'],
             cases=cases,synthetic_equal_counts_changed=4,
             limit='Equal decisions do not establish identical prices, lots, exit times, proceeds or correct upstream price provenance.')
    return (json.dumps(doc,separators=(',',':'))+'\n').encode('ascii')


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    data=render()
    assert (HOME/'Decisions.json').read_bytes()==data
    print('Verified PIP-464 decision keys',hashlib.sha256(data).hexdigest())
