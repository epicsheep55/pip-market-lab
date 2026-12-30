"""Post-result accounting diagnostic and six-name exclusions. Separate from the primary score."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import json
from datetime import datetime, UTC
from itertools import groupby
from math import floor
from sources import HERE, read, save, require, load, digest, hour, END, SYMBOLS
from replay import PRICES, WINDOWS, play, ranks
from compare import LEAD, LEAD_RECEIPT, OUR_RECEIPT, OUR_SEAL, expanded, equal, FIELDS


def bindings():
    own=json.loads(read(HERE/'Receipt.json',expected=OUR_RECEIPT))
    pre=json.loads(read(HERE/'Seal.json',expected=OUR_SEAL))['method']
    for filename,pin in pre['own'].items():
        read(HERE/filename,expected=pin)
    lead=json.loads(read(LEAD/'Receipt.json',expected=LEAD_RECEIPT))
    return dict(reader_seal=OUR_SEAL, independent_receipt=OUR_RECEIPT, lead_receipt=LEAD_RECEIPT,
                primary=own['files']['Replica.json'], reference=lead['hashes']['Exclusions.json'],
                code={name:digest(read(HERE/name)) for name in ('Supplement.md','supplement.py','compare.py')})


def bound(a):
    rows=a['trades']
    maximum=eligible=0
    for name, cluster in groupby(rows, key=lambda q:q[1]):
        batch=list(cluster)
        if len(batch)>1:
            eligible+=len(batch)
            maximum+=sum(floor(q[5]*q[6])-q[5] for q in batch)
        else:
            maximum+=batch[0][7]
    selected=[r for k,r in enumerate(rows)
              if (k>0 and rows[k-1][1]==r[1]) or (k+1<len(rows) and rows[k+1][1]==r[1])]
    waived=sum(floor(r[5]*r[6])-r[5]-r[7] for r in selected)
    require(len(selected)==eligible and waived==maximum-a['net'] and a['net']<=maximum<=a['gross'],'waiver')
    return dict(eligible=eligible, relief=waived, ceiling=maximum)


def recalculate(raw):
    tape=load()
    names={obj['best_asset'] for obj in raw.values()} - {None}
    require(names<=set(SYMBOLS), 'exclusion membership')
    votes={}
    for excluded in sorted(names):
        panel={name:s for name,s in tape.items() if name!=excluded}
        votes[excluded]=ranks(panel,hour('2024-08'),END)
        require(all(v.n==6 and v.symbol!=excluded for v in votes[excluded].values()),'six eligible symbols')
    result={}
    for key,obj in raw.items():
        phase,case,rule=key.split('/')
        start,stop=map(hour,WINDOWS[phase])
        omitted=obj['best_asset']
        account=None
        if omitted is not None:
            new=play(tape,votes[omitted],start,stop,rule,PRICES[case],trace=True)
            statuses=['overlap' if q[-1]=='busy' else q[-1] for q in new.pop('actions')]
            account={k:new[k] for k in FIELDS}
            account.update(expanded(new,PRICES[case],votes[omitted],statuses))
        result[key]=dict(account=account,excluded=omitted)
    return result


def main():
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'Python 3.12 -B')
    data=bindings()
    if sys.argv[1:]==['seal']:
        require(not (HERE/'SupplementSeal.json').exists(), 'already sealed')
        print(save('SupplementSeal.json',dict(utc=datetime.now(UTC).isoformat(timespec='seconds'), method=data)))
        return
    require(len(sys.argv)==2,'supply supplementary seal')
    spec=json.loads(read(HERE/'SupplementSeal.json',expected=sys.argv[1]))
    require(data==spec['method'],'binding')
    raw=json.loads(read(HERE/'Replica.json',expected=data['primary']))
    bounds={k.removesuffix('/baseline'):bound(a) for k,a in raw.items() if k.endswith('/baseline')}
    require(len(bounds)==15,'number of baseline cases')
    records={'Bound.json':save('Bound.json',bounds)}
    print('Bound.json',records['Bound.json'],flush=True)
    results=recalculate(raw)
    records['Reranks.json']=save('Reranks.json',results,compact=True)
    target=json.loads(read(LEAD/'Exclusions.json',expected=data['reference']))
    equal_count=equal(results,target,'exclusions')
    nonempty={k:o['account'] for k,o in results.items() if o['excluded'] is not None}
    summary={k:dict(omitted=raw[k]['best_asset'],original=raw[k]['net'],fixed_omission=raw[k]['without_asset'],
                    reranked=v['net'],reranked_sales=v['n']) for k,v in nonempty.items()}
    facts=dict(matched_scalar_values=equal_count, reranked=len(nonempty), missing_positive_contributor=len(raw)-len(nonempty),
               six_name_sales=sum(o['n'] for o in nonempty.values()), disagreement_count=0, scenarios=summary)
    records['ExclusionCheck.json']=save('ExclusionCheck.json',facts)
    print('Exclusions',equal_count,len(nonempty),facts['six_name_sales'])
    print('SupplementReceipt.json',save('SupplementReceipt.json',dict(seal=sys.argv[1],files=records)))


if __name__=='__main__':
    main()
