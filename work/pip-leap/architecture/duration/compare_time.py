"""Three horizons, single initial decision. Exact fractions on observed decimal representations."""
from fractions import Fraction as Q
from collections import Counter
from statistics import mean
from pathlib import Path
import hashlib,time,datetime,json,sys
ROOT=Path(__file__).resolve().parent
C=ROOT.parent/'comparison'
PIN='6f1401c257a05ac83329290ce5a8ea065268cdb766f4ec8d55702cc28067c267'
STARTS=range(18,49)
LAGS=(0,2,11)
WINDOWS=((900,1080),(3300,3480),(14100,14280))
REQUESTS=('early','hour','long')
TEAMS=tuple('majors networks scaling defi ai infrastructure gaming payments memes'.split())
ERRORS={'missing_packet','team_error','ambiguous','invalid'}
FIRST=1798318800
def require(t,what):
    if not t:raise ValueError(what)
def read(p):
    require(p.resolve()==p and p.is_file(),'missing source')
    return p.read_bytes()
def sha(p):return hashlib.sha256(read(p)).hexdigest()
def exact(x):
    require(type(x)in (int,float,str),'price type')
    return Q(str(x))
def compact(x):
    def only(v):
        if isinstance(v,Q):return str(v)
        raise ValueError(type(v))
    return (json.dumps(x,sort_keys=True,ensure_ascii=True,allow_nan=False,default=only,separators=(',',':'))+'\n').encode()
def tag(i):
    require(type(i)is int and 0<=i<60,'start')
    return FIRST+1200*i
def label(t):
    return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
def plan():
    f=ROOT/'plan.json'
    require(sha(f)==PIN,'duration method')
    spec=json.loads(read(f))
    require([spec['first'],spec['last'],spec['offsets']]==[18,48,[0,2,11]],'window lock')
    dt=datetime.datetime.fromisoformat(spec['at'])
    require(dt.tzinfo and dt.timestamp()<tag(18)-20,'schedule')
    require(label(tag(18))=='2026-12-27 03:00:00' and label(tag(48))=='2026-12-27 13:00:00','clock')
    require(sha(ROOT/'Protocol.md')==spec['inputs']['Protocol.md'],'method')
    return spec
def original():
    spec=plan()
    for name in ('sample.py','compare.py','Design.md','seal.json'):
        require(sha(C/name)==spec['inputs'][name],'original study changed')
    sys.path.insert(0,str(C))
    import compare as c
    require(Path(c.__file__).resolve()==C/'compare.py','import')
    require(c.safety()==spec['inputs']['seal.json'] and c.TEAMS==TEAMS and c.ORIGIN==FIRST,'original seal')
    return c
def order_key(r):return (-r['yes'],-exact(r['volume']),r['symbol'])
def choose(c,i,team,obj):
    pool,e=c.candidates(obj,team,tag(i))
    bad=bool(ERRORS.intersection(e))
    leaders=[r for name,r,controls in c.choices(i,team,pool) if name=='cash']
    passing=sorted((r for r in pool.values()if r['yes']>=10),key=order_key)
    require(leaders==passing[:1]and not (bad and pool),'entry agreement')
    out=dict(index=i,start=i+1,cutoff=tag(i),team=team,exclusions=e,
             state='invalid'if bad else 'selected'if leaders else 'empty',
             available=len(pool),passing=len(passing),leader=None)
    if not leaders:return out
    x=leaders[0]
    require(c.panel(x)=='clear' and x['passed'] is True,'voting screen')
    minimum=x['min_order']
    out['leader']=dict(base=x['base'],symbol=x['symbol'],quote=x['quote'],team=team,yes=x['yes'],
        ask=str(x['ask']),bid=str(x['bid']),time=str(x['at']),volume=str(x['volume']),
        minimum=None if minimum is None else str(minimum),min_status=c.gates(x)[0])
    return out
def later(c,i,j,team,obj,leader):
    pos=i+LAGS[j]
    ans=dict(index=pos,start=pos+1,period=REQUESTS[j],bid=None,time=None)
    if leader is None:return ans|dict(state='not_selected')
    marks,e=c.candidates(obj,team,tag(pos),True)
    out=marks.get(leader['symbol'])
    if out is None:
        issue=sorted(ERRORS.intersection(e))
        state=issue[0] if issue else 'no_current_match'
        return ans|dict(state=state,exclusions=e)
    require(all(out[key]==leader[key]for key in ('base','symbol','team','quote')),'symbol or quote')
    lo,hi=WINDOWS[j];elapsed=exact(out['at'])-tag(i)
    require(lo<=elapsed<=hi and exact(out['bid'])>0,'exit time')
    return ans|dict(state='priced',bid=str(out['bid']),time=str(out['at']),
             base=out['base'],symbol=out['symbol'],team=out['team'],quote=out['quote'])
def observed():
    require(time.time()>=tag(59)+1101,'still measuring')
    c=original()
    seal=c.safety()
    rows=[];hashes={}
    def fetch(t,when):
        f=c.file(t,when)
        b=c.read(t,when,seal)
        if f.name in hashes:require(hashes[f.name]==sha(f),'conflicting packet')
        hashes[f.name]=sha(f)
        return b
    for i in STARTS:
        pre=fetch(i,'before')
        subset=[choose(c,i,k,pre)for k in TEAMS]
        for r in subset:r['observations']=[]
        short={}
        for j,lag in enumerate(LAGS):
            packet=fetch(i+lag,'later')
            if j==0:
                ledger,_,_=c.run_slot(i,pre,packet)
                short={v['category']:v for v in ledger if v['comparison']=='cash'}
            for r in subset:
                h=later(c,i,j,r['team'],packet,r['leader'])
                r['observations'].append(h)
                if j==0:
                    found=short.get(r['team'])
                    require((found is None)==(r['leader']is None),'original coverage')
                    if found:
                        require(found['asset']==r['leader']['symbol'] and str(found['ask'])==r['leader']['ask'],'original entry')
                        require(str(found['later_bid'])==str(h['bid']),'early sale')
        rows.extend(subset)
    require(len(hashes)==73 and len(rows)==279,'evidence coverage')
    return dict(method=PIN,indices='index is zero based. start is one based.',kind='recorded',receipts=hashes,rows=rows)

def check_record(r):
    i=r['index']
    require(type(i)is int and i in STARTS and r['start']==i+1 and r['cutoff']==tag(i),'group identity')
    l=r['leader']
    status=r['state']
    require(r['team']in TEAMS and status in ('invalid','empty','selected'),'category')
    require((l is not None)==(status=='selected') and len(r['observations'])==3,'selection')
    require((status=='invalid')==bool(ERRORS.intersection(r['exclusions'])),'invalid group')
    if l is not None:
        require(type(l['yes'])is int and 10<=l['yes']<=12,'score')
        require(l['team']==r['team'] and l['quote']in ('USDT','USDC') and
             l['base'].isalnum() and l['symbol']==l['base']+l['quote'] and l['base']!=l['quote'],'identity')
        require(0<exact(l['bid'])<exact(l['ask']) and 0<=tag(i)-exact(l['time'])<=120,'opening book')
        val=l['minimum']
        if val is not None:require(exact(val)>0,'minimum')
        expected='unknown' if val is None else 'possible' if exact(val)<=Q(82,100) else 'too_high'
        require(l['min_status']==expected,'minimum label')
    for j,o in enumerate(r['observations']):
        require(o['period']==REQUESTS[j] and o['index']==i+LAGS[j] and o['start']==o['index']+1,'sale index')
        require((o['state']=='not_selected')==(l is None),'missing origin')
        if o['state']!='priced':
            require(o['state']in ERRORS|{'no_current_match','not_selected'} and o['bid']is None and o['time']is None,'missing')
        else:
            require(exact(o['bid'])>0 and all(l[k]==o[k] for k in ('base','quote','symbol','team')),'exit match')
            lo,hi=WINDOWS[j]
            require(lo<=exact(o['time'])-tag(i)<=hi,'sale time')
    return l is not None and all(o['state']=='priced' for o in r['observations'])
def group(doc):
    require(doc['method']==PIN and doc['kind']in ('synthetic','recorded'),'integrity')
    rows=doc['rows']
    require(len(rows)==279 and {(r['index'],r['team'])for r in rows}=={(i,k)for i in STARTS for k in TEAMS},'grid')
    out={}
    for i in STARTS:
        batch=[r for r in rows if r['index']==i]
        full=[r for r in batch if check_record(r)]
        total=[r for r in batch if r['leader']]
        invalid=sum(r['state']=='invalid'for r in batch)
        require(len({r['leader']['base'] for r in total})==len(total),'multiple teams on asset')
        state='invalid' if invalid else 'empty'if not total else 'unpriced'if len(total)!=len(full)else 'matched'
        out[i+1]=dict(start=i+1,state=state,leaders=len(total),complete=len(full),invalid_teams=invalid,empty_teams=9-len(total)-invalid)
    return out

def rates(r,fee):
    require(fee in (0,20,50),'deduction')
    x=exact(r['leader']['ask'])
    return [None if o['bid']is None else 100*(exact(o['bid'])/x*Q(10000-fee,10000)-1)for o in r['observations']]
def describe(priced):
    if not priced:return dict(starts=0,early=None,hour=None,long=None,change=None,positive_starts=None)
    equal=[mean(v[j] for v in priced.values())for j in range(3)]
    return dict(starts=len(priced),early=equal[0],hour=equal[1],long=equal[2],
          change=equal[2]-equal[0],positive_starts=[sum(v[j]>0 for v in priced.values())for j in range(3)])
def classify(v):
    return 'positive' if v>0 else 'negative' if v<0 else 'flat'
def horizon(selected,groups,fee):
    leaders=[r for r in selected if groups[r['start']]['state']=='matched']
    cloud={}
    signs=Counter()
    for pos,h in groups.items():
        if h['state']!='matched':continue
        sample=[rates(r,fee) for r in leaders if r['start']==pos]
        require(len(sample)==h['leaders'] and sample and not any(None in x for x in sample),'matched')
        cloud[pos]=[mean(points) for points in zip(*sample)]
        for vector in sample:signs[classify(vector[0])+'_'+classify(vector[2])]+=1
    worst_for_case=min(cloud,key=lambda k:(cloud[k][0]-cloud[k][2],k)) if cloud else None
    without=describe({k:v for k,v in cloud.items() if k!=worst_for_case})
    fixed=describe({k:v for k,v in cloud.items() if k in (19,31,43)})
    classes=('positive','flat','negative')
    return dict(allowance_bps=fee,summary=describe(cloud),by_start=cloud,
            most_favorable=worst_for_case,without=without,disjoint=fixed,matched_leaders=len(leaders),
            transitions={a+'_'+b:signs[a+'_'+b]for a in classes for b in classes})
def evaluate(doc):
    groups=group(doc)
    selected=[r for r in doc['rows'] if r['leader']]
    teams=Counter(r['state']for r in doc['rows'])
    starts=Counter(h['state']for h in groups.values())
    minima=Counter(r['leader']['min_status'] for r in selected)
    status=[dict(Counter(r['observations'][j]['state']for r in selected))for j in range(3)]
    stats=dict(starts=dict(starts),teams=dict(teams),minima=dict(minima),observations=status,
        leaders=len(selected),assets=len({x['leader']['base']for x in selected}),detail=list(groups.values()))
    require(sum(starts.values())==31 and sum(teams.values())==279,'states')
    data=[horizon(selected,groups,fee) for fee in (20,0,50)]
    return dict(kind=doc['kind'],plan=PIN,sets=stats,results=data)
