"""Independent archive audit for PIP-249. No ranking, prices in output, or external calls."""
from pathlib import Path
import sys, io, csv, hashlib, calendar, datetime as dt, json, zipfile
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[2]
WORK = LAB.parent
CLASSIC = WORK / 'pip-leap/architecture'
EIGHT = WORK / 'pip-eight-evidence'
FROZEN = 'c5924ac0f6544d178d1b5807bf97a1228f8a0807cc70a1cf95881b8ed08a65aa'
SCOPE = '5c279f667aaff081f0383327bb267c6497635a50bbc947fdece00cbf948766f4'
START, END = dt.date(2024,1,1), dt.date(2026,12,1)
DAYS = tuple((START+dt.timedelta(days=i)).isoformat() for i in range((END-START).days))
MON = [s for s in DAYS if s.endswith('-01')]
DAY_SEC = 86400
S = 10**8
PINS = {
    'pip-lab-v1/sectors/Downloads.json': 'ae0b5ff30fcfe112a017f9969e35d0f13534c08ee339039589bde4b0ec64ca62',
    'pip-lab-v1/solana_history/Downloads.json': '270afb2371e2a86b4f96531d1a1f44e1e66a97e80b2fc30ae727782fca6333cf',
    'pip-lab-v1/three_places/Source.json': 'ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8',
    'pip-lab-v1/later_archive/Manifest.json': 'd3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6',
    'pip-eight-evidence/sibling-index.json': '6aabc9a1da609100f744410f7a83b6ac332f8b0cf57cf235eaf5b2ef3c1fce51',
    'pip-leap/architecture/manifest.json': '761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078',
    'pip-lab-v1/field/0.json': '6f249f807869b73bad6faa7d3391cea53ca38e50470c1c18941a84871b7c1a20',
    'pip-lab-v1/field/1.json': '01f253da67144151953c95624bd6b0525d0717d4afa76c32374ae81fdae8347f'
}

def sha(data): return hashlib.sha256(data).hexdigest()
def need(ok, code):
    if not ok: raise ValueError(code)
def verify(path,digest):
    data=path.read_bytes()
    need(sha(data)==digest,path.name)
    return data

def fixed(s):
    a, _, b = s.partition(b'.')
    if not a.isdigit() or (b and not b.isdigit()) or len(b)>8:
        raise ValueError('bad nonnegative number')
    return int(a+b.ljust(8,b'0'))

def validate(bar):
    o,h,l,c,v,n = bar
    need(0<l<=min(o,c)<=max(o,c)<=h and (v>0)==(n>0), 'invalid bar')

def combine(bars):
    return (bars[0][0],max(b[1] for b in bars),min(b[2] for b in bars),bars[-1][3],
            sum(b[4] for b in bars), sum(b[5] for b in bars))

def daily(meta):
    p = LAB/'three_places'
    for name,checksum in meta['sources'].items():
        verify(p/name,checksum)
    result={}
    for pair, minimum in sorted(meta['minimum'].items()):
        name = pair.removesuffix('USDT')
        px=(p/('prices/'+name+'.csv')).read_bytes().splitlines()[1:]
        activity=(p/('support/'+name+'.csv')).read_bytes().splitlines()[1:]
        need(len(px)==len(activity)==2587,'daily records')
        data={}
        for date_offset,(x,y) in enumerate(zip(px,activity,strict=True)):
            day = dt.date(2019,11,1) + dt.timedelta(days=date_offset)
            d,*prices=x.split(b',')
            ts,v,end,n=y.split(b',')
            need(day.isoformat()==d.decode() and int(ts)==calendar.timegm(day.timetuple())*1000
                 and int(end)==int(ts)+86400000-1, 'daily UTC')
            bar = (*map(fixed,prices),fixed(v),int(n))
            validate(bar)
            need(bar[4]>0,'day with no volume')
            if START <= day < END: data[day.isoformat()] = bar
        need(tuple(data)==DAYS,'wrong daily range')
        result[name]=data
    return result

def read_month(path, digest, expected_count, stats):
    pair, cadence, month=path.stem.split('-',2)
    name=pair.removesuffix('USDT')
    interval={'5m':300,'1h':3600,'1d':86400}[cadence]
    y,m=map(int,month.split('-'))
    unit=1000 if y<2025 else 1000000
    start=calendar.timegm((y,m,1,0,0,0))
    stop=start+calendar.monthrange(y,m)[1]*DAY_SEC
    checksum=path.with_name(path.name+'.CHECKSUM').read_text('ascii').strip().split()
    need(len(checksum)==2 and checksum[1]==path.name and (digest is None or checksum[0]==digest),path.name)
    data=verify(path,checksum[0])
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        info,=archive.infolist()
        need(info.filename==path.stem+'.csv' and info.file_size<4000000,'member')
        lines=archive.read(info).splitlines()
    stats['files']+=1
    active=0
    last=start-interval
    days=defaultdict(dict)
    for row in lines:
        t,o,h,l,c,v,e,q,n,_,_,_=row.split(b',')
        tick,remain=divmod(int(t),unit)
        need(remain==0 and start<=tick<stop and tick>last and tick%interval==0, 'UTC sequence')
        last=tick
        if int(e)!=(tick+interval)*unit-1:
            need((name,month)==('TON','2026-06') and int(e)<(tick+interval)*unit-1,'unexpected partial')
            stats['truncated']+=1
            continue
        bar=(*map(fixed,(o,h,l,c,v)),int(n))
        validate(bar)
        quantity=bar[4]
        turnover=fixed(q)
        if not quantity:
            need(turnover==0 and bar[1]==bar[2],'malformed inactive')
            stats['inactive_intervals']+=1
        else:
            need(turnover>0,'empty turnover')
            if not bar[2]*quantity<=turnover*S<=bar[1]*quantity:
                stats['turnover_outside_bound']+=1
                need(bar[2]*quantity-S<=turnover*S<=bar[1]*quantity+S,'turnover')
            active+=1
        days[(tick-start)//DAY_SEC+1][(tick%DAY_SEC)//interval]=bar
    if expected_count is not None: need(active==expected_count,'count '+path.name)
    stats['raw_intervals']+=len(lines)
    stats['absent_intervals_in_files']+=(stop-start)//interval-len(lines)
    stats['active_intervals']+=active
    return {f'{month}-{d:02d}':b for d,b in days.items()},checksum[0]

def compare(ref, obs):
    fields='open high low close volume trades'.split()
    counts=Counter()
    differing=[]
    for k in sorted(ref.keys()&obs.keys()):
        counts['compared']+=1
        if ref[k]!=obs[k]:
            differing.append(k)
            for field,a,b in zip(fields,ref[k],obs[k],strict=True):
                if a!=b: counts[field]+=1
    return {'pairs':counts.pop('compared',0),'differences':len(differing),
            'fields':dict(counts),'examples':differing[:3]}

def summary(allowed, opening, close):
    return {'days_complete':len(allowed),'days_missing':len(DAYS)-len(allowed),
            'first_complete':min(allowed),'last_complete':max(allowed),
            'available_open':len(opening),'available_close':len(close)}

def process(entries, perday, checks):
    stats=Counter()
    available={}
    for path,digest,count in entries:
        days,checksum=read_month(path,digest,count,stats)
        need(not available.keys()&days.keys(),'overlap')
        available.update(days)
        checks[path.relative_to(WORK).as_posix()]=checksum
    hourly={}
    day={}
    strict={}
    coarse={}
    opening=set()
    close=set()
    for d,records in available.items():
        if 0 in records and records[0][4]:opening.add(d)
        if perday-1 in records and records[perday-1][4]: close.add(d)
        if len(records)!=perday:
            stats['partial_days']+=1
            continue
        x=[b for b in records.values() if b[4]]
        if not x: continue
        day[d]=combine(x)
        if len(x)==perday: strict[d]=day[d]
        if perday==1:continue
        for hr in range(24):
            chunk=[b for i in range(hr*(perday//24),(hr+1)*(perday//24))
                   if (b:=records[i])[4]]
            if chunk:hourly[(d,hr)]=combine(chunk)
        if all((d,hour) in hourly for hour in range(24)): coarse[d]=day[d]
    s={**summary(strict,opening,close),**stats,
       'active_in_all_hours_days':len(coarse),'all_slots_present_days':len(day),
       'available_first_and_last_on_incomplete_days':len((opening & close)-strict.keys()),
       'no_active_open_present_day':len(day.keys()-opening),
       'no_active_close_present_day':len(day.keys()-close),
       'missing_months':len(MON)-stats['files']}
    return s,hourly,day,strict

def run():
    verify(ROOT.parent/'Plan.md',FROZEN)
    verify(ROOT/'Scope.md',SCOPE)
    meta={Path(k).parent.name+'/'+Path(k).name:json.loads(verify(WORK/k,v)) for k,v in PINS.items()}
    tape=daily(meta['three_places/Source.json'])
    stats={n:dict(summary(t,t,t),cadence='1d') for n,t in tape.items()}
    cross={}
    checks={}
    base={}
    for collection in ('sectors','solana_history'):
        paths=defaultdict(list)
        for row in meta[collection+'/Downloads.json']['files']:
            if row['status']!='verified':
                need(row['symbol'] in ('TONUSDT','MATICUSDT') and row['http']==404,'missing')
                continue
            loc={'classic':CLASSIC/'archive','macro':EIGHT/'macro-archive','new':LAB/collection/'archive'}[row['folder']]
            r=row['info']
            paths[row['symbol'][:-4]].append((loc/r['file'],r['sha256'],r['usable']))
        for name,entries in sorted(paths.items()):
            s,h,d,f=process(entries,24,checks)
            if name in tape:cross[name+' daily_hourly']=compare(tape[name],f)
            else: stats[name]=dict(s,cadence='1h')
            if name in ('JUP','RAY','PYTH','SOL'):base[name]=(h,d)
    for n in ('TAO','ZEC'):
        entries=[(folder/r['file'],r['sha256'],r['hours'])
                 for label,folder in [('architecture/manifest.json', CLASSIC/'archive'),
                                      ('later_archive/Manifest.json',LAB/'later_archive')]
                 for r in meta[label]['sources'] if r['symbol']==n+'USDT']
        s,h,d,f=process(entries,24,checks)
        stats[n]=dict(s,cadence='1h')
    for n in ('BONK','JUP','ORCA','PYTH','RAY','WIF'):
        entries=[(EIGHT/'sibling-archive'/fn,*val)
                 for fn,val in sorted(meta['pip-eight-evidence/sibling-index.json'].items())
                 if fn.startswith(n+'USDT-')]
        s,h,d,f=process(entries,288,checks)
        if n in base:
            cross[n+' hourly_5m']=compare(base[n][0],h)
            cross[n+' daily_from_1h_5m']=compare(base[n][1],d)
            cross[n+' cadence']=s
        else: stats[n]=dict(s,cadence='5m')
    btc_dir=LAB/'teams/vibe_cross/archive'
    btc=[(btc_dir/('BTCUSDT-1d-'+m[:7]+'.zip'),None,None) for m in MON]
    cross['BTC daily_bulk']=compare(tape['BTC'],process(btc,1,checks)[3])
    sol=[(EIGHT/'candles/history'/('SOLUSDT-5m-'+m[:7]+'.zip'),None,None) for m in MON[:12]]
    s,h,d,f=process(sol,288,checks)
    cross['SOL hourly_5m']=compare(base['SOL'][0],h)
    cross['SOL daily_from_1h_5m']=compare(base['SOL'][1],d)
    cross['SOL cadence_2024']=s
    reference=json.loads((LAB/'three_places/Reference.json').read_bytes())
    mins={r['symbol']:r['notional'][0]['minNotional'] for r in reference['market']}
    need(mins==meta['three_places/Source.json']['minimum'],'minima')
    for p in ('field/0.json','field/1.json'):
        for pair,value in meta[p]['min'].items():
            if pair.endswith('USDT'):
                need(mins.setdefault(pair,value)==value,'minimum conflict')
    need(len(stats)==26 and len(mins)==15,'universe')
    return {'plan':FROZEN,'scope':SCOPE,'audit':sha(Path(__file__).read_bytes()),
            'months':len(MON),'days':len(DAYS),
            'per_source':stats,'cross_checks':cross,'pinned_receipts':PINS,
            'archives_verified':len(checks),'archive_digest':sha(json.dumps(checks,sort_keys=True).encode()),
            'symbol_days':len(DAYS)*len(stats),'complete_symbol_days':sum(s['days_complete'] for s in stats.values()),
            'later_usdt_minimums':mins,
            'without_reference':sorted(set(stats)-set(p[:-4] for p in mins))}

if __name__=='__main__':
    need(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'use Python 3.12 -B')
    result=run()
    encoded=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
    path=ROOT/'Coverage.json'
    if sys.argv[1:]==['--record']:
        with path.open('xb') as f:f.write(encoded)
    else:
        need(sys.argv[1:]==[] and path.read_bytes()==encoded,'audit differs')
    print('verified',result['archives_verified'],'archive files',sha(encoded))
