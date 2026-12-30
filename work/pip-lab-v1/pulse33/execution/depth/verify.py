"""Read-only, local verification. No collector or transport is invoked."""
from hashlib import sha256
from fractions import Fraction as F
from pathlib import Path
import json
import os
import runpy
import sys

P=Path(__file__).resolve().parent
PRIOR={
    'collect.py':'0a8c5dbd5b3deccfa8bbbce7af81543f5743d16bc78cd2789e2ff8070df9279a',
    'evidence.py':'a9dcce43aeb4d727933c2a9e831b9588ece906422c8514008b5d6ec5276e9bbb',
    'stop_gap/forward.py':'ca27a28f20ae9e8e07f73cbf3f8ed8afb931f297fac87b3b1402bbb8b8854bdf',
    'Result.json':'94e8630e95ffc115a878412d6173bddc51076a4f79dc08b380767d40c15bc67e',
    'End.json':'6ea95fdcfe5e9f238f6544eac43a72beae176e3ec0f945a771375844b0a9d459'}


def deny(event,args):
    if event.startswith(('socket.', 'subprocess.', 'urllib.', 'http.client.', 'os.spawn',
                         'os.exec', 'os.system', 'os.remove', 'os.rename', 'os.mkdir', 'os.rmdir')):
        raise PermissionError(event)
    if event=='open' and args[2] & (os.O_CREAT | os.O_WRONLY | os.O_RDWR | os.O_TRUNC | os.O_APPEND):
        raise PermissionError('writes disabled')


def load(name):
    return runpy.run_path(str(P/name))


def digest(name):
    return sha256((P/name).read_bytes()).hexdigest()


def validate_paper(payload,ledger):
    assert len(payload['cases'])==16 and len(ledger['plans'])==8
    for plan,top,depth in zip(ledger['plans'],payload['cases'][::2],payload['cases'][1::2],strict=True):
        assert (top['mode'],depth['mode'])==('top','depth')
        for case in (top,depth):
            assert F(case['capital_usd'])==plan['capital_usd']
            assert case['allocation_pct']==plan['allocation_pct']
            assert case['fee_bps_each_side']==plan['fee_bps']
            assert case['cash_before_sales_usd']==plan['cash_after_entries_usd']
            assert case['entry_debit_usd']==plan['entry_debit_usd']
            assert case['paper_entries']+case['no_entries']==3
            assert case['paper_entries']==case['full_exits']+case['unpriced_positions']
            assert case['paper_sales']==case['full_exits']+case['partial_exits']
            for entry,position,seen in zip(plan['entries'],case['positions'],payload['observations'],strict=True):
                assert entry['market']==position['market']==seen['market']
                assert entry['entry_cost']==position['entry_cost']
                assert F(position['sold'])+F(position['residual'])==F(entry['quantity'])
                if F(position['residual'])>0:
                    assert position['pnl'] is None
                if F(position['sold'])>0:
                    assert seen['issue'] is None and position['cap_ok'] is True
                    gross,qty=F(position['gross']),F(position['sold'])
                    best,worst=F(seen['later_bid']),F(position['worst_bid'])
                    assert best>=worst and 100*worst>=99*best and 100*gross>=99*best*qty
                    assert 0<=F(position['weighted_impact_bps'])<=100
                    assert F(position['fee'])==gross*plan['fee_bps']/10000
                    assert gross>=F(position['minimum'])
                    assert 0<=gross-F(position['fee'])-F(position['proceeds'])<F(1,100)
                    assert 0<position['levels_used']<=seen['retained_levels']<=32
                    if case['mode']=='top':
                        assert position['levels_used']==1 and qty<=F(seen['later_bid_size'])
                else:
                    assert position['proceeds'] is None and position['levels_used']==0
        assert F(top['exit_credit_usd'])<=F(depth['exit_credit_usd'])
        for one,two in zip(top['positions'],depth['positions'],strict=True):
            assert one['entry_cost']==two['entry_cost'] and one['quantity']==two['quantity']
            assert F(one['sold'])<=F(two['sold'])
            if one['status']=='closed':
                assert one==two


def verify(stage='final'):
    if not __debug__ or sys.version_info[:2]!=(3,12):
        raise RuntimeError('Use Python 3.12 with assertions enabled')
    assert all(sha256((P.parent/k).read_bytes()).hexdigest()==v for k,v in PRIOR.items())
    freeze=json.loads((P/'Freeze.json').read_bytes())
    assert all(digest(k)==v for k,v in freeze['files'].items())
    owners=json.loads((P/'Owners.json').read_bytes())
    assert {o['id'] for o in owners}=={'execution','critic','stop_gap'} and len(owners)==3
    assert len({o['file'] for o in owners})==3 and all(o['file'] in freeze['files'] for o in owners)
    S=load('simulate.py')
    B=S['B']
    prior=json.loads((P.parent/'End.json').read_bytes())
    assert B['SLOTS']['First'][0]-prior['closed_ns']>=900*B['N']
    assert prior['closed_ns']<freeze['frozen_ns']<B['SLOTS']['First'][0]
    tests=load('controls.py')
    integration=tests['check']()
    oracle=load('critic/Synthetic.py')['check']()
    sweep=load('stop_gap/test.py')['check']()
    assert sweep['synthetic_cases']==45 and oracle['synthetic']==181
    controls=dict(exit_controls=sweep['synthetic_cases'],independent_controls=oracle['synthetic'],
                  integration=integration,verified=True,orders=0,research_only=True)
    if stage=='preflight':
        return controls
    stamp=B['read']('EntryFreeze.json')
    assert stamp['trial_sha256']==digest('Freeze.json')
    first=B['read']('FirstBook.json',stamp['first_sha256']) if stamp['first_sha256'] else None
    if first:
        assert freeze['frozen_ns']<first['started_ns']<=first['finished_ns']<stamp['frozen_ns']
    assert stamp['frozen_ns']<B['SLOTS']['Second'][0]
    ledger=B['read']('Entries.json',stamp['entries_sha256'])
    assert ledger==B['entries'](first)
    opened=S['run'](first,None,ledger)
    assert all(not c['paper_sales'] and c['exit_credit_usd']=='0.00' for c in opened['cases'])
    validate_paper(opened,ledger)
    predicted=load('critic/check.py')['predict']
    tests['account_check'](opened,predicted(first,None))
    if stage=='entries':
        return dict(controls,entry_checks=48,usable_first=opened['first_usable'])
    end=B['read']('End.json')
    assert end['entry_freeze_sha256']==digest('EntryFreeze.json') and end['orders']==0
    second=B['read']('SecondBook.json',end['second_sha256']) if end['second_sha256'] else None
    if second:
        assert first['status']=='complete' and stamp['frozen_ns']<second['started_ns']
        assert second['started_ns']>=first['finished_ns']+900*B['N']
        assert second['started_ns']<=second['finished_ns']<end['closed_ns']
    else:
        assert not (P/'SecondBook.json').exists()
    final=S['simulate']()
    assert B['encode'](final)==(P/'Result.json').read_bytes()
    validate_paper(final,ledger)
    tests['account_check'](final,predicted(first,second))
    return dict(controls,entry_checks=48,final_checks=48,matched=final['matched_markets'],
                paper_accounts=len(final['cases']),retained_levels=[x['retained_levels'] for x in final['observations']])


if __name__=='__main__':
    sys.dont_write_bytecode=True
    sys.addaudithook(deny)
    stage=sys.argv[1:] or ['final']
    assert len(stage)==1 and stage[0] in ('final','entries','preflight')
    print(json.dumps(verify(stage[0]),sort_keys=True,allow_nan=False))
