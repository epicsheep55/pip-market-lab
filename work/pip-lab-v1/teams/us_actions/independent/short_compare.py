"""Join every raw quote, daily mark, monthly snapshot, account and sleeve independently."""
from pathlib import Path
from fractions import Fraction as Q
import csv,io,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from short_replay import run,FIELDS
from market_source import runtime,digest,safe,obj,check,encode,write_or_check
HOME=HERE.parent/'recent'
PINS={'ShortReview.json':'6eaf107a3139442d47965637d92c19f86be4f85e4c31cf6a66f97a5a5095b8f0',
      '../recent/Replay.json':'d42cb46e1ab23f78b9e074f0f7404627a0777be85a085a857eae659fe1dff354'}
KEYS={'LocalInputs':2,'Ledger':6,'Components':4,'Monthly':4,'Marks':4}
def parse(k,raw):
    lines=csv.reader(io.StringIO(raw.decode('ascii')),strict=True)
    fields=FIELDS[k].split(',')
    check(next(lines)==fields,'columns')
    index={}
    i=KEYS[k]
    for parts in lines:
        check(len(parts)==len(fields),'width')
        key=tuple(parts[:i])
        check(key not in index,'duplicate')
        index[key]=dict(zip(fields[i:],[Q(v)if v else ''for v in parts[i:]],strict=True))
    return index
def differences(kind,a,b):
    issues=[]
    for key in sorted(set(a)|set(b)):
        if key not in a or key not in b:
            issues.append([kind,key,'unmatched key'])
            continue
        for field,left in a[key].items():
            right=b[key][field]
            if field=='drawdown_fraction' and abs(left-right)<Q(1,10**62):continue
            if left!=right:issues.append([kind,key,field,str(left),str(right)])
    return issues
def summaries(table,short,external):
    q=[]
    check({k:v for k,v in external.items() if k!='cases'}==dict(cash_net=0,covered_from=short['start'],covered_until=short['partial_end'],
        monthly_reference=4000,real_orders=0,sessions=short['raw_sessions'],simulations_share_one_history=True,
        six_full_reference=24000,uses_only_original_source_for_quotes=True,withdrawals=0),'summary context')
    check(len(external['cases'])==16,'cases')
    visited=set()
    n=0
    for x in external['cases']:
        keys=x['path'],str(x['capital']),str(x['bp'])
        check(keys not in visited,'case keys')
        visited.add(keys)
        d=short['accounts']['_'.join(keys)]
        r=table['Ledger'][keys+('recent',short['start'],short['partial_end'])]
        peak=max(a['drawdown_fraction']for k,a in table['Marks'].items() if k[:3]==keys)
        closed=sum(a['exit_value']-a['entry_value']for k,a in table['Components'].items() if k[:3]==keys)
        numbers={'after_sale':r['sale'],'claim':r['unpaid'],'economic_value':r['end_value'],'fees_and_adverse':Q(d['entry_fees'])+Q(d['exit_fees']),
           'idle':r['initial_cash'],'invested':x['capital']-r['initial_cash'],'largest_drawdown_dollars':r['drawdown'],
           'largest_drawdown_fraction':peak,'modeled_exits':d['sales'],'months_negative':r['loss_months'],
           'months_over_or_equal_4000':r['hits'],'net_including_claims':r['net'],'partial_december_net':d['net_partial'],
           'proceeds':r['proceeds'],'six_full_months_final':x['capital']+Q(d['net_full']),'six_full_months_net':d['net_full'],
           'three_sleeves_net_before_friction':closed,'worst_month':r['worst_month']}
        others={'start':short['start'],'end':short['partial_end'],'inventory':[int(r[s])for s in ('spy','nvda','googl')],
                'peak_decline_low_day':d['fall_low_date']}
        check(set(numbers)|set(others)|{'path','capital','bp'}==set(x),'all summary fields')
        for k,v in numbers.items():
            gap=abs(Q(x[k])-Q(v))
            if gap and not (k=='largest_drawdown_fraction' and gap<Q(1,10**62)):
                q.append(['summary',keys,k,str(x[k]),str(v)])
        for k,v in others.items():
            if x[k]!=v:q.append(['summary',keys,k,str(x[k]),str(v)])
        n+=len(x)
    return n,q
def main():
    runtime()
    for f,h in PINS.items():check(digest(safe((HERE/f).resolve()))==h,'pin '+f)
    evidence=obj(safe(HOME/'Replay.json'))
    for f,h in evidence.items():check(digest(safe(HOME/f))==h,'lead output '+f)
    short,items=run()
    short['outputs']={k:digest(b)for k,b in items.items()}
    check(encode(short)==safe(HERE/'ShortReview.json'),'independent replay')
    outputs={}
    mismatches=[]
    table={}
    checks=0
    for k,b in items.items():
        check(b==safe(HERE/('Short'+k+'.csv')),'local export')
        mine=parse(k,b)
        lead=parse(k,safe(HOME/(k+'.csv')))
        table[k]=mine
        result=differences(k,mine,lead)
        mismatches+=result
        outputs[k]=dict(rows=len(mine),all_fields=len(mine)*len(FIELDS[k].split(',')),key_fields_per_row=KEYS[k],differences=len(result))
        first=next(iter(lead))
        for field in lead[first]:
            fake={first:{**lead[first],field:Q(1,1000000)+(lead[first][field] or 0)}}
            check(len(differences(k,{first:mine[first]},fake))>=1,'alteration')
            checks+=1
        check(differences(k,mine,{key:v for key,v in lead.items()if key!=first}),'omission')
        checks+=1
    fields,issues=summaries(table,short,obj(safe(HOME/'Summary.json')))
    mismatches+=issues
    report=dict(pins=PINS,script=digest(safe(Path(__file__))),tables=outputs,all_csv_fields_including_keys=sum(x['all_fields']for x in outputs.values()),
        all_csv_rows=sum(x['rows']for x in outputs.values()),account_summary_fields=fields,mutations_rejected=checks,
        all_dollar_values_compared_exactly=True,dimensionless_drawdown_tolerance='1e-62',mismatches=len(mismatches),examples=mismatches[:10])
    print(write_or_check('ShortMismatch.json' if mismatches else 'ShortMatch.json',encode(report)))
    print(report)
    check(not mismatches,'disagreement')
if __name__=='__main__':main()
