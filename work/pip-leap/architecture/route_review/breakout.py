"""Supplement to period-*.json. Fixed public label set. No arbitrary error text leaves the process."""
import review as r
from review import HOME,v,ref,MACRO,RUG,LIQ,VETO,RESEARCH,need,n,Decimal
import json,sys,datetime
from collections import Counter,defaultdict
PIN='bbc0e6aca7242b2a840ed183ee0d1215afaf757fe482fb1b032729c5e79c7b55'
EXTRA={'partial or inconsistent route':'inconsistent','route misses audited pool':'other_pool'}
def subcode(c):
    if r.label(c)!='unknown' or type(c.quote_status)is not str:return 'unknown'
    side,_,body=c.quote_status.partition(' ')
    if side not in ('entry','exit'):return 'unclassified'
    if body in EXTRA:return EXTRA[body]+'_'+side
    err,split,imp=body.partition(' · ')
    hit=r.IMPACT.fullmatch(imp)
    if (err in r.UNSUPPORTED and split and hit and hit[2]is None
          and 1<Decimal(hit[1])<=100):
        return 'overlap_'+side
    return 'unclassified'

def outcome(c,why):
    bucket=r.label(c)
    if bucket=='unknown':bucket=subcode(c)
    if bucket=='complete':
        return {'yes':'accepted','round_trip':'cost','impact':'full_impact'}.get(why,'other_complete')
    return bucket

def status(y,c,why):
    reason='yes'if MACRO in y else v.macro(c,why['at'],why[MACRO],why['amount'])
    return outcome(c,reason)

def summarize(rows,reasons):
    result=defaultdict(v.Counts)
    for item in rows:
        c=item.coin
        k=item.cycle,c.mint
        y=set(item.signals)
        tag=status(y,c,reasons[k]|dict(at=item.at))
        total=r.ceiling(y,True)
        core=y-{MACRO,LIQ}
        need(total==len(core)+5,'wrong count')
        independently_clear=RUG in y and 'MIGRATION'in y
        def add(table,label):result[table].add(label,c.mint)
        add('outcome',tag)
        if r.label(c)=='unknown':add('detail',tag)
        if 'WHALE_TRACKER' in y and 'VOLUME_ANALYST' in y:add('signals',tag)
        if RUG in y:add('rug',tag)
        if independently_clear:
            add('rigid',str(total))
            add('permitted',tag)
        if total>=9:
            add('near',tag)
            add('near_outcome',str(total)+('_clear'if independently_clear else '_other'))
            for role in RESEARCH:
                if role not in y and role not in (MACRO,LIQ):
                    add('near_missing',role)
    return {k:v1.save()for k,v1 in sorted(result.items())}

def csum(z):return sum(e['checks']for e in z.values())
def reconcile(x,y):
    rows=y['groups']['counts']
    macro=y['groups']['macro']
    detailed=x.get('detail',{})
    need(csum(x['outcome'])==y['total']==n(rows['all'],'reviews'),'outcome total')
    need(csum(detailed)==n(rows.get('unknown',{}),'reviews'),'extra sample')
    need(csum(x.get('signals',{}))==n(rows['all'],'pair'),'pair')
    need(csum(x.get('rug',{}))==n(rows['all'],'rug'),'rug')
    need(csum(x.get('rigid',{}))==csum(x.get('permitted',{}))<=csum(x.get('rug',{})),'pair approval')
    high=sum(q['checks']for s,q in y['groups']['ceiling']['both'].items()if int(s)>=9)
    need(csum(x.get('near',{}))==csum(x.get('near_outcome',{}))==high,'near total')
    need(csum(x.get('near_missing',{}))==sum(e['checks']*(12-int(s.split('_')[0]))for s,e in x.get('near_outcome',{}).items()),'missing')
    for g in x.values():
        for d in g.values():need(0<d['mints']<=d['checks']<=y['total'],'bounds')
    direct={k:v1['reviews']for k,v1 in rows.items()if k not in ('all','unknown','complete')}
    direct.update(detailed)
    for kind,rec in macro.get('complete',{}).items():
        name={'yes':'accepted','round_trip':'cost','impact':'full_impact'}.get(kind)
        if name:direct[name]=rec
    d=x['outcome']
    need(all(d[k]==rec for k,rec in direct.items()),'subcounts')
    need(set(d)-set(direct)<=set(['other_complete']),'unattributed')
    return high

def inputs():
    return {k:v.digest(HOME/k)for k in ('Rules.json','breakout.py','test_breakout.py','Details.md')}

def run(label,pin):
    lock=HOME/'Extra.json'
    need(v.digest(lock)==pin and json.loads(v.read(lock))['files']==inputs(),'design')
    need(v.digest(HOME/'Rules.json')==PIN,'initial seal')
    need(json.loads(v.read(HOME/'Rules.json'))['files']==r.design(),'initial source')
    need(json.loads(v.read(lock))['locked']<v.verify()['study'][1][1],'second window')
    need(label in ('a','b'),'cut')
    base=HOME/('period-'+label+'.json')
    data=json.loads(v.read(base))
    first,last,source,warm=v.ready_for(label,VETO)
    orig=v.ROOT/('saved-'+label+'.json')
    notes=json.loads(v.read(orig))
    need(data['veto']==v.digest(orig) and notes['window_sha']==v.digest(source),'period integrity')
    rows,miss,reasons=r.sample(first,last)
    need(v.breakdown(rows,reasons)==notes['counts']and v.encode(ref.countrows(rows,first,last))==v.encode(warm['stats']),'sample reproduction')
    need(r.compute(rows,reasons)==data['groups'],'primary reconciliation')
    z=summarize(rows,reasons)
    close=reconcile(z,data)
    result=dict(period=label,lock=pin,base=v.digest(base),n=data['total'],counts=z)
    path=HOME/('detail-'+label+'.json')
    need(path.resolve()==path,'address')
    if path.exists():need(v.read(path)==v.encode(result),'frozen')
    else:
        with path.open('xb')as f:f.write(v.encode(result))
    print(label,close,v.digest(path))
    for k,d in z.items():print(k,{p:r['checks']for p,r in d.items()})
if __name__=='__main__':run(*sys.argv[1:])
