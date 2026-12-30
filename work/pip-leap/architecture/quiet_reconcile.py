"""Check independent pre-release results against the frozen monthly study."""
from quiet import *
import csv
SRC=ROOT.parent/'director'
def grab(f):return list(csv.DictReader((OUT/f).read_text().splitlines()))
def audit_raw():
    import quiet_audit as raw
    return raw.audit()['mismatches']

def audit():
    code=(ROOT/'quiet-code.json').read_bytes()
    require(dig(code)=='0c446d3b829476fdaceb233fbf70695db50cd3ef228e4fbd68489214c56a79b3')
    for k,v in json.loads(code)['sources'].items():require(dig((ROOT/k).read_bytes())==v,k)
    second=(SRC/'quiet-verification.json').read_bytes()
    require(dig(second)=='b1d82950a35260b1187c9c4cab4f1ff749f04e0ef3d9f0f5291b8bb0522fbb22')
    first=(OUT/'Quiet-results.json').read_bytes()
    require(dig(first)=='c3048f28d3f2473c29ed194914e284c254ce0fe1acbed51435cd305dbb5d394e')
    independent=json.loads(second)['windows']
    records={(r['window'],r['case'],r['rule']):r for r in grab('Accounts.csv')}
    require(len(records)==320)
    sales=defaultdict(list)
    for row in grab('Sales.csv'):sales[row['window'],row['case'],row['rule']].append(row)
    skipped=defaultdict(list)
    for row in grab('Skipped.csv'):skipped[row['window'],row['case']].append(row)
    names=dict(quiet='candidate',seven='basket',cash='cash')
    errors=Counter(); examples={};counts=Counter();conventions=Counter()
    def verify(a,b,field,key):
        counts[field]+=1
        if a!=b:
            errors[field]+=1;examples.setdefault(field,(key,str(a)[:135],str(b)[:135]))
    for key,x in records.items():
        w,c,z=key
        window=(w[5:]+'_common') if w.startswith('same_')else w+'_full'
        tag={'no_cost':'zero','primary':'primary','fifty_bp':'high','sol_stress':'adverse'}[c]
        g=independent[window][tag]
        if z=='cash':
            verify(int(x['terminal']),g['cash'],'account',key);continue
        if z in names:other=g[names[z]]
        else:
            for start,group in (('hold_','passive'),('calendar','rotating'),('shift','shifted')):
                if z.startswith(start):
                    other=g[group][z[len(start):]];break
            else:raise ValueError('unknown control')
        verify(int(x['terminal']),other['end'],'account',key)
        verify(int(x['net']),other['net'],'change',key)
        if z=='seven':
            verify([int(t['principal'])for t in sales[key]],other['principal_parts'],'basket parts',key)
            continue
        verify(x['choices'].split(),other['positions'],'targets',key)
        verify(int(x['max_loss']),other['drawdown'],'drawdown',key)
        verify([int(x[i])for i in ('first','second')],other['halves'],'split periods',key)
        verify(sum(int(t['hours'])for t in sales[key]),other['exposure'],'time exposed',key)
        by_asset=Counter()
        for sale in sales[key]:by_asset[sale['asset']]+=int(sale['profit'])
        for col,other_col,best in (
            ('without_best','net_ex_best',max(int(s['profit'])for s in sales[key])),
            ('without_best_asset','net_ex_name',max(by_asset.values()))):
            verify(int(x[col]),int(x['net'])-best,col,key)
            verify(other[other_col],other['net']-max(0,best),'gains_only_'+col,key)
            if int(x[col])!=other[other_col]:
                require(best<0,'unresolved exclusion mismatch')
                conventions['all_negative_'+col]+=1
        for left,right in [('closed' ,'sales'),('positive','positive'),('subminimum','below_minimum'),('stopped','stops')]:
            verify(int(x[left]) if x[left] else None,other[right],left,key)
        verify(len(sales[key]),len(other['trades']),'count',key)
        total=OPENING
        for row,t in zip(sales[key],other['trades']):
            total+=int(row['profit'])
            data=[row['asset'],row['entry'],row['sale'],row['reason'],int(row['principal']),int(row['profit']),total]
            ref=list(t)
            require(ref[3]in ('low','end','switch'))
            if ref[3]in ('low','end'):
                from datetime import timedelta
                conventions['bar_start_'+ref[3]]+=1
                ref[2]=(datetime.fromisoformat(ref[2])+timedelta(hours=1)).strftime('%Y-%m-%d %H:%M')
                if ref[3]=='end':ref[3]='final'
            verify(data,ref,'single-asset sales',key)
        if z=='quiet':
            verify(len(skipped[w,c]),len(g['omissions']),'skipped count',key)
            for y,alt in zip(skipped[w,c],g['omissions']):
                verify([int(y['net']),y['omitted_buy']=='True'],alt,'removed entries',key)
    return dict(raw=audit_raw(),conventions=conventions,counts=counts,mismatches=errors,first_mismatch=examples,primary=dig(first),independent=dig(second))
if __name__=='__main__':
    out=audit()
    print(out['conventions'],out['counts'],out['mismatches'],str(out['first_mismatch'])[:650])
    if not out['mismatches']:write_once(OUT/'Matched.json',compact(out))
