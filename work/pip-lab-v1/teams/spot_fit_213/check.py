"""End-to-end offline arithmetic, signed-file and local-link checks for PIP-213."""
from pathlib import Path
from datetime import datetime, UTC
from decimal import Decimal as D
from urllib.parse import unquote, urlparse
import csv, sys, re, json, hashlib, subprocess
assert __debug__ and sys.version_info[:2]==(3,12)
assert sys.argv[1:] in (['seal'],['check'])
root=Path(__file__).resolve().parent
def read(p):
    return json.loads(p.read_bytes())
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def check_digests(base,values):
    assert all(digest(base/k)==v for k,v in values.items())
for p in ['study.py','verify/reference.py','verify/study_v2.py','verify/supplement.py','verify/reconcile.py']:
    src=root/p
    cp=subprocess.run([sys.executable,'-B','-I','-S',src.name,'check'],cwd=src.parent,capture_output=True,text=True)
    if cp.returncode:
        print(cp.stdout[:600],cp.stderr[:600])
        raise RuntimeError('Failed '+p)
review=read(root/'verify/Receipt.json')
check_digests(root/'verify',review['sha256'])
match=read(root/'verify/Match.json')
assert match['comparisons']==10636 and match['differences']==[]
x=read(root/'Summary.json')
r=list(csv.DictReader((root/'Sizing.csv').read_text(encoding='utf8').splitlines()))
assert len(r)==252 and len({(a['venue'],a['base'],a['cents']) for a in r})==252 and len(r[0])==39
k=[a for a in r if a['venue']=='kucoin']
z=[a for a in r if a['venue']=='kraken']
def count(a,key):
    return sum(r[key]=='True' for r in a)
fit='quantity_both_sides_and_stress'
assert (len(k),len(z),count(k,fit),count(z,fit),count(k,'funds_ok'))==(147,105,93,0,147)
assert (count(z,'entry_value_ok'),count(z,'stress_value_ok'),count(z,'zero_fee_base_ok'),count(k,'zero_fee_base_ok'))==(60,15,0,93)
assert (count(k,'stress_value_ok'),count(k,'ask_size_ok'),count(k,'bid_size_ok'))==(147,147,147)
assert all(a['base_ok']==a['zero_fee_base_ok'] for a in r)
assert all(a['base_ok']==a[fit] for a in r)
sixty=[a for a in k if a['cents']=='62' and a[fit]=='True']
fitting={a['base'] for a in sixty}
assert fitting=={'BNB','BTC','ETH','SOL','XRP'}
assert {a['base'] for a in k if a['cents']=='42' and a[fit]=='True'}=={'ETH','SOL','XRP'}
assert (min(D(a['roundtrip_loss']) for a in sixty),max(D(a['roundtrip_loss']) for a in sixty))==(D('0.001239498806'),D('.001291300'))
assert count(sixty,'under_size_allowance')==count(sixty,'under_allowance')==5
report=(root/'README.md').read_text(encoding='utf8')
for a in sixty:
    row=next(t for t in report.splitlines() if t.startswith('| '+a['base']+' |'))
    parts=[p.strip() for p in row.strip('|').split('|')]
    d=x['markets']['kucoin'][a['base']]
    assert D(parts[1])==D(d['instrument']['min_base']) and D(parts[2])==D(a['qty']) and parts[3]==str(d['first_working_cent'])+'¢'
    assert parts[4:]==['$'+format(D(a[t]),'.6f') for t in ('cash_left','sale_net','stress_net')]
for a in z:
    if a['cents']=='62':
        assert '$'+format(D(x['markets']['kraken'][a['base']]['min_base_value']),'.6f')+' for '+a['base'] in report
cal=read(root/'verify/Extra.json')['calendar']
sales=list(csv.DictReader((root/'../price_room/Sales.csv').read_text(encoding='utf-8-sig').splitlines()))
for period,v in cal.items():
    chosen=[a for a in sales if a['key']=='majors|11|'+period]
    assert len(chosen)==124
    for group,flag in [('fit5',True),('blocked2',False)]:
        group_rows=[a for a in chosen if (a['symbol'].removesuffix('USDT') in fitting)==flag]
        net=sum(int(r['base_10']) for r in group_rows)
        assert net==v[group+'_change_micro'] and len(group_rows)==v[group+'_count']
        assert ('+' if net>0 else '−')+'$'+format(abs(D(net))/1000000,'.6f')+' on '+str(len(group_rows))+' sales' in report
    assert sum(int(r['base_10']) for r in chosen)==x['prior_fee_only'][period]['nominal_cash_change_micros']
links=0
for p in root.rglob('*.md'):
    for link in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf8')):
        u=urlparse(link)
        if u.scheme:
            assert u.scheme=='https'
        elif u.path:
            dest=(p.parent/unquote(u.path)).resolve()
            if dest!=root/'Receipt.json' or sys.argv[1]=='check':
                assert dest.exists(),(p.name,link)
            links+=1
files={p.relative_to(root).as_posix():digest(p) for p in sorted(root.rglob('*')) if p.is_file() and p!=root/'Receipt.json'}
record={'worker_roles':['Study lead','Independent reviewer'],'public_gets':5,'market_references':12,
        'open_or_submitted_orders':0,'scenario_rows':252,'missing_pair_rows':42,'archived_sales':248,
        'independent_fields':match['comparisons'],'differences':0,'local_links':links,'sha256':files}
if sys.argv[1]=='seal':
    with (root/'Receipt.json').open('x',encoding='utf8',newline='\n') as f:
        json.dump({'at':datetime.now(UTC).isoformat(),'python':sys.version.split()[0],**record},f,indent=2,sort_keys=True)
        f.write('\n')
else:
    original=read(root/'Receipt.json')
    assert {k:original[k] for k in record}==record
print('PIP-213 verified',len(files),'files',links,'references',len(r),'rows',match['comparisons'],'independent checks')
