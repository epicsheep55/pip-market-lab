"""Record initial synthetic counterexamples. Never invokes the study reader or publisher."""
import copy, hashlib, json, sys
from collections import Counter
from pathlib import Path

HOME=Path(__file__).resolve().parent
LAB=HOME.parents[1]
STUDY=LAB/'screen_size'
sys.path.insert(0,str(STUDY))
import measure
prices=measure.prices
lots=measure.lot

def probe():
    sample=dict(at=5,approved=False,yes=set(),clean=True,proposed=700000,denomination='direct',quote_kind='missing',lot=None)
    baseline=prices.count_groups(measure.day.reader,{1:[sample]},0,7200,Counter())
    measure.validate(baseline)
    observed={}
    for label,key,value in [('zero_gap','gap_ceiling',0),('one_second_gap','gap_ceiling',1),
                            ('approval_without_pool','approvals',1),('extra_periods_impossible_gap','periods',10)]:
        candidate=copy.deepcopy(baseline)
        candidate['scan'][key]=value
        try: measure.validate(candidate)
        except ValueError: observed[label]='rejected'
        else: observed[label]='accepted'
    candidate=copy.deepcopy(baseline)
    candidate['groups']['first']['profiles']['170_both'].update(parity={'changed_stop':1},tickets_unchanged={})
    try: measure.validate(candidate)
    except ValueError: observed['impossible_parity']='rejected'
    else: observed['impossible_parity']='accepted'
    row=dict(at=10,amount=.42,plan=dict(amount=.70,gas_usd=.003), evidence=dict(quote_full=True,
       quote_status='verified',pair='P',quote_pool='P',mint='X',quote_mint_in_scope='X',dex_id='pumpswap',
       quote_at=8,exit_quote_at=9,entry_quote_raw=700000,tokens_quote_raw=10,return_quote_raw=699999,
       quote_usdc_price=1.,impact_pct=.1,mint_decimals=6))
    data=prices.decorate(row,lambda x:lots.item(lambda _:dict(pool=('X','P','U','pumpswap','token')),x),{'U':'direct'})
    observed['contradictory_summary_amount']=data['quote_kind']
    return dict(study={n:hashlib.sha256((STUDY/n).read_bytes()).hexdigest() for n in ('measure.py','prices.py','Plan.md','test.py')},
                synthetic_only=True,verdicts=observed)
if __name__=='__main__':
    packet=(json.dumps(probe(),sort_keys=True,indent=2)+'\n').encode()
    if sys.argv[1:]==['record']:
        with (HOME/'Initial.json').open('xb') as f: f.write(packet)
    print(packet.decode())

