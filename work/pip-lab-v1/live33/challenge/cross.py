"""PIP-470. Cross only after the two independent diagonal and coverage gates."""
from pathlib import Path
from fractions import Fraction as Q
from itertools import product
from hashlib import sha256
import csv,runpy,sys,json

HERE=Path(__file__).resolve().parent
d=runpy.run_path(str(HERE/'diagonal.py'))
LAB,OLD,IDEAS,FEEDS,WINDOWS,END,stamp,hour,load,save,pinned,digest=(
    d[x] for x in 'LAB OLD IDEAS FEEDS WINDOWS END stamp hour load save pinned digest'.split())
DATA=HERE.parent/'dataset'
PINS={
    HERE/'Diagonals.json':'173e71abb9db9710fe2dd3d09e51d9b4f729201587551d13ff6b9b99954c875a',
    IDEAS/'Diagonals.json':'1ada1760dbe9192a38f63d80c7933a4f3731b7bb377b0c48ba6d552430c9dba5',
    IDEAS/'Demand.json':'54e951c99e93e8c40c4fb685e4cc99bc3e30bfe71f32aeebfe2a2d25aa7e68de',
    DATA/'Ready.json':'6962c35b370f41e27b3c9d305f88dadb469e3eb9071accb6ce8e3f5a0fa1d8be',
    HERE/'critic/check.py':'5010a37f241413fc68adbc741261f39fdbbbb649e723d945fbbfc190ef97cf78'}
HEADER='feed symbol hour open low close'.split()
SUMMARY='reviews blank busy late close open sales stops missing unresolved cash gross cost best no_best top no_asset'.split()
SOLD='decision symbol hours entry exit reason units buy sell debit credit net gross settled cap'.split()
REV='decision symbol hours status'.split()

def strict_rows(path,header=None):
    with path.open(encoding='utf-8-sig',newline='') as f:
        src=csv.reader(f,strict=True)
        names=next(src)
        assert len(set(names))==len(names)>0 and all(names)
        assert header is None or names==header
        for cells in src:
            yield dict(zip(names,cells,strict=True))

def data_hash(keys):
    payload=''.join(f'{f},{s},{stamp(t)}\n' for f,s,t in sorted(keys))
    return sha256(payload.encode('ascii')).hexdigest()

def fingerprint(rows,columns):
    def cell(r,c):
        if c in ('symbol','reason','status','top'):
            return r[c]
        if c in ('decision','entry','exit'):
            return stamp(r[c]) if isinstance(r[c],int) else r[c]
        return str(Q(r[c] if c!='hours' else (r[c] or 0)))
    normalized=[[cell(r,c) for c in columns] for r in rows]
    return sha256(json.dumps(normalized,separators=(',',':')).encode('ascii')).hexdigest()

def validate_inputs():
    locked=pinned(PINS)
    first=load(HERE/'Diagonals.json')
    assert first['sales']==564 and first['reviews']==9744 and first['unresolved']==first['missing']==0
    pinned({LAB/n:h for n,h in first['inputs'].items()})
    assert load(IDEAS/'Diagonals.json')['exact']==dict(Accounts=8,Sales=564,Reviews=9744)
    _,engine,scheduled,rules=d['prepared']()
    report=load(DATA/'Ready.json')
    demand=load(IDEAS/'Demand.json')
    assert report['status']=='READY_FOR_OFFLINE_DIAGNOSTIC_ONLY'
    assert not any(report[k] for k in ('missing','invalid','source_intersection','diagonal_olc_disagreements'))
    assert report['source_sha256']==demand['archives'] and not (demand['missing'] or demand['collisions'])
    files={LAB/n:h for n,h in demand['archives'].items()}
    locked.update(pinned(files))
    tape={}
    for path in files:
        for r in strict_rows(path,HEADER):
            k=(r['feed'],r['symbol'],hour(r['hour']))
            assert k not in tape and k[0] in FEEDS and k[1] in rules
            info={x:Q(r[x]) for x in ('open','low','close')}
            assert 0<info['low']<=min(info['open'],info['close'])
            tape[k]=info
    assert len(tape)==50624
    combined=set()
    seen=set()
    for item in demand['paths']:
        w,s,e=item['window'],item['signal'],item['execution']
        filtered={t:y for t,y in scheduled[s].items() if t>=hour(WINDOWS[w])}
        keys=d['demand'](filtered,e)
        pair=report['cases']['|'.join([s,e,w])]
        assert keys<=tape.keys() and len(keys)==pair['keys']==item['count']
        assert data_hash(keys)==pair['sha256']==item['sha256']
        assert (w,s,e) not in seen
        seen.add((w,s,e))
        combined.update(keys)
    assert seen==set(product(WINDOWS,FEEDS,FEEDS))
    assert len(combined)==37920 and data_hash(combined)==report['union']['full']['sha256']==demand['union']['sha256']
    return locked,tape,engine,scheduled,rules

def blind(create=False):
    pins,tape,engine,schedule,rules=validate_inputs()
    witnesses={}
    nreviews=nsales=nstops=0
    results={}
    for w,s,e,m in product(WINDOWS,FEEDS,FEEDS,('0','200')):
        if s==e:
            continue
        outcome,reviews,sales=engine(hour(WINDOWS[w]),hour(END),s,e,int(m),schedule[s],tape,rules)
        assert outcome['cash'] is not None and not outcome['missing'] and not outcome['unresolved'],(w,s,e,m,outcome)
        assert not outcome['outstanding_debit'] and outcome['remaining_cash']==outcome['cash']
        assert outcome['cash']==8+sum(x['credit']-x['debit'] for x in sales)
        k='|'.join((w,s,e,m))
        witnesses[k]=dict(summary=fingerprint([outcome],SUMMARY),sales=fingerprint(sales,SOLD),
                         reviews=fingerprint(reviews,REV),closed=len(sales),stops=outcome['stops'])
        results[w,s,e,m]=outcome
        nreviews+=len(reviews)
        nsales+=len(sales)
        nstops+=outcome['stops']
    assert nreviews==9744 and len(witnesses)==8
    doc=dict(study='PIP-470',phase='independent cross',inputs=pins,code=digest(HERE/'cross.py'),
             reviews=nreviews,closed=nsales,stops=nstops,missing=0,unresolved=0,
             fresh_sales=0,cases=witnesses,fields=dict(summary=SUMMARY,sales=SOLD,reviews=REV))
    return save('Blind.json',doc,create),results

if __name__=='__main__':
    assert sys.argv[1:] in ([],['--seal'])
    pin,cases=blind(bool(sys.argv[1:]))
    print(pin)
    show=runpy.run_path(str(HERE/'effects.py'))['exact']
    for k,r in cases.items():
        print(*k,r['sales'],r['stops'],show(r['cash']))
