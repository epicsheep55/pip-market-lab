"""Offline chronology audit. No project imports and no external lookups."""
import csv, gzip, hashlib, json, math, struct
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
RUN=ROOT/'run01'
INPUT=ROOT/'inputs'
MOOD=ROOT/'teams/mood'
QUALITY=ROOT/'teams/tape/output'
def j(p):return json.loads(p.read_bytes())
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def t(m):return int(datetime.strptime(m,'%Y-%m').replace(tzinfo=timezone.utc).timestamp())
def iso(i):return datetime.fromtimestamp(i,timezone.utc).isoformat().replace('+00:00','Z')
def verify(u,context):
    if not u: raise ValueError(context)
def net(size,ratio,bp,fee):return math.floor(size*((10000-bp)/10000)**2*ratio)-size-2*fee
frozen=j(ROOT/'protocol.json')['data']
receipt=j(RUN/'receipt.json')
verify(h(ROOT/'protocol.json')==receipt['plan'],'protocol')
for rec in receipt['records']:verify(h(RUN/f"arm-{rec['worker']:02d}.json")==rec['sha'],'ledger')
verify(h(MOOD/'daily.csv')==frozen['mood'],'sentiment')
mood={int(r['t']):int(r['value']) for r in csv.DictReader((MOOD/'daily.csv').open())}
ms=j(MOOD/'source.json')
verify(h(MOOD/ms['raw_file'])==ms['raw_sha256'],'raw mood')
raw_mood={int(d['timestamp']):int(d['value']) for d in j(MOOD/ms['raw_file'])['data'] if t('2024-07')<=int(d['timestamp'])<t('2026-12')}
verify(mood==raw_mood,'export coverage')
plan={'majors':('2024-08','2025-08','2026-02','2026-08'),'solana':('2025-01','2025-12','2026-06','2026-12')}
phases=['explore','validation','later']
hours=[24,12,24,12,48,12,24,24,12,96,24,24]
report={'scope':'Local observation timing and price tests. Counts across paths are ledger checks, never independent trials. Money in microdollars. Dates UTC.','plan_sha256':receipt['plan'],'mood_credit':'Alternative.me Crypto Fear & Greed Index (Bitcoin) https://alternative.me/crypto/fear-and-greed-index/','publication_time_verified':False,'missing_mood_day':[iso(d) for d in range(t('2024-07'),t('2026-12'),86400) if d not in mood],'baskets':{}}
def indicators(series):
    """Reconstruct 15 signals using only the specified preceding hours, oldest first."""
    if any(not b[0] for b in series):return None
    close=[b[3] for b in series]
    q=[b[4] for b in series]
    mean=lambda x:math.fsum(x)/len(x)
    window=close[144:]
    level=mean(window)
    dispersion=math.sqrt(mean([(v-level)**2 for v in window]))
    last=close[167]
    changes=[b-a for a,b in zip(close[153:167],close[154:])]
    move=sum(map(abs,changes))
    return [last/close[k]-1 for k in [166,161,143,95,0]]+[
        last/max(b[1] for b in series[143:167])-1,
        4*sum(q[162:])/sum(q[138:162]),
        sum(b[6] for b in series[162:])/sum(q[162:]),
        mean([abs(b[3]/b[0]-1) for b in series[120:144]]),
        sum(z for z in changes if z>0)/move if move else 0.5,
        last/level-1,(last-level)/dispersion if dispersion else 0,
        mean(close[160:])/level-1,mean(close[159:167])/mean(close[143:167])-1,sum(q[144:])]
def audit(group):
    for ext,pin in frozen['sources'][group].items():verify(h(INPUT/(group+'.'+ext))==pin,'tape')
    meta=j(INPUT/(group+'.json'))
    syms,start,n=meta['symbols'],meta['start'],meta['hours']
    bounds=list(map(t,plan[group]))
    verify(start+(n*3600)==bounds[-1]==meta['end'] and start+168*3600<=bounds[0] and len(syms)==7,'bounds')
    buf=(INPUT/(group+'.bin')).read_bytes()
    verify(len(buf)==7*n*56,'bar dimensions')
    data={s:list(struct.iter_unpack('<7d',memoryview(buf)[a*56*n:(a+1)*56*n])) for a,s in enumerate(syms)}
    del buf
    status={}
    if group=='solana':
        verify(h(QUALITY/'SHA256SUMS')==meta['source'],'quality provenance')
        hashes={line.split()[1]:line.split()[0] for line in (QUALITY/'SHA256SUMS').read_text().splitlines()}
        verify(h(QUALITY/'quality.csv.gz')==hashes['quality.csv.gz'],'quality hash')
        with gzip.open(QUALITY/'quality.csv.gz','rt') as src:
            for r in csv.DictReader(src):
                a=r['symbol']; k=(int(r['t'])-start)//3600
                if not 0<=k<n:continue
                state=r['status']
                valid=state in ('ok','sparse')
                verify(valid==bool(data[a][k][0]),('quality mismatch',a,k))
                status[a,k]=(state,int(r['first_active']) if valid else None)
        verify(len(status)==len(syms)*n,'quality dimensions')
    c=Counter()
    diagnostics=report['baskets'][group]={'checks':c,'coverage':{},'phase':{},'unresolved_standard':[],'mood_sensitivity_standard':[]}
    def clock(i):return start+i*3600
    def idx(ts):return (ts-start)//3600
    for sym,tape in data.items():
        diagnostics['coverage'][sym]=dict(Counter(status.get((sym,k),('hourly',0))[0] for k in range(idx(bounds[0]),n)))
    mood_select=[]
    idx_exp=168
    with (INPUT/(group+'.jsonl')).open() as src:
        for line in src:
            i,reading,rows=json.loads(line)
            verify(i==idx_exp and clock(i)%21600==0 and len(rows)==7,'schedule')
            idx_exp+=6
            c['feature_times']+=1
            day=clock(i)//86400*86400
            verify(reading==mood.get(day-86400),'mood lag')
            c['missing_mood_decisions']+=reading is None
            elig=0
            candidates=[]
            for sym,reported in zip(syms,rows):
                f=indicators(data[sym][i-168:i])
                verify((reported is None)==(f is None),('history',i,sym))
                if f is None:
                    c['ineligible_asset_reviews']+=1
                    continue
                elig+=1
                verify(len(reported)==15 and all(math.isclose(x,y,abs_tol=1e-13,rel_tol=1e-13) for x,y in zip(f,reported)),('feature',i,sym))
                c['feature_numbers']+=15
                if f[0]>0 and f[2]<0:candidates.append((f[2],sym))
            if clock(i)>=bounds[0]:
                c['under_four_reviews']+=elig<4
                if elig>=4 and candidates:mood_select.append((i,min(candidates)[1],day))
    verify(idx_exp==n,'feature end')
    def sentiment(left,right,lag):
        last=-1
        cash=8000000
        count=0
        unknown=None
        empty=[]
        for k,s,day in mood_select:
            if not left<=k<right or k<=last or k+25>=right or mood.get(day-86400*lag,101)>35:continue
            size=min(620000,(cash//10-6200)//10000*10000)
            if size<420000:continue
            bar=data[s]
            entry=bar[k+1][0]
            if not entry:
                empty.append([s,iso(clock(k+1))])
                continue
            for h0 in range(k+1,k+26):
                o,_,l=bar[h0][:3]
                if not o:
                    unknown=clock(h0)
                    break
                if h0==k+25 or l<=entry*.85:
                    last=h0
                    cash+=net(size,o/entry if h0==k+25 else min(.85,o/entry),20,3100)
                    count+=1
                    break
            if unknown:break
        return dict(n=count,net=None if unknown else cash-8000000,unknown=iso(unknown) if unknown else None,no_entry=empty)
    worst=None
    max_delay=None
    for arm,duration in enumerate(hours,1):
        book=j(RUN/f'arm-{arm:02}.json')['books'][group]
        verify(book['duration']==duration and book['id']==arm,'duration')
        for path in book['outcomes']:
            phase=path['phase']; scenario=path['scenario']
            phase_num=phases.index(phase)
            left,right=map(idx,bounds[phase_num:phase_num+2])
            verify((path['start'],path['end'])==plan[group][phase_num:phase_num+2],'labels')
            c['paths']+=1
            sol=data[next(s for s in syms if s.startswith('SOLUS'))]
            bh=net(620000,sol[right-1][0]/sol[left+1][0],path['bps'],path['fee'])
            verify(bh==path['hold_sol'],'benchmark')
            c['benchmark_checks']+=1
            if scenario=='standard':
                p=diagnostics['phase'].setdefault(phase,{'aggregate_checks':Counter(),'hold_sol':bh,'entry_hour':iso(clock(left+1)),'exit_hour':iso(clock(right-1))})['aggregate_checks']
                p['no_entry']+=path['audit'].get('no_entry',0)
                if arm==8:
                    ds=[sentiment(left,right,lag) for lag in (1,2)]
                    verify((ds[0]['net'],ds[0]['n'],len(ds[0]['no_entry']))==(path['net'],path['n'],path['audit'].get('no_entry',0)),'mood baseline')
                    diagnostics['mood_sensitivity_standard'].append({'phase':phase,'one_day':ds[0],'two_days':ds[1]})
            prior=-1
            wick_cash=8000000
            for d,s,entry,exit,reason,size,ratio,pnl,cash in path['trades']:
                i,a,b=map(idx,(d,entry,exit))
                verify(d%21600==0 and entry==d+3600 and exit%3600==0 and left<=i and a+duration<right and a<=b<=a+duration and prior<i,'time')
                prior=b
                bars=data[s]
                e=bars[a][0]
                verify(all(v[0]>0 for v in bars[a:b+1]),'active')
                verify(all(v[2]>.85*e for v in bars[a:b]),'no earlier stop')
                o,_,l=bars[b][:3]
                if reason=='stop':
                    verify(b<a+duration and l<=.85*e,'stop hour')
                    raw=min(.85,o/e)
                else:
                    verify(reason=='time' and b==a+duration,'time hour')
                    raw=o/e
                verify(round(raw,12)==ratio and net(size,raw,path['bps'],path['fee'])==pnl,'ratio')
                c['closed_ledger_rows']+=1
                if scenario=='standard':
                    p['closed_rows']+=1
                    p['stop']+=reason=='stop'
                    p['gap_stop']+=reason=='stop' and raw<.85
                    p['same_hour_stop']+=reason=='stop' and a==b
                    if status:
                        st,offset=status[s,a]
                        pst,poffset=status[s,b]
                        p['sparse_entry']+=st=='sparse'
                        p['late_entry']+=offset>0
                        p['late_time_exit']+=reason=='time' and poffset>0
                        p['late_either']+=offset>0 or (reason=='time' and poffset>0)
                        if max_delay is None or offset>max_delay['first_slot_minute']:
                            max_delay={'first_slot_minute':offset,'phase':phase,'arm':arm,'symbol':s,'entry_label':iso(entry)}
                    if reason=='stop' and (worst is None or l/e<worst['low_ratio']):
                        worst={'arm':arm,'phase':phase,'asset':s,'entry_hour':iso(entry),'entry_price':e,'stop_hour':iso(exit),'open':o,'low':l,'low_ratio':l/e,'used_ratio':ratio}
                    if arm==10 and group=='majors':
                        verify(min(620000,(wick_cash//10-6200)//10000*10000)==size,'wick sizing diverged')
                        wick_cash+=net(size,l/e if reason=='stop' else raw,20,3100)
            if arm==10 and group=='majors' and scenario=='standard':
                diagnostics['phase'][phase]['long_hold_standard']={'n':path['n'],'net':path['net'],'replace_every_stop_by_hour_low_net':wick_cash-8000000,'best_trade':max(path['trades'],key=lambda u:u[7])[:8],'without_best':path['without_best']}
            u=path['unresolved']
            if u:
                c['unresolved_paths']+=1
                a,b=map(idx,(u['entry'],u['unknown']))
                s=u['asset']
                verify(left<=a-1 and prior<a-1 and a+duration<right and a<b<=a+duration and not data[s][b][0] and all(v[0] and v[2]>.85*data[s][a][0] for v in data[s][a:b]) and path['net'] is None,'halt')
                if scenario=='standard':
                    diagnostics['unresolved_standard'].append([phase,arm,s,iso(clock(a)),iso(clock(b))])
    diagnostics['worst_stop_hour_low_standard']=worst
    if max_delay:diagnostics['latest_entry_slot_example_standard']=max_delay
for basket in plan:audit(basket)
report['status']='PASS'
(HERE/'receipt.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
print(json.dumps(report,indent=1))
