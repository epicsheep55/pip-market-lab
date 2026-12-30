"""Compare two separate ratings and reconstruct calendar holds. No external calls."""
from weekly import *
from math import isclose
REF='c1a578f3d7835fcbffc02387fbdb86788fb888b5a5c5dcf9e7901693a8e07a75'
OURS='6656a8ff9ba50bd1f4eace5468c824a4fb8e8cd0cde00caf4944f86ebb945826'
def confirm(obs,mine,theirs):
    checks=Counter();summary={}
    def same(x,y,key):
        if isinstance(x,(float,Q)):
            yes=isclose(x,float(Q(y)),abs_tol=1e-11,rel_tol=1e-13)
        else:
            yes=type(x)==type(y) and x==y
        if not yes:raise ValueError((key,x,y))
        checks[key]+=1
    same(mine['archive'],FILE,'archive')
    same(theirs['source'],FILE,'archive')
    same(mine['design'],DESIGN,'archive')
    same(theirs['design'],DESIGN,'archive')
    same(sorted(mine['panels']),sorted(SYMBOLS),'panels')
    same(sorted(theirs['panels']),sorted(SYMBOLS),'panels')
    same(mine['dates'],obs['dates'],'calendar')
    for name,assets in SYMBOLS.items():
        base=obs['raw'][name]
        state=mine['panels'][name];other=theirs['panels'][name]
        rows=state['events'];raw=other['rows']
        same(len(rows),74,'events');same(len(raw),76,'events')
        same([r['index']for r in rows],list(range(3,77)),'calendar')
        same([r['i']for r in raw],list(range(1,77)),'calendar')
        same(dict(Counter(r['status'] for r in raw)),other['status'],'events')
        for i,rec in enumerate(raw,1):
            same(rec['at'],obs['dates'][i][:10],'calendar')
            missing=[a for a in assets if not (base[a][i-1]['open0'] and base[a][i]['before'])]
            same(sorted(missing),sorted(rec['missing']),'availability')
            if i<=2:
                same(rec['status'],'warmup','state');continue
            row=rows[i-3]
            same(row['index'],rec['i'],'calendar')
            same(row['half'],1+int(i>39),'calendar')
            same({'incomplete_ranking':'history','missing_price':'price','complete':'priced'}[row['state']],rec['status'],'state')
            same(row.get('gaps',[]),sorted(rec['absent_history']),'availability')
            if row['state']=='incomplete_ranking':continue
            same(row['pair'],rec['leaders'],'leaders')
            if row['state']=='missing_price':
                same([a for a in row['pair'] if not(base[a][i]['open1'] and base[a][i+1]['open1'])],rec['missing_trade'],'availability')
                continue
            same(row['skips'],rec['repeat'],'skips')
            for model in COSTS:
                key='one_allowance' if model=='single' else model
                same(row['profits'][model],rec['gains'][key],'gain_pairs')
        tables={}
        for model in COSTS:
            key='one_allowance' if model=='single' else model
            ratings=state['models'][model];control=other['controls'][key]
            for window,their in zip(['all','first','second'],[control,*control['halves']],strict=True):
                ours=ratings[window]
                for field,k in [('n','priced'),('base','mean_original'),('remaining','mean_skipping'),('effect','effect'),
                                ('expected','expected'),('excess','excess'),('skips','repeats'),('random_choices','uniform_schedules')]:
                    same(ours[field],their[k],'control')
                same(ours['controls']['counts']['starts'],their['mixed'],'control')
            allr=ratings['all']
            same(allr['best'],control['best_removed']['i'],'omit')
            same(allr['removing_best'],control['best_removed']['effect'],'omit')
            same(sorted(allr['omit']),sorted(control['muted']),'omit')
            for a,x in allr['omit'].items():same(x,control['muted'][a],'omit')
            for x,y in [('counts','group'),('pair','pair'),('block','pair_half')]:
                c=allr['controls'][x];v=control['matching'][y]
                for field,k in [('starts','opportunities'),('overlap','overlap'),('possibilities','schedules'),('residual','residual'),('variance','variance')]:
                    same(c[field],v[k],'strata')
                byid={r['label']:r for r in v['strata']}
                same(len(c['strata']),len(byid),'strata')
                for cell in c['strata']:
                    label=cell['stratum']
                    if x=='block':label=label[-1]+'/'+label[:-3]
                    for field,k in [('starts','rows'),('skipped_first','repeatA'),('possible','schedules'),('residual','residual'),('variance','variance')]:
                        same(cell[field],byid[label][k],'strata')
            # The design uses the two scheduled endpoints even if the last scored week is absent.
            # The earlier weekly.json hold sensitivity used first/last complete weeks instead.
            h={a:proceeds(base[a][3]['open1'],base[a][77]['open1'],model) for a in assets}
            amount=Q(sum(h.values()),6)
            same(amount,other['held_once'][key],'calendar_hold')
            tables[model]={'common_hold':float(amount),'complete_hold':state['hold'][model]['mean'],'common_by_asset':h}
        summary[name]=tables
    return dict(fields=dict(checks),checks=sum(checks.values()),sensitivity=summary)

def actual(home=D,folder=HERE):
    a=folder/'weekly.json';b=home/'weekly-results.json'
    check(digest(a)==OURS and digest(b)==REF,'source integrity')
    o=source(home)
    x=json.loads(a.read_bytes());y=json.loads(b.read_bytes())
    return o,x,y,confirm(o,x,y)
if __name__=='__main__':
    o,x,y,z=actual()
    print(z['checks'],z['fields'])
    for k,v in z['sensitivity'].items():print(k,v['primary'])
