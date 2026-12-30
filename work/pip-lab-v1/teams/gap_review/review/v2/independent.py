"""Independent gap-membership audit using original ZIPs and a ledger clock only."""
import csv
import hashlib
import json
import re
import sys
import time
import zipfile
from collections import Counter,defaultdict
from datetime import UTC,datetime
from decimal import Decimal as D
from pathlib import Path

OUT=Path(__file__).resolve().parent
HERE=OUT.parent
LAB=HERE.parents[2]
A=LAB/'fresh2'
B=LAB/'teams'/'legacy'/'results'
J=LAB/'teams'/'extension_history'/'results'
PINS={HERE.parent/'Protocol.md':'66a9d725fb1b23c584eaf9b18bb76b525b6368ca9f92a4096705527fedaa13f3',
      A/'Archives.json':'b1d2d4f43a7b940d67ae5b959111a124f6b049199acd387e089683b0a54b7de1',
      B/'sources.csv':'da990e2753dd5daf5279c003247581b4b389b0ecf8e6b9d78a11ed9d8dde3ae0',
      J/'Receipt.json':'185ec6266b995da4db04cdbf397831c7c925772f03ae6421a9c203fffead6355'}
TICKERS={'earlier':'ADA BCH BTC ETH LTC XEM XRP','legacy':'BCH BNB BTC EOS ETH LTC XRP'}
DATES={'earlier':('2018-01','2018-02','2020-01'),'legacy':('2020-01','2020-02','2024-02')}
TARGETS={'earlier':('BTCUSDT','2018-10-19T06:00:00Z'),'legacy':('XRPUSDT','2020-02-09T02:00:00Z')}
KEY=('group','window','rule','scenario','omitted')
H=3600
MS=H*1000
TYPES=('no_exact','active','checksum_404','archive_404','overlap','partial','zero','inconsistent','reversed')
NO,V,CK,ZIP,OVER,PART,ZERO,INC,REV=range(len(TYPES))
ABSENT=(CK,ZIP)
NUMBER=re.compile(rb'[0-9]{1,20}(?:[.][0-9]{1,24})?')


def require(flag,*args):
    if not flag:raise ValueError(args)


def sha(p):
    require(p.resolve()==p and p.is_file() and not p.is_symlink(),'unsafe file',p.name)
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def canon(v):
    return (json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def record(name,data):
    p=OUT/name
    if not p.exists():
        with p.open('xb') as f:f.write(data)
    require(p.read_bytes()==data,'results changed',name)
    return sha(p)


def identity():
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'python version')
    pins={}
    for p,h in PINS.items():
        require(sha(p)==h,'pinned input changed',p.name)
        pins[p.relative_to(LAB).as_posix()]=h
    doc=json.loads((J/'Receipt.json').read_bytes())['sealed']['files']
    for name in ('cases','gaps','trades','passive'):
        p=J/(name+'.csv')
        require(sha(p)==doc[name]['sha256'],'ledger changed',name)
        pins[p.relative_to(LAB).as_posix()]=doc[name]['sha256']
    return dict(pins=pins,checker=sha(OUT/'independent.py'),plan=sha(HERE/'Plan.md'),tests=sha(OUT/'preflight.py'),
                previous=sha(HERE/'Frozen.json'),correction=sha(OUT/'Correction.md'))


def freeze(create=False):
    pins=identity()
    p=OUT/'Frozen.json'
    if create:
        with p.open('xb') as f:f.write(canon(dict(utc_ns=time.time_ns(),sealed=pins)))
    require(json.loads(p.read_bytes())['sealed']==pins,'seal changed')
    return sha(p)


def month_stamp(m):
    return int(datetime.fromisoformat(m+'-01').replace(tzinfo=UTC).timestamp())


def advance(m):
    y,n=map(int,m.split('-'))
    return '%04d-%02d'%(y+n//12,n%12+1)


def at(t):
    return int(datetime.fromisoformat(t).timestamp())


def utc(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m-%dT%H:%M:%SZ')


def profiles(root):
    if root=='earlier':
        for item in json.loads((A/'Archives.json').read_bytes())['files']:
            s,w=item['symbol'],item['month']
            if item['status']=='unavailable':
                require(item['http']==404 and item['file'] in ('checksum','archive'),'unknown unavailable')
                yield s,w,None,CK if item['file']=='checksum' else ZIP,None
            else:
                require(item['status']=='verified','status')
                yield s,w,A/'archive'/f'{s}-1h-{w}.zip',item['meta']['sha256'],None
    else:
        with (B/'sources.csv').open(encoding='ascii') as f:
            for item in csv.DictReader(f):
                path=LAB.parent/item['path']
                require(path.parent in (LAB.parent/'pip-leap'/'architecture'/'origins'/'quarantine',
                                       LAB.parent/'pip-leap'/'architecture'/'origins'/'archive',
                                       LAB.parent/'pip-eight-evidence'/'macro-archive'),'bad legacy path')
                s,m=path.stem.split('-1h-')
                yield s,m,path,item['archive_sha256'],item['checksum_sha256']


def unpack(path,pin,side):
    companion=path.with_suffix('.zip.CHECKSUM')
    require(sha(path)==pin and path.stat().st_size<=250000,'archive digest')
    ck_sha=sha(companion)
    require(companion.stat().st_size<=256 and companion.read_text('ascii').split()==[pin,path.name],'checksum')
    require(side is None or side==ck_sha,'companion digest')
    with zipfile.ZipFile(path) as z:
        require(z.namelist()==[path.stem+'.csv'] and 0<=z.infolist()[0].file_size<=350000,'zip member')
        with z.open(z.namelist()[0]) as f:
            for line in f:
                c=line.rstrip(b'\r\n').split(b',')
                require(len(c)==12 and all(NUMBER.fullmatch(x) for x in c)
                        and all(c[k].isdigit() for k in (0,6,8)),'bad field')
                yield int(c[0]),int(c[6]),int(c[8]),c


def slot_type(conflict,t,u,n,c,earlier):
    if u<t:return REV
    if conflict:return OVER
    if t%MS:return -1
    if u+1!=t+MS:return PART
    o,h,l,p,v,q,b,d=[D(c[k].decode('ascii')) for k in (1,2,3,4,5,7,9,10)]
    if not (0<l<=o<=h and l<=p<=h and 0<=b<=v and 0<=d<=q):return INC
    if not n or not v or not q:return ZERO
    if q<l*v*D('.999') or q>h*v*D('1.001'):return INC
    if earlier:
        if bool(b)!=bool(d) or d<l*b*D('.999') or d>h*b*D('1.001'):return INC
        if any(D(str(float(z)))!=z for z in (o,h,l,p)):return INC
    return V


def classify(size,count,missing):
    if not size:return 'no_support'
    if not missing:return 'clear'
    if size<count:return 'thin'
    if missing==size:return 'common'
    if missing==1:return 'isolated'
    return 'shared'


class Market:
    def __init__(self,group):
        self.group=group
        lo,mid,hi=DATES[group]
        self.base=month_stamp(lo)
        self.split=(month_stamp(mid)-self.base)//H
        self.total=(month_stamp(hi)-self.base)//H
        self.names=[s+'USDT' for s in TICKERS[group].split()]
        self.raw={s:bytearray(self.total) for s in self.names}
        self.st={s:bytearray(self.total) for s in self.names}
        self.count=Counter()
        self.months=Counter()
        self.files=[]
        self.exception=[]
        self.data={}

    def idx(self,t):
        i,r=divmod(t-self.base,H)
        require(not r and 0<=i<self.total,'timestamp outside archive',t)
        return i

    def time(self,i):
        return utc(self.base+i*H) if 0<=i<self.total else None

    def fill(self,s,m,a,b,records):
        previous=self.data.get(s,(-1,-1))
        count=len(records)
        require(count<=b-a,'too many records')
        if count:require(previous[1]<records[0][0],'cross-file overlap')
        conflicts=set()
        ordered=[]
        for pos,(t,u,n,c) in enumerate(records):
            i=self.idx((t//MS)*H)
            j=self.idx((u//MS)*H)
            require(a<=i<b and previous[0]<t and u<t+MS and (self.group=='legacy' or u>=t),'bad clock',m,s,t)
            previous=t,max(u,previous[1])
            ordered=[(k,end) for k,end in ordered if end>=t]
            if u<t:
                self.count['any_reversed']+=1
                self.count['zero_count_rows']+=n==0
                self.count['zero_base_rows']+=D(c[5].decode())==0
                self.count['zero_quote_rows']+=D(c[7].decode())==0
                continue
            if ordered:
                conflicts.add(pos)
                conflicts.update(k for k,end in ordered)
            ordered.append((pos,u))
            for k in range(i,j+1):self.raw[s][k]+=1
            self.count['zero_count_rows']+=n==0
            self.count['zero_base_rows']+=D(c[5].decode())==0
            self.count['zero_quote_rows']+=D(c[7].decode())==0
            self.count['any_shift']+=bool(t%MS)
            self.count['any_short']+=u-t+1<MS
        self.data[s]=previous
        require(self.group=='earlier' or not conflicts,'legacy overlap requires separate review')
        for pos,(t,u,n,c) in enumerate(records):
            label=slot_type(pos in conflicts,t,u,n,c,self.group=='earlier')
            why=TYPES[label] if label>=0 else 'shifted'
            self.count[why]+=1
            self.count['supplied']+=1
            if label!=V:self.exception.append([s,m,t,u,why])
            if not t%MS:
                i=self.idx(t//1000)
                require(self.st[s][i]==NO,'duplicate UTC opening')
                self.st[s][i]=label
        if count==0:self.months['empty']+=1

    def load(self):
        lo,mid,hi=DATES[self.group]
        pending=set()
        while lo<hi:
            pending.update((s,lo) for s in self.names)
            lo=advance(lo)
        for s,m,path,pin,side in profiles(self.group):
            require((s,m) in pending,'unexpected or duplicate market file',s,m)
            pending.remove((s,m))
            a=self.idx(month_stamp(m))
            b=(month_stamp(advance(m))-self.base)//H
            if path is None:
                self.st[s][a:b]=bytes([pin])*(b-a)
                self.months[TYPES[pin]]+=1
            else:
                require(path.name==s+'-1h-'+m+'.zip','name')
                self.months['verified']+=1
                self.fill(s,m,a,b,list(unpack(path,pin,side)))
                if self.st[s].count(V,a,b)<b-a:self.months['verified_with_missing']+=1
        require(not pending,'incomplete roster')
        self.bounds={s:(z.find(bytes([V])),z.rfind(bytes([V]))) for s,z in self.st.items()}

    def supported(self,s,i):
        a,b=self.bounds[s]
        return a<=i<=b and self.st[s][i] not in ABSENT

    def bucket(self,i):
        members=[s for s in self.names if self.supported(s,i)]
        holes=[s for s in members if self.st[s][i]!=V]
        return members,holes

    def slot(self,s,i):
        kind=self.st[s][i]
        out=TYPES[kind]
        if kind==NO:out='shifted_intersects' if self.raw[s][i] else 'no_raw'
        return out

    def run(self,s,i):
        require(self.st[s][i]!=V,'expected missing time')
        l=r=i
        while l>0 and self.st[s][l-1]!=V:l-=1
        while r+1<self.total and self.st[s][r+1]!=V:r+=1
        return l,r

    def focal(self):
        name,when=TARGETS[self.group]
        i=self.idx(at(when))
        l,r=self.run(name,i)
        require(l==i,'not first time in missing run')
        context=[]
        for k in range(l-1,r+2):
            support,fail=self.bucket(k)
            context.append(dict(utc=self.time(k),support=support,missing=fail,
                                cells={s:self.slot(s,k) for s in self.names},
                                intersects={s:self.raw[s][k] for s in self.names}))
        return dict(symbol=name,first=self.time(l),last=self.time(r),previous=self.time(l-1),following=self.time(r+1),context=context)

    def measure(self,start):
        states=Counter()
        slots=Counter()
        supported_states=Counter()
        unsupported_states=Counter()
        histogram=Counter()
        per=defaultdict(Counter)
        events={k:Counter() for k in (3,4,7)}
        segments={k:Counter() for k in events}
        assets={k:Counter() for k in events}
        previous={k:None for k in events}
        raw_empty=Counter()
        no_records=Counter()
        hole_log=[]
        common_cases=[]
        isolated=[]
        for i in range(start,self.total):
            members,missing=self.bucket(i)
            histogram[len(members)]+=1
            for s in self.names:
                label=self.slot(s,i)
                states[label]+=1
                if self.st[s][i] in ABSENT:status='no_month'
                elif self.st[s][i]==V:status='valid'
                elif s in members:
                    status='hole'
                    supported_states[label]+=1
                else:
                    status='boundary'
                    unsupported_states[label]+=1
                slots[status]+=1
                per[s][status]+=1
            for minimum in events:
                kind=classify(len(members),minimum,len(missing))
                events[minimum][kind]+=1
                segments[minimum][kind]+=int(previous[minimum]!=kind)
                previous[minimum]=kind
                assets[minimum][kind]+=len(missing)
                if kind=='common' and all(not self.raw[s][i] for s in members):
                    raw_empty[minimum]+=1
                    if all(self.st[s][i]==NO for s in members):no_records[minimum]+=1
            if missing:
                kind=previous[3]
                if kind=='common':common_cases.append(i)
                if kind=='isolated':
                    s=missing[0]
                    neighbors=i>0 and i+1<self.total and self.st[s][i-1]==self.st[s][i+1]==V
                    isolated.append(dict(time=self.time(i),symbol=s,two_neighbors=neighbors,peers=len(members)-1,reason=self.slot(s,i)))
                hole_log.append(dict(group=self.group,time=self.time(i),category=kind,members='|'.join(members),
                                     absent='|'.join(missing),reasons='|'.join(self.slot(s,i) for s in missing)))
        spans=[]
        for i in common_cases:
            if not spans or spans[-1][1]+1!=i:spans.append([i,i])
            else:spans[-1][1]=i
        require(len(spans)==segments[3]['common'],'episode accounting')
        require(sum(slots.values())==(self.total-start)*7 and sum(assets[3].values())==slots['hole'],'partitions')
        result=dict(clock_hours=self.total-start,states=states,supported_reasons=supported_states,
                    boundary_reasons=unsupported_states,slots=slots,member_histogram=histogram,
                    by_symbol=dict(per),utc_hours=events,episodes=segments,hole_asset_hours=assets,
                    common_no_intersecting_interval=raw_empty,common_no_record=no_records,isolated=isolated,common_runs=[(self.time(l),self.time(r),r-l+1) for l,r in spans])
        return result,hole_log


def rows(name):
    with (J/(name+'.csv')).open(encoding='ascii',newline='') as f:yield from csv.DictReader(f)


def key(r):
    return tuple(r[k] for k in KEY)


def cohorts(r):
    g=r['group']
    for label in ('combined',g):
        yield label+'-all'
        if r['window']=='full':yield label+'-full'
        if not r['omitted'] and r['scenario']=='standard':
            yield label+'-base'
            if r['window']=='full':yield label+'-primary'


def dedupe(st):
    return {key:len(val) if isinstance(val,set) else val for key,val in st.items()}


def timing(markets):
    totals=defaultdict(Counter)
    uniques=defaultdict(lambda:defaultdict(set))
    folded=defaultdict(Counter)
    pending={}
    sales=Counter()
    first={}
    checked=set()

    def entry(x,s,t,omit):
        j=x.idx(t)
        once=(x.group,s,t,omit)
        if once in checked:return j
        checked.add(once)
        i=j-1
        require(i>=168 and i%6==0 and x.st[s][j]==V and s!=omit,'entry time or omitted asset')
        available={a for a in x.names if a!=omit and x.st[a].count(V,i-168,i)==168}
        require(s in available and len(available)>=4,'entry history',once)
        return j

    for r in rows('trades'):
        g,s,t,u=r['group'],r['symbol'],int(r['entry']),int(r['exit'])
        x=markets[g]
        i=entry(x,s,t,r['omitted'])
        j=x.idx(u)
        require(i<=j and x.st[s].count(V,i,j+1)==j-i+1,'priced path includes missing',g,s,t,u)
        require(t==H+int(r['decision']) and x.time(i)==r['entry_utc'] and x.time(j)==r['exit_utc'],'ledger timestamps')
        require(j-i<=96*(int(r['extensions'])+1),'term')
        if r['reason']=='time':require(j-i==96*(int(r['extensions'])+1),'due')
        else:require(r['reason']=='stop' and j-i<96*(int(r['extensions'])+1),'early stop time')
        k=key(r)
        sales[k]+=1
        if k not in first or first[k][0]>t:first[k]=(t,s)
        for c in cohorts(r):
            totals[c]['priced_sales']+=1
            uniques[c]['sale_spans'].add((g,s,t,u))
    for r in rows('cases'):
        k=key(r)
        require(int(r['sales'])==sales[k],'sale count',k)
        for c in cohorts(r):
            totals[c]['cases']+=1
            totals[c]['entry_skips']+=int(r['missed_entry'])
        if r['unpriced_at']:
            require(k not in pending,'duplicate failure')
            require(int(r['open_entry'])==at(r['open_utc']) and int(r['unpriced_at'])==at(r['unpriced_utc']),'open fields')
            pending[k]=[r[l] for l in ('status','sales','open_symbol','open_utc','unpriced_utc','open_extensions')]
            if k not in first:first[k]=(int(r['open_entry']),r['open_symbol'])
    for r in rows('gaps'):
        k=key(r)
        require(pending.pop(k)==[r[l] for l in ('status','sales','open_symbol','open_utc','unpriced_utc','open_extensions')],'ledger join')
        g,s=r['group'],r['open_symbol']
        t,u=at(r['open_utc']),at(r['unpriced_utc'])
        x=markets[g]
        i,j=entry(x,s,t,r['omitted']),x.idx(u)
        due=i+96*(int(r['open_extensions'])+1)
        require(i<j<=due<x.total and x.st[s].count(V,i,j)==j-i and x.st[s][j]!=V,'not first gap')
        require(r['status']==('missing_exit' if j==due else 'missing_held'),'status')
        l,h=x.run(s,j)
        require(j==l,'gap starts')
        members,missing=x.bucket(j)
        label=classify(len(members),3,len(missing)) if s in members else 'external'
        if r['scenario']=='standard' and not r['omitted'] and r['window']=='full':
            require((s,r['unpriced_utc'])==TARGETS[g],'primary discrepancy')
        for c in cohorts(r):
            totals[c]['blocked']+=1
            totals[c][r['status']]+=1
            totals[c]['class_'+label]+=1
            totals[c]['due_within_same_gap']+=int(due<=h)
            totals[c]['due_itself_missing']+=int(x.st[s][due]!=V)
            uniques[c]['blocked_hours'].add((g,u))
            uniques[c]['blocked_symbols_hours'].add((g,s,u))
            uniques[c]['blocked_spans'].add((g,s,t,u))
            if due<=h:uniques[c]['blocked_spans_due_inside'].add((g,s,t,u))
        f=folded[g,s,r['open_utc'],r['unpriced_utc'],x.time(due),label,x.slot(s,j),int(due<=h)]
        f['cases']+=1
        f['base']+=int(r['scenario']=='standard' and not r['omitted'])
        f['full']+=int(r['window']=='full')
        f['primary']+=int(r['window']=='full' and r['scenario']=='standard' and not r['omitted'])
    require(not pending,'missing gap records')
    refs=Counter()
    primary=[]
    for r in rows('passive'):
        g,s=r['group'],r['symbol']
        x=markets[g]
        k=(g,r['window'],'renew',r['scenario'],'')
        if not r['entry']:
            require(r['reference']=='first' and k not in first,'unexpected missing first')
            refs['no_first_purchase']+=1
            continue
        t,u=int(r['entry']),int(r['exit'])
        if r['reference']=='first':require(first[k]==(t,s),'first timing')
        else:require(r['reference']=='btc' and s=='BTCUSDT','benchmark identity')
        i,j=x.idx(t),x.idx(u)
        count=j-i+1-x.st[s].count(V,i,j+1)
        first_gap=next((x.time(h) for h in range(i,j+1) if x.st[s][h]!=V),'')
        require(count==int(r['missing_hours']) and first_gap==r['gap_utc'],'passive gaps')
        refs['missing' if count else 'unbroken']+=1
        if r['scenario']=='standard' and r['window']=='full':
            primary.append(dict(group=g,symbol=s,reference=r['reference'],entry=x.time(i),exit=x.time(j),missing=count,first_gap=first_gap))
    impact={name:dict(**amounts,**dedupe(uniques[name])) for name,amounts in totals.items()}
    return dict(portfolios=impact,passive=refs,primary_passive=primary),folded


def table(name,header,lines):
    import io
    stream=io.StringIO(newline='')
    w=csv.writer(stream,lineterminator='\n')
    w.writerow(header)
    w.writerows(lines)
    return record(name,stream.getvalue().encode('ascii'))


def main():
    h=freeze()
    markets={k:Market(k) for k in TICKERS}
    proof=dict(seal=h,archives={},outputs={})
    holes=[]
    omitted=[]
    for k,x in markets.items():
        x.load()
        full,details=x.measure(0)
        test,_=x.measure(x.split)
        holes.extend(details)
        omitted.extend([[k]+r for r in x.exception])
        proof['archives'][k]=dict(months=x.months,records=x.count,archive=full,test=test,focus=x.focal())
    impact,folded=timing(markets)
    proof.update(impact)
    proof['outputs']['Holes.csv']=table('Holes.csv',list(holes[0]),(z.values() for z in holes))
    proof['outputs']['Rejected.csv']=table('Rejected.csv',['group','symbol','month','open_ms','close_ms','reason'],omitted)
    proof['outputs']['Positions.csv']=table('Positions.csv',['group','symbol','entry','first_gap','due','class','reason','due_in_same_run',
        'scenarios','standard_unmodified','full','primary'],((*k,f['cases'],f['base'],f['full'],f['primary']) for k,f in sorted(folded.items())))
    require(freeze()==h,'input or code changed')
    print('independent receipt',record('Independent.json',canon(proof)))
    print('impact',impact['portfolios']['combined-all'])
    for k,p in proof['archives'].items():
        print(k,p['archive']['slots'],p['test']['utc_hours'][3],p['focus']['first'],p['focus']['last'])


if __name__=='__main__':
    if sys.argv[1:]==['seal']:print(freeze(True))
    elif sys.argv[1:]==['audit']:main()
    else:raise SystemExit('seal or audit')
