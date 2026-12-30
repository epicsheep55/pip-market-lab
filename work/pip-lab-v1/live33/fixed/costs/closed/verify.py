"""Check the sealed aggregate without invoking any application, acquisition or write code."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
FILES=('Plan.md','Owners.json','Capture.md','Review.md','costs.py','verify.py',
       'reversal/count.py','reversal/origins.py','reversal/Source.md',
       'critic/challenge.py','critic/threshold.py','critic/Source.md','Result.json')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def pack(data):
    return (json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def load(path):
    return run_path(str(HERE/(path+'.py')))


def build():
    assert digest(HERE/'Plan.md')=='bdc5852b6380de8f94752b04844d5d0bd2eb4ef71acf485dce4bf6ca216305c3'
    model=load('costs')
    research,cycles,detail=model['load']()
    study=model['observed'](research,cycles,detail)
    guards=model['guards'](research)
    independent=load('reversal/count')['tests']()
    origins=load('reversal/origins')['tests']()
    negative=load('critic/challenge')['tests']()
    thresholds=load('critic/threshold')['tests'](model['threshold'])
    assert thresholds==32 and negative['synthetic_rejections']==14
    assert independent['fee'] is negative['actual_cost'] is study['actual_fee_breakdown'] is None
    assert independent['reviews']==study['reviews']==36 and independent['repeats']==28
    assert independent['preflight_true']==independent['request_entries']==5
    assert independent['request_exits']==independent['pair_events']==0
    assert independent['started_false_entries']==5 and origins['target8_label_only']
    assert detail['counts'][origins['public_tape_key']]==5
    assert detail['counts'].get(origins['reverse_request_key'],0)==0
    for a,b in zip(study['tiers'],independent['by_tier'],strict=True):
        for field,value in b.items():
            assert value==a['assigned' if field=='preflight_true' else field]
    assert study['entry_refusals']=={'entry_impact':2,'entry_wrong_pool':1,
                                    'entry_route_refused':1,'entry_response':1}
    assert [(x['round'],x['method'],x['amount'],x['assigned']) for x in study['assigned_groups']]==[
          (1,'order',500000,1),(1,'order',750000,2),(2,'order',750000,1),(3,'build',500000,1)]
    assert all(c[k] is None for c in study['conditionals']
               for k in ('recorded_plan_fee','actual_fee','held','minimum'))
    return dict(seals_sha256=model['SEAL'],units='micro-USDC at par with USD',
                assumptions='Separate reference estimates and illustrative 50000 lamports at USD 60 per SOL. Before setup.',
                study=study,guards=guards,challenge=negative,threshold_controls=thresholds,
                independent_counter_matches=True,no_funds_or_orders=True,no_market_credit=True)


def release():
    return dict(files={key:digest(HERE/key) for key in FILES})


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and
            sys.flags.isolated and sys.flags.no_site and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S verify.py')
    assert (HERE/'Release.json').read_bytes()==pack(release())
    assert (HERE/'Result.json').read_bytes()==pack(build())
    print('Verified 36 reviews, five assigned entries, zero paired economic records, 46 challenge checks.')
