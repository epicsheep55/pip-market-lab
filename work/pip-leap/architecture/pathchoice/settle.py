"""Paired scoring for an already frozen start. A skipped choice counts as cash, an absent sale remains absent."""
from decisions import *
from collections import Counter
def sale(start,row,closing,mark,style):
    side=row['paths'][style]
    require(side['ok'],'selected price')
    if (closing['clock']is None or closing['bank']is None or closing['bank']<=start['bank']
        or not 900<=closing['clock']-start['clock']<=1140):
        return dict(status='time or slot')
    if mark is None:return dict(status='closing mark unavailable')
    result=interior.path(closing,row['asset'],style,True,side['quantity'])
    if not result['available']:return dict(status=result['reason'],pool=result['pool'])
    returned=result['atoms']
    require(result['legs'][0]['gross']==side['quantity']and result['legs'][-1]['dst']=='USDC','sale input')
    fees=F(side['fee'])+fee(COST,mark)
    delta=returned-row['principal']-fees
    return dict(status='priced',proceeds=returned,fees=str(fees),before_storage=str(delta),
                net=str(delta-F(side['deposit'])))
def outcome(start,closing):
    require(start['slot'][1]=='a' and closing['slot']==start['slot'][0]+'b','pair')
    mark=price(closing)
    records=[]
    for row in start['rows']:
        item={k:row[k]for k in ('plan','asset','accounts','principal')}
        records.append(item)
        if row['selected']is None:
            item['status']='missing entry'
            continue
        original=row['selected']
        require(original==pick(row['paths']),'selection changed')
        gated={k:s if row['paths'][s]['passed']else 'hold'for k,s in original.items()}
        result={s:sale(start,row,closing,mark,s)for s in sorted(set(original.values()))}
        item.update(status='compared',sales=result)
        for method,chosen in [('screen',gated),('price_only',original)]:
            nets={}
            for k,s in chosen.items():
                nets[k]='0'if s=='hold'else result[s].get('net')
            difference=None if None in nets.values()else str(F(nets['cash'])-F(nets['tokens']))
            item[method]=dict(choice=chosen,net=nets,difference=difference)
    return dict(slot=closing['slot'],clock=closing['clock'],bank=closing['bank'],
            mark=None if mark is None else str(mark),results=records)

def audit(rows,method):
    size=len(rows)
    regular=[r for r in rows if r['status']=='compared']
    priced=[r[method]for r in regular]
    cash=sum(p['choice']['tokens']==p['choice']['cash']=='hold'for p in priced)
    diverge=sum(len(set(p['choice'].values()))>1 and 'hold'in p['choice'].values()for p in priced)
    same=sum(p['choice']['tokens']==p['choice']['cash']!='hold'for p in priced)
    switched=sum(len(set(p['choice'].values()))>1 and 'hold'not in p['choice'].values()for p in priced)
    require(same+switched+cash+diverge==len(regular),'totals')
    complete=[p for p in priced if p['difference']is not None]
    changes=[F(p['difference'])for p in complete]
    skipped=Counter()
    for r in regular:
        for s in set(r[method]['choice'].values())-{'hold'}:
            note=r['sales'][s]['status']
            if note!='priced':skipped[note]+=1
    def mean(xs):
        return str(sum(xs,F())/len(xs))if xs else None
    details={}
    for role in RULES:
        comparable=[F(p['net'][role])for p in complete]
        priced_actual=[p for p in priced if p['choice'][role]!='hold'and p['net'][role]is not None]
        details[role]=dict(attempt=sum(p['choice'][role]!='hold'for p in priced),
           completed=len(priced_actual),gains=sum(F(p['net'][role])>0 for p in priced_actual),
           losses=sum(F(p['net'][role])<0 for p in priced_actual),mean=mean(comparable))
    if changes:require(F(details['cash']['mean'])-F(details['tokens']['mean'])==F(mean(changes)))
    return dict(attempts=size,entry=len(regular),missing_entry=size-len(regular),missing_sale=len(regular)-len(changes),
           missing=dict(skipped),both_hold=cash,one_hold=diverge,same=same,different=switched,
           paired=len(changes),better=sum(x>0 for x in changes),worse=sum(x<0 for x in changes),
           equal=changes.count(F()),mean=mean(changes),without_high=mean(sorted(changes)[:-1]),by_rule=details)
