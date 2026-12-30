"""Execute a single account method on previously frozen, unique availability schedules."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import availability as a
from account import *
PIN='d270378737cc1a473472b1f063e993a221565f3f25e8d6d59d994260651f18af'
CHECK=HERE/'evidence/round10/calculator'
def validate():
    assert hashed(DIR/'Availability-inputs.json')==PIN
    receipt=data(DIR/'Availability-inputs.json')
    assert receipt['inputs']==a.inputs()
    for n,h in receipt['files'].items():assert hashed(DIR/n)==h
    assert hashed(CHECK/'Schedules.csv')==hashed(DIR/'Availability-schedules.csv')
    assert hashed(CHECK/'Choices.csv')=='44e55f040d6480908039f533724d6a397a27b5c439731638bcad688e62e3cfe9'
    seq=defaultdict(list)
    for r in rows(DIR/'Availability-choices.csv'):
        seq[r['period'],r['omitted']].append((r['decision_utc'],r['symbol']))
    for p,ct in a.full().items():seq[p,'full']=list(ct.items())
    comp=defaultdict(list)
    for r in rows(CHECK/'Choices.csv'):comp[r['period'],r['omitted']].append((r['decision_utc'],r['symbol']))
    assert comp==seq and len(seq)==18
    for r in rows(DIR/'Availability-schedules.csv'):
        times,choices=zip(*seq[r['period'],r['omitted']])
        assert list(times)==calendar(PERIODS[r['period']])
        assert not r['reused'] and sha(','.join(choices).encode('ascii'))==r['sha256']
    for x,y in zip(rows(DIR/'Availability-pairs.csv'),rows(CHECK/'Overlap.csv'),strict=True):
        assert tuple(x.values())==tuple(y.values())[:-1] and x['shared_check']==y['identical']=='0'
    assert hashed(DIR/'Agreement.json')=='07fc271a7cb69cca139d0708e3142a7118cb29b339383243c449adc6fd9f48d5'
    assert hashed(DIR/'Receipt.json')==data(DIR/'Agreement.json')['ledger']
    assert hashed(DIR/'Accounts.csv')==data(DIR/'Receipt.json')['files']['Accounts.csv']
    return seq
def run_limited(save):
    seq=validate()
    controls={(r['period'],int(r['micro']),r['strategy']):r for r in rows(DIR/'Accounts.csv')}
    book,rules,_,_=module['inputs']()
    tape,meta=history.other()
    assert json.loads(pack(meta))==data(HERE/'transfer/Receipt.json')['extra_archive']
    small=history.slice_market(tape,*EARLY,v)
    del tape
    out,details=[],[]
    checks={}
    for p in a.HIST:
        lo,hi=PERIODS[p]
        market=small if p=='early'else book
        for k in a.SETS[1:]:
            picks=list(zip(range(lo,hi,6*v.H),[s for t,s in seq[p,k]],strict=True))
            assert all(s not in k.split('+') for t,s in picks)
            accounts=[]
            for micro in (0,200):
                passive=D(controls[p,micro,'plurality']['passive'])
                ordinary=D(controls[p,micro,'weekly']['cash'])
                trades,skips=account(picks,market,rules,D(micro)/10**6,lo,hi)
                m=summary(trades,skips)
                assert not m['missing'] and not m['unresolved']
                m['passive']=passive
                identity=dict(period=p,omitted=k,micro=micro)
                record=dict(**identity,**{f:m[f] for f in METRICS},usual=ordinary)
                out.append(record)
                accounts.append(record)
                details.extend(dict(**identity,**dict(zip(COLS,t,strict=True)))for t in trades)
            checks[p+'|'+k]=dict(cash=all(r['cash']>8 for r in accounts),
                ahead=all(r['cash']>max(r['passive'],8) for r in accounts),hundred=all(r['sales']>=100 for r in accounts))
            print(p,k,*(round(r['cash'],5)for r in accounts),*(r['sales'] for r in accounts))
    counts={p:{field:sum(checks[p+'|'+k][field]for k in v.TICKERS)
                 for field in ('cash','ahead','hundred')}for p in a.HIST}
    receipt=dict(frozen=PIN,code=hashed(DIR/'limited.py'),controls=hashed(DIR/'Agreement.json'),checks=checks,
                 counts=counts,files={n:keep(DIR/n,table(samples),save) for n,samples in (
                     ('Limited-accounts.csv',out),('Limited-sales.csv',details))})
    assert len(out)==32
    print(keep(DIR/'Limited.json',pack(receipt),save),len(details),counts)
if __name__=='__main__':
    sub,=sys.argv[1:]
    assert sub in ('save','verify')
    run_limited(sub=='save')
