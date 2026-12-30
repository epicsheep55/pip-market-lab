"""Pair the eight public signals by exact starting book and verify the upgrade."""
import hashlib,json,csv
from datetime import datetime
from fractions import Fraction as Q
from pathlib import Path
from statistics import mean
SEAL='7609fbcd1a9959a98ce34089dcac370909454cf36b07db73a157d6e20ff153ef'
def need(x):
    if not x:raise ValueError('Day result or software evidence mismatch')
def sha(b):return hashlib.sha256(b).hexdigest()
def at(t):return datetime.fromisoformat(t).timestamp()
def table(root,stamp):
    p=root.parent/'Pip-Markets'
    seal=(p/'SHA256SUMS.txt').read_bytes()
    need(sha(seal)==SEAL)
    sums={n:h for h,n in [s.split('  ',1)for s in seal.decode().splitlines()]}
    def data(n):
        z=p/n
        need(z.resolve()==z and z.is_file())
        b=z.read_bytes()
        need(sha(b)==sums[n])
        return b
    def rows(n):return list(csv.DictReader(data(n).decode('utf-8-sig').splitlines()))
    direct=root/'Desk'/'Reader-check.json'
    overlap=root/'Desk'/'Price-checks.json'
    need(overlap.resolve()==overlap and sha(overlap.read_bytes())=='fda4d71c4349dbc24add49dc5a4932caa8002457afe4d8d556ba071b20051ef8')
    startup=json.loads(overlap.read_bytes())
    need([startup['disjoint'][k]['n']for k in ('safety','sale','price','both','route')]==[46,30,26,27,8])
    need(startup['impact_total']+startup['unsupported_total']-27==startup['attempted']==61)
    revisit=root/'Desk'/'First-revisit.json'
    need(revisit.resolve()==revisit and sha(revisit.read_bytes())=='9d0cd3ca51b5f1698f084938c5a0115a7d471d94f60131a7f0b1ed6494446faf')
    need(direct.resolve()==direct and sha(direct.read_bytes())=='0e68aaf65366b6e83eb8cd605b0481d2b5d85473c175c526afb3a24f902c6e40')
    receipt=json.loads(data('Reliability/Checks.json'))
    need(receipt['checked_after_install']==918 and receipt['full']==2171 and receipt['watch_only']is True)
    need(receipt['same_wallet_snapshot']is True and receipt['source_files']==329 and receipt['ballot_lengths']==[12]*3)
    need(at(receipt['checked_utc'])<=stamp)
    brief=json.loads(data('Teams.json'))
    need(brief['metrics']['checks']==3924 and brief['summary']['measured']==405 and brief['summary']['up']==85)
    a=rows('Eight.csv');b=rows('DayLater.csv')
    short={r['symbol']:r for r in a};day={r['symbol']:r for r in b if r['source']=='pilot'}
    need(len(short)==len(day)==len(a)==8 and set(short)==set(day) and len(b)==511)
    details=[]
    for symbol,z in short.items():
        y=day[symbol]
        need(symbol.endswith('USDT') and z['yes']==y['yes'] and int(z['yes'])>=10 and z['wait']==y['pending']=='0')
        need(z['snapshot_utc']==y['decision_utc'] and z['ask_utc']==y['quote_utc'])
        need(Q(z['minimum_usdt'])==Q(y['minimum'])==5 and Q(z['ask'])==Q(y['ask'])>0)
        t=at(y['decision_utc'])
        need(900<=at(z['bid_utc'])-t<=1080 and 86400<=at(y['later_utc'])-t<=86580)
        need(0<=t-at(z['ask_utc'])<=120)
        for r,cap in ((z,6),(y,9)):
            need(abs(Q(r['bid'])/Q(r['ask'])*Q('99.8')-100-Q(r['modeled_net_pct']))<=Q(1,10**cap))
        details.append(dict(name=symbol[:-4],yes=int(z['yes']),ask=z['ask'],short=z['bid'],day=y['bid']))
    cases={}
    for fee in (0,20,50):
        changes={p:[Q(z[p])*Q(10000-fee,100)/Q(z['ask'])-100 for z in details] for p in ('short','day')}
        case={p:dict(mean=float(mean(seq)),wins=sum(v>0 for v in seq),
                worst=float(min(seq)),less=float(mean(sorted(seq)[:-1])),returns=list(map(float,seq)))for p,seq in changes.items()}
        case['better']=sum(a<b for a,b in zip(changes['short'],changes['day']))
        cases[str(fee)]=case
    need(cases['20']['short']['wins']==1 and cases['20']['day']['wins']==7 and cases['20']['better']==8)
    need(abs(cases['20']['day']['mean']-1.6362443)<1e-7)
    return dict(cases=cases,choices=details,checked=receipt['checked_utc'],version=receipt['manifest'],evidence=SEAL)
