"""Release a closed prefix of the price study. Does not contact the scanner."""
from fractions import Fraction
import json,sys,time
from pathlib import Path
from rule import study,scheduled,require,number,COINS
from sample_one import check_before_read,HERE,checkseal,path_at,get,put,b,sha,SEAL
RELEASED=HERE/'released'
def transport(o):
    if type(o)is Fraction:return str(o)
    if type(o)in(tuple,list):return [transport(v)for v in o]
    if type(o)is dict:return {k:transport(v)for k,v in o.items()}
    return o
def verified_record(i,raw,pin):
    v=json.loads(raw)
    require(type(v['index'])is type(v['scheduled'])is int and b(v)==raw and v['index']==i and v['scheduled']==scheduled(i)and v['seal']==pin,'bad record')
    require(number(v['checked'])and scheduled(i)<=v['checked'],'bad clock')
    if v['state']=='ready':
        check_before_read(v['health'],v['checked'],v['sent'],v['started'])
        require(v['health']['checked_at']>=scheduled(i),'health clock')
        require(all(number(v[k]) for k in ('sent','received','as_of','started'))and v['sent']-v['checked']<=15,'types')
        require(type(v['packet_sha256'])is str and all(k in '0123456789abcdef'for k in v['packet_sha256']),'sha')
        require(v['checked']<=v['sent']<=v['received']<scheduled(i)+90 and v['received']-v['sent']<=8,'capture clock')
        require(0<v['started']<=v['as_of']<=v['received'] and v['received']-v['as_of']<=120,'scanner clock')
        require(type(v['cycle'])is int and v['cycle']>0 and len(v['packet_sha256'])==64 and set(v['rows'])==set(COINS),'coverage')
        require(all(type(x)is list for x in v['rows'].values()),'rows')
    else:
        require(v['state']=='missing'and type(v.get('cause'))is str and 'rows'not in v,'missing')
    return v
def release(through,pin,clock):
    checkseal(pin)
    require(type(through)is int and through in range(1,13)and clock>=scheduled(4*through-1)+90,'unclosed')
    records={};manifest={}
    for i in range(4*through):
        f=path_at(i)
        if f.exists():
            raw=get(f)
            manifest[f.name]=sha(raw)
            records[i]=verified_record(i,raw,pin)
        else:
            require(not f.is_symlink(),'redirect')
            manifest[f.name]=None
            records[i]=dict(index=i,state='missing',cause='no_record')
    results=study(records,through)
    entries=[dict(index=k,state=r['state'],scheduled=scheduled(k),cause=r.get('cause'),
                  started=r.get('started'),as_of=r.get('as_of'),received=r.get('received'))for k,r in records.items()]
    return transport(dict(pin=pin,through=through,files=manifest,readings=entries,study=results))
def write(through,pin):
    result=release(through,pin,time.time())
    RELEASED.mkdir(exist_ok=True)
    name=RELEASED/f'quarter-{through:02d}.json'
    for p in range(1,through):
        older=RELEASED/f'quarter-{p:02d}.json'
        if not older.exists():continue
        x=get(older,4000000)
        require(x==b(release(p,pin,time.time())),'prior results changed')
    if name.exists():require(get(name,4000000)==b(result),'release mismatch')
    else:put(name,result)
    print('study',through,'ready',sum(x['state']=='ready'for x in result['readings']),sha(b(result)))
    for g,s in result['study']['summary'].items():
        convert=lambda k:'unknown' if s['primary'][k] is None else round(100*float(Fraction(s['primary'][k])),5)
        print(g,s['counts'],s['criteria'],'net and excess pct',convert('leader'),convert('gap'),'durable',s['flagged']['n'],'fit',len(s['clearing']))
if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit(2)
    write(int(sys.argv[1]),sys.argv[2])
