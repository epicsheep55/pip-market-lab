"""Compare disclosure, repeated-purchase fee bound and matched endpoint diagnostics."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from datetime import datetime
from itertools import groupby
import json
from compare import equal
from sources import HERE, require, save, read

LEAD_RESULT = '6fadff7cefdf0ae781d5f21ad342a944782b0b9f0d1b1ccd23c4ba1d4076a067'
PINS = {
    'Replica.json':'141846c9b6d84d65bb51799fd1e33eacab8b1d591b6012b67373132028a5108a',
    'Bound.json':'f39bfec6b975346e3b9ede8355295a4130bd0dd270d7dbd1fe5186bfbe57bf3d',
    'Displacement.json':'33ad51c05aa4d403d9a60ac63b9ca9b46f90c31a7c262a4dbc3d7193a4908c0c'}


def epoch(iso):
    return int(datetime.fromisoformat(iso).timestamp())


def main():
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'Python 3.12 -B')
    ours={key:json.loads(read(HERE/key,expected=pin)) for key,pin in PINS.items()}
    lead=json.loads(read(HERE.parent/'FeeRelief.json',expected=LEAD_RESULT))
    rebuilt={}
    for key,metric in ours['Bound.json'].items():
        b=ours['Replica.json'][key+'/baseline']
        d=ours['Displacement.json']['comparisons'][key]
        waived=[]
        for _,batch in groupby(enumerate(b['trades']),key=lambda pair:pair[1][1]):
            indices=[i for i,v in batch]
            if len(indices)>=2:
                waived.extend(indices)
        matches=[]
        for m in d['outer_time_matches']:
            matches.append(dict(first_entry=epoch(m['first_entry']),first_sale=epoch(m['first_sale']),
                                next_entry=epoch(m['repurchase']),final_sale=epoch(m['final_sale']),
                                seconds_exposed_in_gap=m['baseline_gap_hours']*3600,symbol=m['symbol'],
                                nets=m['net'],net_delta=m['net_change'],gross_delta=m['gross_change'],
                                saved=m['charges_saved']))
        detail={name:d[name] for name in ['matched_count','matched_gross_change','matched_net_change',
                                           'matched_charges_saved','other_net_change','net_change']}
        rebuilt[key]=dict(**metric, **detail, charges=b['gross']-b['net'],n=b['n'], net=b['net'],
                          waived_indices=waived, matched=matches)
    result=dict(lead=LEAD_RESULT,independent=PINS, comparisons=len(rebuilt), scalar_values=equal(rebuilt,lead,'fees'),
                waived_scenario_rows=sum(len(item['waived_indices']) for item in rebuilt.values()),
                matched_scenario_pairs=sum(len(item['matched']) for item in rebuilt.values()),disagreements=0)
    print(save('FeeAgreement.json',result))
    print({k:v for k,v in result.items() if isinstance(v,int)})


if __name__=='__main__':
    main()
