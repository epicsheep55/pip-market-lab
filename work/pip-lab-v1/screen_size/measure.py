"""Fixed public inputs and aggregate counts for the cost and size test."""
from pathlib import Path
import ast,json,time,sys,re
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
sys.path[:0]=[str(HERE),str(LAB/'quote_lots')]
import prices
import record as library
day=library.day
lot=library.lot
check=day.check
LOT='879aa4bf47a07a83f8f741f82cf8515c5196b0ab00835b888089457368ee2b79'
PUB='feb20eba8c78698eb6b83cf5b84aa4947ce26550f402df9fa680478175c550c0'
BLOCKS=[(1798423200+i*7200,1798430400+i*7200)for i in range(10)]
def constants():
    path=LAB.parents[1]/'outputs'/'crypto_consensus'/'live'/'tokens.py'
    check(path.resolve()==path and path.is_file()and path.stat().st_size<100000)
    code=path.read_bytes()
    check(day.sha(code)==PUB,'public definitions changed')
    labels={'USDC':'direct','WSOL':'wrapped'}
    aliases={}
    for node in ast.parse(code).body:
        if not isinstance(node,ast.Assign) or len(node.targets)!=1:continue
        name=getattr(node.targets[0],'id',None)
        if name in labels:
            text=ast.literal_eval(node.value)
            check(type(text)is str and 32<=len(text)<=44)
            aliases[text]=labels[name]
    check(len(aliases)==2 and set(aliases.values())==set(labels.values()))
    return aliases

def method():
    library.permit(LOT)
    constants()
    return dict(quote_methods=LOT,public_definitions=PUB,periods=BLOCKS,
                files={p:day.sha(day.blob(HERE/p)) for p in ['Plan.md','prices.py','measure.py','test.py']})
def verify(pin):
    previous=day.confirmed(HERE/'Design.json',pin)
    check(previous['at']<BLOCKS[0][0] and day.reader.enc(previous['method'])==day.reader.enc(method()),'changed protocol')
def save(path,obj):
    p=HERE/path
    check(p.parent==HERE and p.resolve()==p)
    blob=day.reader.enc(obj)+b'\n'
    if not p.exists():
        with p.open('xb')as f:f.write(blob)
    check(blob==day.blob(p),'existing receipt changed')
    return day.sha(blob)

AVAIL={'conflict','missing','unbound','bound','invalid','unavailable','unsupported'}
TIERS={'high','low','middle','other','unusable'}
PAR={'no_target','unchanged_stop','changed_mark_ok','unchanged_mark_ok'}
FIX={'no_target','changed_stop','changed_mark_ok'}|{
      'same_'+k+'_'+a+'_'+b for k in ('ok','low')for a in ('yes','no')for b in ('yes','no')}
def checkkeys(d,allowed,total):
    check(isinstance(d,dict)and set(d)<=allowed and sum(d.values())==total)
def valid_group(q):
    check(set(q)=={'anchors','ticket','cents','availability','recorded','profiles'})
    n=q['anchors']
    checkkeys(q['ticket'],TIERS,n)
    checkkeys(q['cents'],{'c'+str(i)for i in range(42,83)}|{'unusable','other'},n)
    for a,b in [('c42','low'),('c62','middle'),('c82','high'),('unusable','unusable')]:
        check(q['cents'].get(a,0)==q['ticket'].get(b,0))
    checkkeys(q['availability'],AVAIL,n)
    checkkeys(q['recorded'],AVAIL|{'history','tie'},n)
    check(all(q['recorded'].get(k,0)<=q['availability'].get(k,0)for k in AVAIL))
    check(set(q['profiles'])=={x[0]for x in prices.ASSUMPTIONS})
    for name,p in q['profiles'].items():
        check(set(p)=={'parity','fixed','tickets_unchanged'})
        checkkeys(p['parity'],PAR,n)
        check(p['parity'].get('no_target',0)==q['ticket'].get('unusable',0))
        checkkeys(p['fixed'],FIX,q['recorded'].get('bound',0))
        checkkeys(p['tickets_unchanged'],TIERS-{'unusable'},p['parity'].get('unchanged_mark_ok',0))
        check(all(v<=q['ticket'].get(k,0)for k,v in p['tickets_unchanged'].items()))
        if name.endswith('_both'):
            check(all(not p['tickets_unchanged'].get(k,0)for k in ('low','middle','high')))
        check(not p['tickets_unchanged'].get('high',0))

def merge(data):
    check(len(data)>0)
    if isinstance(data[0],dict):
        return {k:merge([v[k]for v in data if k in v]) for k in sorted(set().union(*data))}
    return sum(data)
def validate(o):
    day.fixed_only(o)
    check(set(o)=={'groups','scan','quoted_by_asset'})
    s=o['scan'];g=o['groups'];q=o['quoted_by_asset']
    check(set(g)==set(prices.TAGS)and set(q)=={'direct','wrapped'})
    check(set(s)=={'periods','rows','pools','approvals','gap_ceiling','exclusions'})
    check(set(s['exclusions'])<={'incomplete_file_tail','unreadable_line','unlocated',
           'reference_or_other','invalid_evidence','invalid_lookback','duplicate','other_roster'})
    check(1<=s['periods']<=10 and 0<=s['gap_ceiling']<=7200)
    check(s['gap_ceiling']>=1 and (s['rows']//s['periods']+1)*s['gap_ceiling']>=7200)
    check((s['pools']==0)==(s['rows']==0))
    check((s['approvals']==0)==(g['approved']['anchors']==0))
    check(g['first']['anchors']==s['pools']<=s['rows'])
    check(g['approved']['anchors']<=s['approvals']<=s['rows'])
    check(g['approved']['anchors']<=g['risk']['anchors']<=s['pools'])
    check(g['quoted']['anchors']<=s['pools'])
    for row in list(g.values())+list(q.values()):valid_group(row)
    check(merge(list(q.values()))==g['quoted'])
    check(set(g['quoted']['availability'])<={'bound','unbound'})

def measure(pin,i):
    check(type(i)is int and 0<=i<10)
    start,end=BLOCKS[i]
    name='Block-%d.json'%i
    check(time.time()>=end+30 and not(HERE/name).exists())
    verify(pin)
    assets=constants()
    reader=day.gate.visits()
    parse=reader.parse
    reader.parse=lambda raw:prices.decorate(raw,lambda q:lot.item(parse,q),assets)
    rows,skipped=reader.source(start,end)
    visits,audit=lot.prepare(reader,rows,skipped,start,end)
    out=prices.count_groups(reader,visits,start,end,audit)
    validate(out)
    verify(pin)
    h=save(name,dict(pin=pin,index=i,start=start,end=end,result=out))
    print('block',i,h)
    print(out['scan'])
    print({k:v['anchors']for k,v in out['groups'].items()})
    print(out['groups']['quoted']['ticket'],out['groups']['quoted']['recorded'])
    print(out['groups']['quoted']['profiles']['170_both'])
def total(pin,ids):
    check(len(ids)in (5,10)and time.time()>=BLOCKS[len(ids)-1][1]+30)
    verify(pin)
    observed=[]
    for i,id in enumerate(ids):
        src=HERE/('Block-%d.json'%i)
        if id=='missing':
            check(not src.exists())
            continue
        check(re.fullmatch('[0-9a-f]{64}',id))
        row=day.confirmed(src,id)
        check(row['pin']==pin and row['index']==i and (row['start'],row['end'])==BLOCKS[i])
        x=row['result']
        validate(x)
        check(x['scan']['periods']==1)
        observed.append(x)
    out=merge(observed) if observed else None
    if out is not None:
        out['scan']['gap_ceiling']=max(z['scan']['gap_ceiling']for z in observed)
        validate(out)
    body=dict(periods=len(ids),available=len(observed),ids=ids,pin=pin,summary=out)
    print('total',len(ids),save('Review-%d.json'%len(ids),body))
    if out:
        print(out['scan'])
        print({k:v['anchors']for k,v in out['groups'].items()})
        print(out['groups']['quoted']['profiles']['170_both'])
def main(args):
    check(__debug__ and sys.version_info[:2]==(3,12))
    if args==['seal']:
        design=method()
        check(time.time()<BLOCKS[0][0]and not(HERE/'Design.json').exists())
        print(save('Design.json',dict(method=design,at=time.time())))
    elif len(args)==3 and args[0]=='measure':measure(args[1],int(args[2]))
    elif args[0]=='total':total(args[1],args[2:])
    else:raise ValueError('usage')
if __name__=='__main__':main(sys.argv[1:])
