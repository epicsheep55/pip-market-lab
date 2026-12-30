"""Same-half correction to the preliminary whole-clock audit. Each observation belongs to its opening half. The clock, simulation, inputs and decisions otherwise stay fixed."""
from exit_independent import verified,simulate,F,RENT,FEE,LOCK,D,A,summary
from hashlib import sha256
import json

PRICES="03520d78d08f8bb572b99cc6ed461eab9092590064b75069727e985d0bc56103"
BENCH="f96a7063b87697632e6227b141cd177a8f45adb45c69511c9480074a9c7dbe45"

def before_crosscheck():
    lab=D.parent/'architecture'/'exit_lab'
    seal=verified(lab/'Frozen.json',LOCK)
    assert sha256((lab/'Design.md').read_bytes()).hexdigest()==seal['files']['Design.md']
    prior=verified(A/'prices-a.json',seal['forward']['prices-a.json'])
    current=verified(A/'prices-b.json',PRICES)
    bench=verified(A/'bench-b.json',BENCH)
    assert sha256((D/'exit_independent.py').read_bytes()).hexdigest()=='713fd878f491f86563eb1a8d829683b55cd26fca562594d77d47ce02ff662010'
    assert sha256((D/'Exit-A-check.json').read_bytes()).hexdigest()=='8b2f0e00780f7c00465cb01010ce20735fd235610df398f4b20872270e0651b4'
    return prior,current,bench

def historical(old,new):
    overlap=0
    changed=0
    separate={}
    available={}
    in_scope=0
    for period,period_data in [('a',old),('b',new)]:
        for name,stamp in period_data['sources'].items():
            if name.startswith('a')and period=='b':
                assert stamp['sha256']==old['sources'][name]['sha256']
                continue
            assert name[0]==period and name[1:]in ('JOB','Freenet','TAPP','SOLC')
            key=name[1:]
            data=verified(A/period/(key+'.json'),stamp['sha256'])
            assert data['block']==period and data['symbol']==key and data['cut']==period_data['until']
            bars=data['data']['bars']
            assert len(bars)==stamp['n'] and stamp['status']=='ok'
            assert len({b[0] for b in bars})==len(bars)
            pool=available.setdefault(key,{})
            open_times=set()
            common=revisions=0
            for bar in bars:
                at=bar[0]
                assert type(at)is int and at%300==0
                if at in pool:
                    if old['start']-61*300<=at<old['until']:
                        common+=1
                        in_scope+=1
                        revisions+=int(bar!=pool[at])
                    overlap+=1
                    changed+=int(bar!=pool[at])
                else:
                    pool[at]=bar
                open_times.add(at)
            assert common==stamp['overlap'] and revisions==stamp['revised']
            separate[name]=(len(bars),min(open_times),max(open_times))
    return available,dict(study_overlap=in_scope,raw_overlap_count=overlap,changed=changed,sources=separate)

def replay():
    periodA,original,benchmark=before_crosscheck()
    assert [r['at']for r in original['rows']]==list(range(periodA['start'],original['until'],1200))==[w['at']for w in benchmark['decisions']]
    assert periodA['rows']==original['rows'][:len(periodA['rows'])]
    assert periodA['until']==original['rows'][len(periodA['rows'])]['at']
    retained=0
    for before,after in zip(periodA['ledgers'],original['ledgers'],strict=True):
        for field in ('rule','existing','stress'):assert before[field]==after[field]
        if before['stress'] or before['rule']=='cash':continue
        oldtrades=[z for z in after['trades']if z['at']<periodA['until']]
        assert oldtrades==before['trades']
        retained+=len(oldtrades)
    streams,report=historical(periodA,original)
    picks={r['at']:r['pick'] for r in original['rows']}
    result={}
    for log in original['ledgers']:
        if log['stress'] or log['rule']=='cash':
            continue
        key=log['rule']+('-existing' if log['existing'] else '-new')
        result[key]=ledger=[]
        assert not log['lead'] and len(log['trades'])==log['exits']
        for trade in log['trades']:
            asset=trade['asset']
            j=trade['start']
            assert j==trade['at']+300 and picks[j-300][log['rule']]==asset
            stake=trade['amount_in']
            bond=trade['locked']
            assert stake+bond*RENT+FEE<=820000
            end_of_half=periodA['until']if j<periodA['until']else original['until']
            sample=[streams[asset].get(j+300*t) if j+300*t<end_of_half else None for t in range(12)]
            before=simulate(stake,bond,sample[:3],'legacy')
            assert (before['raw'],before['end'],before['exit'])==(trade['amount_out'],trade['end'],'hard' if trade['exit']=='stop' else trade['exit']),(key,j,before,trade)
            assert abs(before['net']-trade['net']*10**6)<F(1,100000)
            row={'asset':asset,'start':j,'amount_in':stake,'bond':bond,'old':before}
            ledger.append(row)
            if None in sample:
                row['excluded']='time' if j+3600>end_of_half else 'absent'
                continue
            for stress in (False,True):
                k='adverse' if stress else 'base'
                row[k]={'short':simulate(stake,bond,sample[:3],'legacy',stress)}
                for mode in ['legacy','mark','staged']:
                    row[k][mode]=simulate(stake,bond,sample,mode,stress)
    report['retained_initial_lots']=retained
    report['prior_decision_rows']=len(periodA['rows'])
    report['current_decision_rows']=len(original['rows'])
    report['boundary']=periodA['until']
    report['through']=original['until']
    return result,report


def seal():
    out,checks=replay()
    encoded=(json.dumps(out,sort_keys=True,default=str,indent=2)+'\n').encode()
    prior=json.loads((D/'Exit-A-check.json').read_text(encoding='utf-8'))
    for key,rows in out.items():
        retained=[r for r in rows if r['start']<checks['boundary']]
        assert json.loads(json.dumps(retained,default=str))==prior[key]
    file=D/'Exit-halves.json'
    if file.exists():assert file.read_bytes()==encoded
    else:
        with file.open('xb')as stream:stream.write(encoded)
    print('Independent dataset',sha256(encoded).hexdigest())
    print(checks)
    return out,checks

if __name__=='__main__':
    out,_=seal()
    summary(out)
