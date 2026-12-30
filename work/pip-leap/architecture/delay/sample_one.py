"""A manual, single local observation. No schedule and no order capability."""
import json,time,hashlib,sys
from pathlib import Path
from rule import COINS,GROUPS,MAP,scheduled,ORIGIN,number,require

HERE=Path(__file__).resolve().parent
OUT=HERE/'observed'
SEAL=HERE/'Design.json'
BASE=HERE.parent/'comparison'
PUBLIC=HERE.parents[3]/'outputs'/'crypto_consensus'
MODULES=('Plan.md','rule.py','sample_one.py','test_delay.py','settle.py')
SHARED={'sample.py':'c11efa8b0fbb0e74157a95c98db192e327a09616b0a597f10f7ba5de699b8325'}
MODEL={'agents/spot_panel.py':'e36ab52742f5d44ef9555d78075ffb8dd452b1489fd5b08be1e0e83d066abd5c',
'data/spot_teams.py':'8165e14f20316657f0d27ffa52a908aca2735804037edc2eec73d701688f1b27',
'data/market_checks.py':'7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107',
'core/market_history.py':'09d61c6646e6871d9977d3ace3b0d6a96686ee140f859beaacd5ae52b4f92aac'}
FIELDS='at valid_until base quote symbol team bid ask bid_size ask_size min_order yes waiting passed vetoes'.split()
def b(j):return json.dumps(j,separators=(',',':'),sort_keys=True,ensure_ascii=True,allow_nan=False).encode()
def sha(blob):return hashlib.sha256(blob).hexdigest()
def put(p,v):
    raw=b(v)
    require(p.resolve()==p and not p.is_symlink()and p.parent.resolve()==p.parent and not p.exists(),'destination')
    with p.open('xb')as f:f.write(raw)
    require(p.read_bytes()==raw,'write')
    return sha(raw)
def get(p,cap=1000000):
    require(p.resolve()==p and p.is_file()and p.stat().st_size<=cap,'path')
    return p.read_bytes()
def design():
    return dict(files={k:sha(get(HERE/k))for k in MODULES},reader=SHARED,panel=MODEL,origin=ORIGIN,end=scheduled(47)+90,
                captures=[scheduled(i)for i in range(48)],baskets=GROUPS)
def checkseal(pin):
    z=get(SEAL)
    require(sha(z)==pin,'seal')
    q=json.loads(z)
    require(number(q['at'])and q['at']<ORIGIN and b(q['terms'])==b(design()),'changed plan')
def sources():
    for base,files in ((PUBLIC,MODEL),(BASE,SHARED)):
        for k,h in files.items():require(sha(get(base/k))==h,'version')
def lock():
    now=time.time()
    require(now<ORIGIN and not SEAL.exists(),'late or already frozen')
    OUT.mkdir(exist_ok=True)
    require(OUT.resolve()==OUT and not any(OUT.iterdir()),'prior observations')
    sources()
    print('fixed',put(SEAL,dict(at=now,terms=design())),'until',scheduled(47)+90)
def subset(packet,sent,received,index):
    """Keep public data for the specified markets only. No server-supplied prose."""
    require(scheduled(index)<=sent<=received<scheduled(index)+90 and received-sent<=8,'clock')
    stamp=packet['as_of']
    boot=packet['started']
    require(number(stamp)and number(boot)and 0<boot<=stamp<=received and received-stamp<=120 and stamp<=sent+8,'packet_time')
    require(packet['saved']is True and packet['research']is True and packet['trading']is False and packet['state']=='ready','not_research')
    require(packet['ticket']==.82 and packet['deduction']==.002 and packet['fresh_for']==120,'config')
    require(type(packet['cycle'])is int and packet['cycle']>0,'cycle')
    keys={k+'USDT':k for k in COINS}
    rows={k:[]for k in COINS}
    for group in packet['teams']:
        for r in group['rows']:
            if type(r)is not dict or type(r.get('symbol'))is not str or r['symbol']not in keys:continue
            name=keys[r['symbol']]
            small={k:r[k]for k in FIELDS if k in r}
            if (group['key']!=MAP[name] or any(type(group.get(k))is not int for k in ('count','rounds','faults')) or
                group.get('faults')!=0 or group.get('error') or
                group.get('rounds')!=packet['cycle'] or group.get('count')!=len(group['rows'])):small['team']='wrong_group'
            vs=r.get('votes')
            if type(vs)is list and len(vs)<=20:
                small['votes']=[dict(agent=v.get('agent'),vote=v.get('vote'))if type(v)is dict else {}for v in vs]
            if len(b(small))>5000:small={}
            rows[name].append(small)
    return dict(index=index,scheduled=scheduled(index),state='ready',sent=sent,received=received,started=boot,as_of=stamp,
             cycle=packet['cycle'],rows=rows,packet_sha256=sha(b(packet)))
def path_at(index):
    scheduled(index)
    return OUT/f'{index:02d}.json'
def health_check(att,start):
    need={'checked_at','healthy','guardian_fresh','supervisor_fresh','workers_online','workers_with_recent_ballots','mode'}
    require(type(att)is dict and set(att)==need,'health')
    require(all(att[k]is True for k in ('healthy','guardian_fresh','supervisor_fresh'))and att['mode']=='watch-only','health')
    require(all(type(att[k])is int and att[k]==12 for k in ('workers_online','workers_with_recent_ballots')),'health')
    require(number(start)and number(att['checked_at'])and 0<=start-att['checked_at']<=15,'health')
def check_before_read(att,checked,sent,boot):
    health_check(att,checked)
    require(number(sent) and number(boot) and 0<boot<=att['checked_at']<=checked<=sent and
            0<=sent-att['checked_at']<=15,'health_timing')
def watch(hexdata,clock,index):
    try:
        require(type(hexdata)is str and 4<len(hexdata)<1500,'health')
        payload=json.loads(bytes.fromhex(hexdata))
        health_check(payload,clock)
        require(payload['checked_at']>=scheduled(index),'health')
        return payload
    except (ValueError,TypeError,KeyError):
        return None
def one(index,pin,mode):
    checkseal(pin)
    fp=path_at(index)
    now=time.time();t=scheduled(index)
    require(now>=t and not fp.exists()and OUT.resolve()==OUT,'outside start or duplicate')
    def missing(reason):
        return dict(index=index,scheduled=t,state='missing',cause=reason)
    att=watch(mode,now,index)
    if now>=t+90:rec=missing('missed')
    elif att is None:rec=missing('watch_unverified')
    else:
        try:
            sources()
            sys.path.insert(0,str(BASE))
            import sample
            require(Path(sample.__file__).resolve()==BASE/'sample.py','reader')
            sent,end,packet=sample.readlocal()
            check_before_read(att,now,sent,packet['started'])
            rec=subset(packet,sent,end,index)
        except Exception as err:
            reason=str(err)if type(err)is ValueError and str(err)in ('clock','health_timing','version','unavailable','expired','roster','packet_time','config','response')else type(err).__name__
            rec=missing(reason)
    rec.update(checked=now,seal=pin,health=att)
    d=put(fp,rec)
    print(index,rec['state'],rec.get('cause','current'),d)
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:lock()
    elif len(sys.argv)==5 and sys.argv[1]=='take':
        one(int(sys.argv[2]),sys.argv[3],sys.argv[4])
    else:raise SystemExit(2)
