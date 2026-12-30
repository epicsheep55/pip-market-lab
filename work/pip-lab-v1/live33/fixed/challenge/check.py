"""Replay routed and baseline synthetic scenarios, asserting complete behavioral parity outside reference."""
from pathlib import Path
from hashlib import sha256
import runpy,json

HERE=Path(__file__).resolve().parent
FIX=HERE.parent
CURRENT={
    'routing/select_preview.py':'355f917fdd44b66b73cfe0ae8a7a100e6f8b525c90657ff5ca9410f2b6ad8c12',
    'routing/proposal/core/pipeline.py':'617848dabbcc18ade1f42f8771e012c7ba5b50df305e52002235238b9542cc67',
    'opportunity/lead/reference_rate.py':'37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4',
    'robustness/v3/data/entry_quotes.py':'bd9841e6da80358092c7f9deeb9c7a84e20f1fb3688f40de7f249062bff7b9e1'}
def lab():
    a=runpy.run_path(str(HERE/'dispatch.py'))
    sel,pipe,proof,guard=CURRENT.keys()
    obj=a['Lab'](FIX/sel,CURRENT[sel],FIX/proof,CURRENT[proof],FIX/guard,CURRENT[guard],
                 wire=a['pinned'](FIX/pipe,CURRENT[pipe]))
    return a,obj

def verify():
    a,s=lab()
    trial=a['trial']
    untouched=('active_build','active_direct','active_order','active_reject','narrow',
        'no_client','mock_token','paper','unknown','pending','ambiguous','connected','wrong_execution',
        'rug','bad_migration','no_sale','stale','halted','full','chart','defer','no_proof',
        'unbound','no_disarm','wrong_cycle','scope_error','stopped','prior_approval',
        'old_pool','ineligible','missing_units','stale_at_start','stalled_before_select')
    parity={}
    for case in dict.fromkeys(untouched):
        old=trial(s,case,proposal=False)
        revised=trial(s,case)
        reads=revised.pop('scope_calls')
        assert old.pop('scope_calls')==0
        assert old==revised,(case,old['status'],revised['status'])
        if case.startswith('active_') or case in ('narrow','connected','unknown','ambiguous','pending','wrong_execution'):
            assert reads==0,case
        parity[case]={'path':old['path'],'review':old['review'],'full':old['full']}
    for amount in (.42,.499999,.500001,1.01):
        old=trial(s,'reference',amount=amount,proposal=False)
        new=trial(s,'reference',amount=amount)
        assert old==new and not new['review']
        parity['amount_'+str(amount)]={'path':new['path'],'review':new['review'],'full':new['full']}
    assert parity['active_build']['path']==parity['active_direct']['path']==['build','build']
    assert parity['active_order']['path']==parity['narrow']['path']==['order','order']
    assert parity['active_reject']['path']==['build']
    for key in ('rug','bad_migration','no_sale','stale','halted','full','chart','defer','no_client'):
        assert not parity[key]['path']
    for key in ('unbound','wrong_cycle','no_disarm','missing_units','stale_at_start','stalled_before_select'):
        assert parity[key]['path']==['order','order'] and parity[key]['review']==0
    positives={}
    for name in ('reference','unfunded','zero_units','reference_spl_bridge'):
        for size in (.50,.75,.82,1.0):
            old=trial(s,name,proposal=False,amount=size)
            valid=trial(s,name,amount=size)
            assert old['path']==['order','order'] and old['full'] and old['review']==0
            assert valid['path']==['build','build'] and valid['full'] and valid['review']==1
            assert valid['proof_rate']==a['RATE'] and valid['choices']==[(size,True,False,a['RATE'],True)]
            assert valid['token']['entry_quote_raw']==old['token']['entry_quote_raw']
            positives[f'{name}/{size}']=valid['token']['entry_quote_raw']
    interrupted={}
    expected={0:('lock_expiry','scope_at_lock','cycle_change','reserved_change','run_change',
                 'occupied','now_connected','unknown_after','stale_wait_entry','stale_mint_wait'),
              1:('entry_refused','timeout','impact','malformed','unexpected_error',
                 'scope_after_entry','scope_before_exit','pool_expiry','stale_wait_exit','stall_boundary'),
              2:('exit_refused','scope_after_exit','stale_finish','pair_timeout')}
    for count,names in expected.items():
        for name in names:
            result=trial(s,name)
            assert result['review']==1 and result['choices']==[(.75,True,False,a['RATE'],True)],name
            assert not result['full'] and result['path']==['build']*count,(name,result['path'])
            assert result['proof_rate'] is None,name
            interrupted[name]=dict(path=result['path'],reason=result['status'])
    # A historical counterexample, using the earlier genuine capture and selector.
    prior=trial(a['Lab'](),'stalled_before_select')
    assert prior['path']==['build'] and prior['review']==1 and not prior['full']
    return dict(inputs=CURRENT,simulated=True,network_calls=0,orders_placed=0,
                parity=parity,positive_amounts=positives,interrupted=interrupted,
                stale_at_selection=dict(late_ns=1,earlier_build_attempts=1,corrected_build_attempts=0,
                                        ordinary_reader_unchanged=True))

if __name__=='__main__':
    r=verify()
    print({k:len(r[k]) for k in ('parity','positive_amounts','interrupted')})
