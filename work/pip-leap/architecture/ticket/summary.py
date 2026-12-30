"""Offline summary and consistency checks. Source reviews are represented by counts only."""
from storage_proof import BASE,strict,bytesof,dig,need
import fit
from test_fit import compare
TICKET='9dbf2adaab5e4dc67db77022bc576e35d9d1ee9f3676179be171d861dbff883c'
FIRST='15f8c0c90e18ff27770544ce6030b415a7be7f4a6dc7a2a718463e16eebd6710'
def count(obj):
    need(type(obj)is int and 0<=obj<10**7,'count')
    return obj
def ticket(letter):
    path=BASE/('ticket-'+letter+'.json')
    if letter=='a':need(dig(path)==FIRST,'first period')
    data=strict(bytesof(path))
    need(data['design']==TICKET and data['period']==letter,'ticket link')
    need(set(data['groups'])=={'aligned','all'},'comparison groups')
    need(data['groups']['all']['n']==data['total'],'review count')
    need(data['groups']['aligned']['n']<=data['total'],'overlap')
    for name,series in data['groups'].items():
        totals={};same=0
        def pair(key):
            a,b=key.split('-')
            need(a.isdigit() and 1<=int(a)<=1000000 and int(b)in fit.TARGETS,'ticket')
            return a,b
        for key,n in series['matches'].items():
            a,b=pair(key)
            totals[b]=totals.get(b,0)+count(n)
            if a==b:same+=n
        unknown=count(series['flags'].get('missing_size',0))
        need(sum(totals.values())+unknown==count(series['n'])==sum(map(count,series['desired'].values())),'mix totals')
        need(all(series['desired'][t]>=n for t,n in totals.items()),'split')
        f=series['flags']
        need(same==f.get('size_matched',0),'planned')
        checked=sum(map(count,series['cost_pairs'].values()))
        need(checked<=series['outcome'].get('cost',0)==f.get('checked',0)+f.get('unverified',0),'cost only')
        for key,n in series['cost_pairs'].items():need(n<=series['matches'][key],'subset')
        need(sum(map(count,series['outcome'].values()))==series['n'],'route totals')
        need(set(series['cases'])==set(fit.MARKS),'marks')
        for tag,c in series['cases'].items():
            need(0<=c.get('same_check',0)<=c.get('cost_check',0)<=checked,'cost results')
            need(all(0<=c.get(str(d),0)<=c.get('same_check',0)for d in (0,767350,1521825)),'cost and size')
    return data
def rollup(cuts,group):
    rows=[z['groups'][group]for z in cuts]
    keys=sorted(set().union(*(set(x['matches'])for x in rows)))
    pairs={k:sum(x['matches'].get(k,0)for x in rows)for k in keys}
    cost={k:sum(x['cost_pairs'].get(k,0)for x in rows)for k in keys}
    exact=sum(n for k,n in pairs.items()if k.split('-')[0]==k.split('-')[1])
    missing=sum(x['flags'].get('missing_size',0)for x in rows)
    need(sum(pairs.values())+missing==sum(x['n'] for x in rows),'n')
    stats={key:sum(x['flags'].get(key,0)for x in rows)
           for key in ('charge_alone','no_network','checked','cost_same','unverified')}
    grid={m:{key:sum(x['cases'][m].get(key,0)for x in rows)for key in ('cost_check','same_check','0')}for m in fit.MARKS}
    return dict(n=sum(pairs.values())+missing,missing=missing,exact=exact,pairs=pairs,cost=cost,flags=stats,reference=grid)
def summary(through):
    need(through in ('a','b'),'through')
    need(dig(BASE/'Ticket.json')==TICKET,'plan')
    seal=strict(bytesof(BASE/'Ticket.json'))
    storage=strict(bytesof(BASE/'Storage.json'))
    for name in ('boundary.py','Plan.md'):
        need(dig(BASE/name)==seal['files'][name],'design changed')
    need(dig(BASE/'boundary.py')==storage['sources']['boundary.py'])
    periods='a'if through=='a'else 'ab'
    cuts=[ticket(i)for i in periods]
    need(len({c['source']for c in cuts})==len(cuts),'different review slices')
    grid=fit.grid()
    for line in grid['grid']:compare(line,grid['rents'])
    return dict(through=through,periods=[dict(period=c['period'],n=c['total'],aligned=c['groups']['aligned']['n'],
            sha=dig(BASE/('ticket-'+c['period']+'.json')),input_sha=c['source'])for c in cuts],
            code={name:h for name,h in storage['sources'].items()if name.startswith('live/')},
            profiles=grid,sets={key:rollup(cuts,key)for key in ('aligned','all')})
