"""Offline verification of published aggregates. No scanner, wallet, network or API access."""
from fractions import Fraction as F
from hashlib import sha256
import csv,io,json
from pathlib import Path
PINS=['bbc0e6aca7242b2a840ed183ee0d1215afaf757fe482fb1b032729c5e79c7b55','ad744f977f4ea3ce39355f2ed32e25426c5f503b10d37464bee4b9143d9cc1db','bd00baf0818b46774ceae2b65302bbeebe4500bc86fab9292ab069feab4e7aaa']
D=Path(__file__).resolve().parent
GROUPS=['early','impact','overlap','cost','unsupported','incomplete','cleared','other']
def require(ok,why):
    if not ok:raise ValueError(why)
def name(x):
    if x.startswith('skip_'):return 'early'
    if x.startswith('impact_')or x=='full_impact':return 'impact'
    if x.startswith('overlap_'):return 'overlap'
    if x=='cost':return 'cost'
    if x.startswith('unsupported_'):return 'unsupported'
    if x.startswith(('incomplete_','inconsistent_','other_pool_')):return 'incomplete'
    if x=='accepted':return 'cleared'
    return 'other'
def n(d,k):return d.get(k,{}).get('checks',0)
def count(d):return sum(n(d,z)for z in d)
def group(d):
    g=dict.fromkeys(GROUPS,0)
    for k,v in d.items():
        require(type(v['mints'])is type(v['checks'])is int and 0<v['mints']<=v['checks'],'integer observations')
        g[name(k)]+=v['checks']
    require(sum(g.values())==count(d),'groups')
    return g
def lens(g):
    t=group(g)
    return dict(total=sum(t.values()),skipped=t['early'],impact=t['overlap']+t['impact'],cost=t['cost'],
                unsupported=t['unsupported'],unknown=t['other']+t['incomplete'],clear=t['cleared'])
def digest(row):return sha256((json.dumps(row,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()).hexdigest()

def proof(v):
    first=v['base'];sub=v['detail'];support=v['intersection']
    tag=first['block']
    require(tag==sub['period']==support['label'] in ('a','b'),'label')
    require([first['seal'],sub['lock'],support['lock']]==PINS,'sealed readers')
    require(sub['base']==digest(first) and support['input']==digest(sub),'study linkage')
    total=first['total']
    require(total==sub['n']>0 and type(total)is int,'count')
    orig=first['groups']
    main=orig['counts'];reason=orig['macro']
    allrows=main['all'];q=sub['counts']
    require(n(allrows,'reviews')==count(q['outcome'])==count(reason['all'])==total,'denominator')
    for grp in [main,reason]:
        fields=set().union(*(set(row)for row in grp.values()))
        for field in fields:
            require(n(grp['all'],field)==sum(n(row,field)for k,row in grp.items()if k!='all'),'reconstruction')
    for tag1,rec in main.items():
        require(count(reason[tag1])==n(rec,'reviews'),'risk row')
        if tag1 not in ('all','unknown','complete'):
            require(q['outcome'][tag1]==rec['reviews'],'class')
    for tag1,rec in q.get('detail',{}).items():require(q['outcome'][tag1]==rec,'breakout')
    require(count(q.get('detail',{}))==n(main.get('unknown',{}),'reviews'),'unresolved subgroup')
    full=reason.get('complete',{})
    for k,j in [('impact','full_impact'),('round_trip','cost'),('yes','accepted')]:
        require(n(full,k)==n(q['outcome'],j),'complete rows')
    require(len(set(orig['ceiling'])-{'risk','both'})==0,'allowed model')
    for mode in ('risk','both'):
        hist=orig['ceiling'][mode]
        require(count(hist)==total and all(4<=int(s)<=12 for s in hist),'ceiling')
        high=sum(n(hist,s) for s in hist if int(s)>=10)
        require(high==n(allrows,mode+'_total')>=n(allrows,mode+'_allowed'),'ten')
    near=sum(n(hist,s)for s in hist if int(s)>=9)
    require(count(q.get('near',{}))==count(q.get('near_outcome',{}))==near,'nine or more')
    require(count(q.get('near_missing',{}))==sum(n(hist,s)*(12-int(s))for s in hist if int(s)>=9),'remaining seats')
    require(n(allrows,'pair')==count(q.get('signals',{})) and n(allrows,'rug')==count(q.get('rug',{})),'signals')
    for table in q.values():group(table)
    joined=support['groups']
    require(set(joined)=={'aligned','comparison'},'windows')
    for k,g in joined.items():
        marks=g['episodes'];p=marks['price'];applied=g['route']
        require(g['reviews']==marks['kept']+marks['skipped']and 0<=g['mints']<=marks['kept']<=g['reviews'],'episodes')
        require(sum(marks['status'].values())==marks['kept'] and marks['kept']-marks['status'].get('time',0)==p['eligible'],'too late')
        for sel in ['all','signals','factors']:require(count(applied[sel])==g['reviews'],'support')
        for table in applied.values():group(table)
        for value in applied['factors']:
            require((int(value)>=2)==(k=='aligned'),'selection')
        for value in applied['signals']:
            require(len(value)==4 and (value.count('1')>=2)==(k=='aligned'),'signal combination')
        require(p['missing']+p['seen']==p['eligible'] and p['seen']==marks['status'].get('seen',0)
            and p['missing']>=0,'prices')
        require(0<=p['seventeen_half']<=p['four']<=p['one']<=p['positive']<=p['seen'],'thresholds')
        for j,number in [('lower_positive',p['positive']),('upper_positive',p['positive']+p['missing'])]:
            require(p[j]==(str(F(number*100,p['eligible'])) if p['eligible'] else None),'sensitivity')
        for j,minimum in [('mean',1),('median',1),('omit_best',2)]:
            require(p[j]is None if p['seen']<minimum else F(p[j])>-100,'movement')
        if p['seen']>1:require(F(p['omit_best'])<=F(p['mean']),'best case')
    kinds=set().union(*(set(g['route']['all'])for g in joined.values()))
    for k in kinds:
        require(sum(n(g['route']['all'],k)for g in joined.values())<=n(q.get('permitted',{}),k),'permission count')
    return {name1:lens(d)for name1,d in (('all',q['outcome']),('aligned',joined['aligned']['route']['all']),
               ('comparison',joined['comparison']['route']['all']),('smart_flow',q.get('signals',{})))}

def table(data):
    require(len(data)in (1,2)and [x['base']['block']for x in data]==list('ab'[:len(data)]),'ordered')
    f=io.StringIO(newline='')
    w=csv.writer(f)
    columns=['total','skipped','impact','cost','unsupported','unknown','clear']
    w.writerow(['block','group']+columns)
    for v in data:
        tag=v['base']['block']
        for name1,vals in proof(v).items():
            w.writerow([tag,name1]+[vals[k]for k in columns])
    return f.getvalue().encode()

def files(base):
    sums=(base/'SHA256SUMS.txt').read_text(encoding='utf8').splitlines()
    names=[]
    for line in sums:
        h,k=line.split('  ',1)
        require(k==Path(k).name and (base/k).resolve()==base/k and k not in names and
            h==sha256((base/k).read_bytes()).hexdigest(),'checksum')
        names.append(k)
    require(set(names)=={'Routes.html','Review.json','Summary.csv','verify_routes.py','Readme.md',
         'Protocol.md','Details.md','Intersection.md','Manrope-license.txt'},'manifest')
    data=json.loads((base/'Review.json').read_bytes())
    require((base/'Summary.csv').read_bytes()==table(data),'summary')
    print('Verified',len(names),'files and',len(data),'aggregate windows')
    for row in data:print(row['base']['block'],proof(row)['aligned'])
if __name__=='__main__':files(D)
