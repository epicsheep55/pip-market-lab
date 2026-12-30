"""Post-lock descriptive schedule diagnostics. Keep the sealed study unchanged."""
import sys,json
from hashlib import sha256
from fractions import Fraction
from sync_compare import HOME,LOCK
sys.path.insert(0,str(HOME.parent/'edge'/'synchrony'))
from omissions import Candidate,audit
def inspect():
    ledger=(HOME/'sync-verification.json').read_bytes()
    assert sha256(ledger).hexdigest()==LOCK
    data=json.loads(ledger)['windows']
    result={'ledger_sha256':LOCK,'scope':'Exploratory. Common windows overlap full windows. Not new observations. Outcomes are micro quote units. Historical reference, no live route.','calculations':{}}
    for label in ('same_mixed','same_ecosystem'):
        w=data[label]
        assert w['days']==546
        events=tuple(Candidate(z['day'],z['target'],1+Fraction(z['gain_num'],z['gain_den']),
                              z['breadth'],z['buy'],z['sell'],z['low'],6) for z in w['events'])
        assert all(0<=e.day<546 and not e.stopped for e in events)
        result['calculations'][label]={}
        for mode in ('primary','leader','circular'):
            x=audit(events,mode=mode)
            for cost,k in ((0,'zero'),(20,'primary'),(50,'high')):
                got=x['stats'][cost]
                expected=w['panels'][k]
                assert got['synchrony_net']==expected['kept']['net']
                assert got['all_qualifying_net']==expected['all']['net']
                assert got['fixed_ticket']['observed']==expected['fixed']['unconditional']['selected']
            result['calculations'][label][mode]=x
            s=x['stats'][20]
            print(label,mode,'mixed cells',x['varying_cells'],'dates',x['overlap_dates'],
                  'vs matched schedule',s['versus_reference'],'at least as good',s['inclusive_count'],
                  'of',x['compared'],'fixed ticket',s['fixed_ticket']['lift'],flush=True)
    p=HOME/'sync-matched.json'
    b=(json.dumps(result,indent=2)+'\n').encode('utf-8')
    if p.exists():assert p.read_bytes()==b
    else:p.write_bytes(b)
if __name__=='__main__':inspect()
