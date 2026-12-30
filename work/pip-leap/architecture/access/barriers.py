"""Apply existing public provider parsing to these exact pools without a live process."""
from evidence import *
from supplement import RISK,TOKENS
STAGE=HERE.parents[2]/'pip-marks'
sys.path.insert(0,str(STAGE))
from data.feeds import Candidate,_audit
from agents.risk import MIN_DEPTH,MIN_LOCKED,MAX_TOP10,MAX_SINGLE
INDEX_RISK='39fd885b904b9e91664a93e3bf9e5a63a7c758e7acc0dcf9271d6253da5c50e2'
def compare():
    info=obtain_proof()
    note=prior(RISK/'index.json');check(sha(note)==INDEX_RISK)
    hints=strict(note)
    for key,b in zip(TOKENS,hints,strict=True):
        check(key==b['label']and b['state']=='200')
        raw=prior(RISK/(key+'.json'));check(sha(raw)==b['digest'])
        report=strict(raw);check(report.get('mint')==KEYS[key])
        for row in info['records']:
            if row['label'].split('-')[0]!=key:continue
            # Price unused by _audit. This step only extracts the report for the exact pool.
            c=Candidate(mint=KEYS[key],symbol=key,price=0.,observed_at=b['stop'],pair=row['public_id'],dex_id='raydium')
            d=_audit(c,report,b['stop'])
            matches=[f for f in report.get('markets',[]) if isinstance(f,dict) and f.get('pubkey')==row['public_id']]
            pair_bound=(len(matches)==1 and {matches[0].get('mintA'),matches[0].get('mintB')}=={KEYS[s]for s in row['label'].split('-')})
            lock=d.lp_locked_pct if pair_bound else None
            r=dict(contract=d.contract_safe,disabled=d.mint_disabled,unfrozen=d.freeze_disabled,
                   top10=d.top10_pct,largest=d.largest_pct,locked=lock,matched=pair_bound,at=b['stop'])
            r['contract_checks']=all(k is True for k in [r['contract'],r['disabled'],r['unfrozen']])
            r['distribution']=None if None in (r['top10'],r['largest'])else (0<r['largest']<=MAX_SINGLE and r['largest']<=r['top10']<=min(MAX_TOP10,10*r['largest']+1e-6))
            r['lock']=None if lock is None else MIN_LOCKED<=lock<=100
            row['supplement']=r
            row['listed_depth']=row['tvl']>=MIN_DEPTH
        del report
    info['limits']=dict(depth=MIN_DEPTH,single=MAX_SINGLE,ten=MAX_TOP10,lock=MIN_LOCKED)
    return info
if __name__=='__main__':
    info=compare()
    print(info['limits'])
    for v in info['records']:
        if r:=v.get('supplement'):
            short=lambda x:None if x is None else round(x,2)
            print(v['label'],v['kind'],v['listed_depth'],r['matched'],r['contract_checks'],short(r['largest']),short(r['top10']),short(r['locked']))
