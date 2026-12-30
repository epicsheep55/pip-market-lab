"""Check the extracted Pip research snapshot. Standard library only, no network."""
from __future__ import annotations
from pathlib import Path
import json,csv,math,re,hashlib
from decimal import Decimal as D
from collections import defaultdict, Counter
HERE=Path(__file__).resolve().parent
def check(ok,why):
    if not ok:raise ValueError(why)
def near(u,v,tol='0.00000003'):
    return abs(D(str(u))-D(str(v)))<D(tol)
def file(path):
    p=HERE/path
    check(p.resolve()==p and p.is_relative_to(HERE) and p.is_file(),'unexpected path')
    return p
def rows(path):
    with file(path).open('r',encoding='utf-8-sig',newline='')as f:
        return list(csv.DictReader(f))
def ledger(data):
    raw=rows('Trade-ledger.csv')
    groups=defaultdict(list)
    for r in raw:
        check(r['signal_utc']<r['buy_utc']<r['sell_utc'],'noncausal timestamps')
        value=lambda field:D(r[field+'_usd'])
        check(near(value('receipt')-value('principal')-value('gas')-value('deposit'),value('net')),'settlement')
        if r['experiment']=='SOL panel':
            groups[r['variant'],r['window']].append(value('net'))
    runs=rows('Strategy-runs.csv')
    check(len(runs)==120 and len(raw)==data['ledger_rows'],'wrong ledger size')
    unique=set()
    for s in runs:
        key=s['experiment'],s['window']
        check(key not in unique,'duplicate strategy');unique.add(key)
        a=groups[key]
        check(len(a)==int(s['n']) and sum(x>0 for x in a)==int(s['wins']),'wrong exits')
        check(near(sum(a),s['net']) and near(sum(a)-max(a,default=0),s['no_best']),'ledger net')
        check(near(D(s['marked'])-D(s['idle']),s['vs_idle']),'mark to market')
        check(near(D(s['before_network'])-D(s['fees']),s['net']),'cost deduction')
    print(f"{len(raw):,} closed records and {len(runs)} scenario summaries reconciled.")
def council(d):
    votes=rows('research/teams/creative-council/decisions.csv')
    totals=defaultdict(Counter);seen=set()
    for r in votes:
        v=r['votes'];k=r['period'];s=r['signal']
        check((k,s)not in seen and len(v)==15 and set(v)<=set('YNA'),'bad vote set');seen.add((k,s))
        check(int(r['veto'])==int(v[:2]!='YY'),'veto')
        for j in range(8):
            s=v[:12]+''.join(v[12+i]for i in range(3)if j&(1<<i))
            accepted=s.startswith('YY')and s.count('Y')>=len(s)-2
            totals[k][j]+=int(accepted)
            if j in (0,7):
                size=str(len(s))
                check(int(r['yes'+size])==s.count('Y')and int(r['signal'+size])==accepted,'quorum')
                check(accepted or r['fill'+size]=='0','unapproved fill')
                totals[k][size]+=int(r['fill'+size])
    scenarios=d['extra']['research']['panels']
    check(set(totals)==set(scenarios),'missing dates')
    for k,x in scenarios.items():
        blocks=x['rows']
        check(all(totals[k][i]==a['signal']for i,a in enumerate(blocks)),'total proposals')
        check(blocks[0]['n']==totals[k]['12'] and blocks[7]['n']==totals[k]['15'],'tickets')
        check(near(sum(x['effects']['net']),blocks[7]['net']-blocks[0]['net']),'marginal changes')
    print(f"{len(votes):,} voting clocks across five overlapping tests and all eight team combinations verified.")
def blind(d):
    ballot=rows('Blind-decisions.csv')
    names=d['ideas']['votes']
    check(len(ballot)==103 and len({r['id']for r in ballot})==103 and len(names)==6,'ballot count')
    for k,want in names.items():
        check(set(r[k]for r in ballot)<={'Y','N'}and sum(r[k]=='Y'for r in ballot)==want,'agent vote')
    for key in ('a','b'):
        for r in ballot:
            yes=r['guard_'+key]=='Y' and (r['pivot_'+key]=='Y' or r['trail_'+key]=='Y')
            check(('Y' if yes else 'N')==r[key.upper()],'prompt majority')
    print('618 masked judgments reconciled.')
def scanner(d):
    z=d.get('scan')
    if not z:return
    a=z['alignment']['all'];l=z['alignment']['leads']
    check(z['n']>=a['reviews']==z['good']>=l['reviews']==z['trials'][0]['ideas'],'scanner coverage')
    for x in (a,l):
        t=x['tests']
        check(sum(x['reasons'].values())==x['reviews'] and sum(x['raw'].values())==x['reasons']['verified']==t['total'],'archived quote sizes')
        check(sum(t[k] for k in ('unusable','impact','cost','ok'))==t['total']and t['ok']>=t['keep']>=0,'price validation')
        for key in ['main','initial']:
            v=x[key]
            check(sum(v['plans'].values())==x['reviews'] and len(v['yes4'])==4,'screening totals')
            check(t['total']>=v['matched']>=max(v['yes4'])>=min(v['yes4'])>=v['passed']>=v['keep']>=0,'shared price checks')
            check(v['keep']<=v['supported']<=v['matched'] and v['passed']<=v['tens']<=x['reviews'],'eligible sizes')
    check((a['main']['high'],a['main']['tens'],a['main']['passed'],a['main']['keep'])==(z['high'],z['tens'],z['approved'],z['exact_pass']),'original vote counts')
    for arm in ('main','initial'):
        series=a[arm]
        check(series['shared']+series['extra']==series['passed'] and series['shared']+series['actual_only']==z['real'],'overlap between paper and actual votes')
    actual=z.get('funded_votes')
    if actual:
        check(sum(z['notices'].values())==actual['approved'],'approval timing coverage')
        h=actual['histogram']
        check(len(h)==13 and len(actual['votes'])==12 and sum(h)==actual['n'] and actual['n']+actual['other']==z['n']-z['watch'],'recorded wallet-sized reviews')
        check(sum(h[10:])==actual['ten']>=actual['approved']and sum(actual['reasons'].values())==actual['n'],'recorded approvals')
        check(sum(k*v for k,v in enumerate(h))==sum(v['yes']for v in actual['votes']),'role counts')
        if actual['n']:
            check(h[actual['high']]==actual['peaks'] and sum(x['top_missing']for x in actual['votes'])==actual['peaks']*(12-actual['high']),'top ballot counts')
    follow=z.get('follow_prices')
    if follow:
        for key in ('near','full'):
            x=follow[key]
            check(x['tokens']<=x['reviews']and x['ready']<=min(x['kept'],x['room']),'price sample size')
            for mins in ('15','60'):
                y=x[mins]
                check(sum(y[k]for k in ('priced','waiting','missing'))==x['tokens'],'matched pools')
                check(y['positive']<=y['priced']and y['eligible']<=x['ready']and y['eligible']<=y['above']<=y['existing']<=y['priced'],'matched cost coverage')
    if z.get('storage'):
        s=z['storage']
        check(len(s['rows'])==follow['full']['tokens']and s['totals']['priced']==follow['full']['60']['priced'],'price counts')
        for k in ('existing','full_return','adverse','retained'):
            check(s['totals'][k]==sum(r['move']>r['levels'][k]for r in s['rows']if r['move']is not None),'account costs')
    for i,w in enumerate(d['matched']):
        if w is None:continue
        check(w['slot']==i and 0<=w['calls']<=2,'price sample')
        if 'new' in w:
            check(0<=w['old']<=12 and 0<=w['new']<=12 and 420000<=w['debit']<=w['amount']<=800000,'price size')
            check(not w['approved']or (w['new']>=10 and w['veto']==0 and w['support']==4 and w['matched'] and w['kind']=='price checks passed'),'unchecked paper vote')
    print(f"{z['good']:,} complete public reviews reconciled against the quote and sizing totals.")
def main():
    manifest=json.loads(file('manifest.json').read_bytes())
    for name,digest in manifest.items():
        check(hashlib.sha256(file(name).read_bytes()).hexdigest()==digest,'file changed '+name)
    d=json.loads(file('evidence.json').read_bytes())
    t=file('Results.html').read_text('utf8')
    raw=re.search(r'<script type="application/json" id="evidence">(.*?)</script>',t,re.S)
    check(raw and json.loads(raw[1])==d,'dashboard does not match the evidence file')
    ledger(d);council(d);blind(d);scanner(d)
    q=d['forecasts']['records']
    for record in q:
        a,b,c,p,z,lo,hi,R=record['values']
        check(all(math.isfinite(v)for v in record['values']) and min(a,b,c,p)>=0 and max(a,b,c,p)<=1,'probabilities')
        check(near(a+b+c,1,'.001') and 0<lo<=z<=hi,'distribution')
    print(f"{len(q)} price distributions checked. This is a snapshot, with no access to any account.")
if __name__=='__main__':main()

