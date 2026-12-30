"""Post-seal comparison against the lead. Independent account records are read-only."""
import sys
import json
from pathlib import Path
from collections import Counter
from datetime import datetime, UTC
from bisect import bisect_left
sys.path.insert(0,str(Path(__file__).resolve().parent))
from sources import HERE, END, require, read, save, digest, encoded, load, hour
from replay import WINDOWS, INITIAL, PRICES, ranks, play

LEAD = HERE.parent
LEAD_RECEIPT = '8e8539855deebefb69cf0a313154780e701d6bd6eb7b3103f6625c42c5e55bab'
LEAD_SEAL = '12c961a1f75ea35e011b6db10f0de4ee0f67e361954c0ef1f912961dd55d5133'
OUR_RECEIPT = '333e0138499ba2efea09fbd1ac623b68defc6749452102d9b806376ac3680380'
OUR_SEAL = 'b5dca719766f68a91e0548263f5027750f0e15e297e476b53787635cb4dbe24d'
FIELDS = ('trades draw marked_draw principal_hours sol best_asset best_id without_best without_asset '
          'net gross reviews signals too_small overlap late').split()


def equal(a,b,path):
    require(type(a) is type(b), 'type ' + path)
    if isinstance(a,dict):
        require(a.keys()==b.keys(),'fields '+path)
        return sum(equal(a[k],b[k],path+'/'+k) for k in a)
    if isinstance(a,list):
        require(len(a)==len(b), 'length '+path)
        return sum(equal(c,d,path+'/'+str(i)) for i,(c,d) in enumerate(zip(a,b,strict=True)))
    require(a==b,'value '+path)
    return 1


def disjoint(rows):
    # Maximum number of mutually disjoint lookback-through-exit intervals by interval scheduling.
    ordered = sorted((r[0]-168*3600, r[3]) for r in rows)
    ends = [end for _,end in ordered]
    dp = [0]
    for i,(start,end) in enumerate(ordered):
        candidates = bisect_left(ends,start,0,i)
        dp.append(max(dp[-1],1+dp[candidates]))
    return dp[-1]


def omitted(our, key, rate):
    om = our['omission_' + key]
    count = change = 0
    cash = INITIAL
    for r in our['trades']:
        if (key=='sale' and r[0]==our['best_id']) or (key=='asset' and r[1]==our['best_asset']):
            continue
        amount = rate.size(cash)
        if amount:
            count += amount < 620_000
            cash += rate.result(amount, r[6])
    require(cash==INITIAL+om['net'], 'omission arithmetic')
    return dict(blocked=om['too_small'], resized=om['resized'], net=om['net'], omitted=om['deleted'],
                sales=om['n'], smaller=count)


def expanded(our, rates, votes, statuses):
    rows = our['trades']
    spent = Counter(datetime.fromtimestamp(r[2],UTC).strftime('%Y-%m') for r in rows)
    months = []
    for name,m in sorted(our['monthly'].items()):
        months.append(dict(month=name, before=m['opening'], settled=m['end'], available=m['cash_end'],
                           open_debit=m['open_cost'], buys=spent[name], sales=m['n'], debits=m['debits'],
                           credits=m['credits'], net=m['net']))
    duration = [(r[3]-r[2])//3600+(r[4]=='stop') for r in rows]
    ext = []
    for r,repeat in zip(rows,our['extensions'],strict=True):
        graces=0
        entered = votes[r[0]//3600]
        for k in range(repeat):
            t = r[0]//3600 + 24 + 6*k
            signal = votes[t]
            if signal.symbol != r[1] or signal.branch != entered.branch:
                previous = votes[t-6]
                require(signal.branch != -entered.branch and previous.symbol==r[1] and
                        previous.branch==entered.branch,'extension without support')
                graces += 1
        ext.append([repeat,graces])
    fixed = 2*rates.fee*len(rows)
    summary = {k:our[k] for k in ('n','reasons','credits','debits','stops','worst_loss')}
    return dict(**summary,asset_removal=omitted(our,'asset',rates), sale_removal=omitted(our,'sale',rates),
                best_sale=max([0]+[q[7] for q in rows]), by_name=dict(Counter(q[1] for q in rows)),
                cash_reference=INITIAL, closed_net=our['net'], disjoint_spans=disjoint(rows), end=INITIAL+our['net'],
                extended_lots=sum(n>0 for n,_ in ext), extended_steps=sum(n for n,_ in ext),
                grace_steps=sum(n for _,n in ext), extensions=ext, fixed=fixed, longest=max(duration,default=0),
                months=months, net_by_asset=our['asset_net'], ordered=len(rows),
                proportional=our['gross']-our['net']-fixed, risk_hours=sum(duration), smaller=sum(q[5]<620_000 for q in rows),
                statuses=statuses, unreached=0, unresolved=None, wins=sum(q[7]>0 for q in rows))


def decision(b,p):
    checks = {
        'pricing': p['missing_entry']==0 and p['net'] is not None,
        'funding': not(p['too_small'] + p['omission_sale']['too_small'] + p['omission_asset']['too_small']),
        'hundred': p['n'] >= 100,
        'cash': p['net'] > 0,
        'sol': p['net'] > p['sol'],
        'no_best': p['without_best'] > 0,
        'no_asset': p['without_asset'] > 0,
        'fewer': p['n'] < b['n'],
        'cheaper': p['gross']-p['net'] < b['gross']-b['net'],
        'improved': p['net'] > b['net'],
        'draw': p['draw']<=b['draw'],
        'marked': p['marked_draw']<=b['marked_draw'],
        'worst': p['worst_loss']<=b['worst_loss'],
        'exposure': p['principal_hours']<=b['principal_hours']
    }
    return checks


def grouped(old,new):
    # Find prior purchases using chronological bisection instead of scanning until the first overlap.
    a = {t[0]:t for t in old['trades']}
    b = {t[0]:t for t in new['trades']}
    dates = sorted(b)
    pairs=[]
    totals={}
    for t in sorted(a.keys() | b.keys()):
        prev = None
        if t not in a:
            group='persist_only'
        elif t in b:
            group='common' if a[t][3]==b[t][3] else 'changed_sale'
        else:
            group='other_baseline_only'
            index=bisect_left(dates,t)-1
            if index>=0 and b[dates[index]][3]>=t:
                prev=dates[index]
                if t > b[prev][2]+24*3600:
                    group='blocked_same' if a[t][1]==b[prev][1] else 'blocked_other'
        x=a[t][7] if t in a else None
        y=b[t][7] if t in b else None
        pairs.append([t,(a.get(t) or b[t])[1],group,x,y,prev])
        v=totals.setdefault(group,dict(count=0,baseline=0,persist=0,delta=0))
        v['count']+=1
        v['baseline']+=x or 0
        v['persist']+=y or 0
        v['delta']=v['persist']-v['baseline']
    return pairs,totals


def compare():
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'Python 3.12 -B')
    ours = json.loads(read(HERE/'Receipt.json', expected=OUR_RECEIPT))
    lead = json.loads(read(LEAD/'Receipt.json', expected=LEAD_RECEIPT))
    require(lead['method']==LEAD_SEAL and ours['seal']==OUR_SEAL,'seal')
    original_method=json.loads(read(HERE/'Seal.json', expected=OUR_SEAL))['method']
    read(LEAD/'Seal.json', expected=LEAD_SEAL)
    for name,pin in original_method['own'].items():
        read(HERE/name,expected=pin)
    own=lambda name: json.loads(read(HERE/name,expected=ours['files'][name]))
    theirs=lambda name:json.loads(read(LEAD/name,expected=lead['hashes'][name]))
    raw=own('Replica.json')
    traces=own('Checks.json')['review_traces']
    sensitivity=own('Sensitivity.json')
    accounts=theirs('Accounts.json')
    require(accounts.keys()==raw.keys() and len(raw)==30, 'full set')
    required = supplementary = sale_rows = months = checked_dispositions = 0
    cases={}
    for key,v in raw.items():
        a=accounts[key]
        required += equal({k:v[k] for k in FIELDS},{k:a[k] for k in FIELDS},key)
        sale_rows += len(v['trades'])
    # Additional scope. Regenerate votes and review dispositions with the sealed reader.
    tape=load()
    votes=ranks(tape,hour('2024-08'),END)
    rebuilt=[[t*3600,r.symbol,r.branch,r.n,r.up] for t,r in votes.items()]
    forecasts=equal(rebuilt,theirs('Signals.json'),'forecasts')
    for key,v in raw.items():
        name,case,rule=key.split('/')
        a=accounts[key]
        start,stop=map(hour,WINDOWS[name])
        rate=PRICES[case]
        record=play(tape,votes,start,stop,rule,rate,trace=True)
        actions=record.pop('actions')
        equal(v,record,key+' repeat')
        require(digest(encoded(actions,True))==traces[key],'disposition hash')
        statuses=['overlap' if r[-1]=='busy' else r[-1] for r in actions]
        extra=expanded(v,rate,votes,statuses)
        require(not (set(extra) & set(FIELDS)), 'no double count')
        count=equal(extra,{k:a[k] for k in a if k not in FIELDS},key+'/extra')
        months+=len(extra['months'])
        checked_dispositions+=len(actions)
        supplementary+=count
        cases[key]=dict(sale_rows=v['n'],required_scalars=9*v['n']+len(FIELDS)-1,other_scalars=count)
    pairs=decisions=0
    comparisons=theirs('Comparisons.json')
    for key,old in sensitivity.items():
        b,p=[raw[key+'/'+rule] for rule in ('baseline','persist')]
        matched,groups=grouped(b,p)
        tests=decision(b,p)
        flat=(b['n']-p['n'])*2*PRICES[key.split('/')[1]].fee
        expected=dict(delta=old['net_change'], gross_delta=old['gross_change'], charges_saved=old['fee_saving'],
                      checks=tests, pass_all=all(tests.values()), fixed_saved=flat,
                      variable_saved=old['fee_saving']-flat,pairs=matched,groups=groups)
        decisions+=equal(expected,comparisons[key],key+'/effects')
        pairs+=len(matched)
    result=dict(lead_receipt=LEAD_RECEIPT, independent_receipt=OUR_RECEIPT,
                lead_hash=lead['hashes']['Accounts.json'], independent_hash=ours['files']['Replica.json'],
                primary_accounts=len(raw), required_fields=FIELDS, required_scalars=required, sale_rows=sale_rows,
                other_account_scalars=supplementary, month_rows=months, review_dispositions=checked_dispositions,
                unique_reviews=len(rebuilt), forecast_scalars=forecasts, comparison_paths=len(sensitivity),
                comparison_scalars=decisions, paired_or_displaced_entries=pairs, cases=cases, disagreements=0,
                scope='Main 30 ledgers, all their fields, all signals, and 15 comparisons. Reranked removals outside scope.')
    print(save('Agreement.json',result))
    print({k:v for k,v in result.items() if isinstance(v,int)})


if __name__=='__main__':
    compare()
