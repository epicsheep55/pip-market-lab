"""PIP-36. Independent tape-to-decision, account and stop-clock audit. No production imports."""
import datetime,hashlib,json,sys,struct,zipfile,io
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
HERE=Path(__file__).resolve().parent
F=HERE.parents[2]/'fresh2'
PRE=HERE.parent/'pre2'
sha=lambda blob:hashlib.sha256(blob).hexdigest()
def verified(path,digest):
    raw=path.read_bytes()
    assert sha(raw)==digest,path.name
    return raw
PINS={'Protocol.json':'e9ddcbc69cd0a8af02986b067e57aa9521b57e959bd7cfb06538ed44522073ff',
      'Archives.json':'b1d2d4f43a7b940d67ae5b959111a124f6b049199acd387e089683b0a54b7de1',
      'Prepared.json':'bf6a813f3403816fa60239769d1aa15d241f4511b95a11e8949bd8540171063b',
      'trial01/Receipt.json':'5e05950761adfe5edd7d507ded331594252187a35306e8d34b7203b6571f6db4'}
preseal='300de9c92221687dacf9bca551329c9e10771a7868836400aff8dae2e6c8c09f'
verified(PRE/'shadow.py',preseal)
sys.path.insert(0,str(PRE))
import shadow as x
protocol,archives,prepared,trial=(json.loads(verified(F/k,v)) for k,v in PINS.items())
for name,digest in protocol['design']['files'].items():verified(F/name,digest)
assert trial['source']==PINS['Prepared.json'] and trial['pin']==prepared['pin']==archives['pin']==PINS['Protocol.json']
assert prepared['archive']==PINS['Archives.json']
assert tuple(protocol['design']['roster'])==x.SYMBOLS and protocol['design']['seed']==8000000
assert protocol['design']['cases']==[[k,*v]for k,v in x.CASES.items()]
assert [protocol['design']['holds'][i-1]for i in [10,13,14,15]]==[96,96,24,24]
binary=verified(F/'hours.bin',prepared['binary'])
series=x.Series(binary)
selected,cov=series.signals()
assert cov==prepared['months']
ngood=sum(10*n>=7*d for n,d in cov.values())
eligible=sum(n for n,d in cov.values())
quality=ngood>=18 and eligible*10>=7*len(x.SLOTS)
assert (eligible,len(x.SLOTS),ngood,quality)==(prepared['full'],prepared['dates'],prepared['eligible'],prepared['coverage_pass'])
counts={s:0 for s in x.SYMBOLS}
widths=Counter()
def col(j,i,k):return struct.unpack_from('<d',binary,(x.TOTAL*j+i)*56+k*8)[0]
def date(unix):return datetime.datetime.fromtimestamp(unix,datetime.timezone.utc).strftime('%Y-%m-%d %H:%M')
def hour(unix):return (unix-x.ORIGIN)//3600
def valid(i):return [s for s in range(7)if series.eligible(s,i-168,i)]
def add_candidates():
    selected[14]=[];selected[15]=[]
    rows=verified(F/'available.jsonl',prepared['features']).splitlines()
    assert len(rows)==len(x.SLOTS)
    checked=0
    exact_cap=0
    for i,line in zip(x.SLOTS,rows):
        stamp,_,features,flags=json.loads(line)
        assert stamp==i and len(flags)==len(features)==7
        usable=valid(i)
        widths[len(usable)]+=1
        assert [s for s,v in enumerate(features)if v is not None]==usable
        assert not any(flags[s] for s in range(7)if s not in usable)
        up=0;dip=[];demand=[]
        for s in usable:
            counts[x.SYMBOLS[s]]+=1
            p=series.cl[s];end=p[i-1]
            r1,r6,r24,r72,week=[end/p[i-1-t]-1 for t in [1,6,24,72,167]]
            assert features[s][:5]==[r1,r6,r24,r72,week]
            up+=int(r24>0)
            if r1>0 and r6<0 and r72>0 and week>0:dip.append((r6,s))
            recent=[col(s,k,4)for k in range(i-6,i)]
            prior=[col(s,k,4)for k in range(i-30,i-6)]
            bought=[col(s,k,6)for k in range(i-6,i)]
            v,b,t=(sum(D(str(q))for q in values) for values in [recent,prior,bought])
            change=D(str(end))-D(str(p[i-7]))
            cap=D('.08')*D(str(p[i-7]))
            exact_cap+=int(change==cap)
            good=0<change<=cap and v*4>=D('1.5')*b and t>D('.55')*v
            assert good==flags[s] and features[s][7]==sum(bought)/sum(recent)
            if good and r24>0:demand.append((-sum(bought)/sum(recent),s))
            checked+=1
        backdrop=len(usable)>=4 and 2 in usable and series.cl[2][i-1]>max(series.cl[2][i-73],series.cl[2][i-168])
        selected[14].append([i,min(dip)[1] if backdrop and dip else None])
        selected[15].append([i,min(demand)[1] if len(usable)>=4 and 5*up>=3*len(usable) and demand else None])
    return checked,exact_cap
checked,exact_cap=add_candidates()
assert {s:v for s,v in counts.items() if v}==prepared['complete_history']
assert not any(j is not None and j!=k for (i,j),(t,k)in zip(selected[13],selected[10]))
assert all(sum(z>0 for z in series.op[j])==prepared['rows'][sym] for j,sym in enumerate(x.SYMBOLS))
first_btc_missing=[i for i in range(x.OFFSET['2018-02']+1,x.TOTAL) if not series.op[2][i]]

def boundaries():
    # Only first/last timestamp fields and the missing October BTC clock, no raw price replay.
    bounds={};october=set()
    for f in archives['files']:
        if f['status']!='verified':continue
        sym,month=f['symbol'],f['month']
        name=sym+'-1h-'+month
        raw=verified(F/'archive'/(name+'.zip'),f['meta']['sha256'])
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            lines=z.read(name+'.csv').splitlines()
        bounds[sym,month]=(int(lines[0].split(b',',1)[0]),int(lines[-1].split(b',')[6]))
        if (sym,month)==('BTCUSDT','2018-10'):october.update(int(r.split(b',',1)[0])for r in lines)
    compared=sum(1 for s,ym in bounds if (s,x.DATES[x.DATES.index(ym)+1]) in bounds)
    absent=[date(x.epoch(i)) for i in range(x.OFFSET['2018-10'],x.OFFSET['2018-11'])if x.epoch(i)*1000 not in october]
    return {'available_files':len(bounds),'successive_file_pairs':compared,'overlapping_pairs':x.first_last_conflicts(bounds),
            'BTC_2018_10_absent_UTC_opens':absent}
clock=boundaries()
gates=json.loads(verified(F/'trial01/Judgment.json',trial['results']))['gate']
workers={z['arm']:z['hash'] for z in trial['workers']}
def secondary(arm):
    """Separate event ledger for 24h challengers, independent of the published selection."""
    def simulate(a,b,period,wait,label):
        lo=x.OFFSET[a];hi=x.OFFSET[b]
        bp,fixed=x.CASES[label];factor=((10000-bp)/10000)**2
        ledger=[];busy=-1;gap=None;cash=top=8000000;worst=0
        tally=Counter();coin=Counter();month=Counter()
        for i,j in selected[arm]:
            if not lo<=i<hi:continue
            tally['checks']+=1
            if j is None:continue
            tally['signals']+=1
            if i<=busy:tally['held']+=1;continue
            start=i+wait;end=start+24
            if end>=hi:tally['late']+=1;continue
            amount=min(62,(min(820000,cash//10)-2*fixed)//10000)*10000
            if amount<420000:tally['minimum']+=1;continue
            op=series.op[j];entry=op[start]
            if not entry:tally['no_entry']+=1;continue
            k=next((n for n in range(start,end)if not op[n] or D(str(series.low[j][n]))<=D(str(entry))*D('0.85')),end)
            if not op[k]:
                tally['unpriced']+=1
                gap=dict(amount=amount,symbol=x.SYMBOLS[j],entry=x.epoch(start),decision=x.epoch(i),unknown=x.epoch(k))
                break
            reason='time' if k==end else 'stop'
            ratio=op[k]/entry if k==end else min(.85,op[k]/entry)
            tally[reason]+=1;busy=k
            proceeds=int(amount*factor*ratio)
            move=proceeds-amount-2*fixed
            cash+=move;top=max(top,cash);worst=max(worst,top-cash)
            ledger.append([x.epoch(i),x.SYMBOLS[j],x.epoch(start),x.epoch(k),reason,amount,move,cash,int(amount*ratio)-amount-move])
            coin[x.SYMBOLS[j]]+=move
            month[date(x.epoch(k))[:7]]+=move
        principal=series.op[2][lo+wait];final=series.op[2][hi-1]
        endonly=int(620000*factor*(final/principal))-620000-2*fixed if principal and final else None
        strict=endonly if all(series.op[2][lo+wait:hi])else None
        pnl=cash-8000000
        without=lambda q:None if gap else pnl-max([0,*q])
        return dict(arm=arm,start=a,end=b,period=period,cost=label,delay=wait,sales=ledger,audit=dict(tally),
                    months=dict(month),assets=dict(coin),n=len(ledger),wins=sum(r[6]>0 for r in ledger),
                    closed=pnl,net=None if gap else pnl,gap=gap,fees=sum(r[8] for r in ledger),draw=worst,
                    without_sale=without(r[6]for r in ledger),without_month=without(month.values()),without_asset=without(coin.values()),
                    btc=strict,btc_endpoints=endonly)
    return {'selected':selected[arm],
            'all':[simulate('2018-02','2020-01','all',w,label)for w in [1,2]for label in x.CASES],
            'years':[simulate(a,b,'year',1,'standard')for a,b in zip(['2018-02','2019-01'],['2019-01','2020-01'])],
            'monthly':[simulate(a,b,'month',1,z)for a,b in zip(x.DATES[1:-1],x.DATES[2:])for z in ['standard','stress']]}

def gap_info(g):
    if not g:return None
    return dict(asset=g['symbol'],decision_utc=date(g['decision']),entry_utc=date(g['entry']),unknown_utc=date(g['unknown']),elapsed_h=(g['unknown']-g['entry'])//3600)
def compact(row):
    return dict(n=row['n'],closed=row['closed'],net=row['net'],gap=gap_info(row['gap']),fees=row['fees'],draw=row['draw'],
                delay=row['delay'],cost=row['cost'],btc=row['btc'],endpoints_only=row['btc_endpoints'])

def independent_gates(arm,replay,reference):
    std=replay['all'][0]
    good=lambda x:x is not None and x>0
    better=lambda a,b:a is not None and b is not None and a>b
    tests=dict(coverage=quality,closed=std['n']>=100 and not std['gap'],
               both_years=all(good(y['net'])for y in replay['years']),
               cost_and_delay=all(good(y['net'])for y in replay['all']if y['cost'] in ('standard','stress')),
               resilient=all(good(std[k])for k in ('without_asset','without_sale','without_month')),
               above_btc=all(better(y['net'],y['btc'])for y in replay['all'] if y['cost']=='standard'),
               above_reference_if_primary=arm!=13 or all(better(y['net'],ref['net'])for y,ref in zip(replay['all'],reference['all'])if y['cost']=='standard'))
    return tests

def test():
    arms={};ledger_count=0;cases=0
    decimals=Counter();deviations=[];stops=set()
    reference=series.replay(10,selected)
    for arm in [13,10,14,15]:
        result=series.replay(arm,selected) if arm in (13,10) else secondary(arm)
        baseline=json.loads(verified(F/'trial01'/('rule-%02d.json'%arm),workers[arm]))
        assert baseline['arm']==arm and baseline['selected']==result['selected']
        for group in ['all','years','monthly']:
            assert len(result[group])==len(baseline[group])
            for own,ref in zip(result[group],baseline[group]):
                assert own==ref,(arm,group,own['start'],own['delay'],own['cost'],[k for k in own if own[k]!=ref[k]])
                cases+=1;ledger_count+=own['n']
                bp,fee=x.CASES[own['cost']]
                keep=(D(1)-D(bp)/10000)**2
                for line in own['sales']:
                    decision,sym,entry,exit,reason,stake,move,settled,fees=line
                    j=x.SYMBOLS.index(sym)
                    start=hour(entry);end=hour(exit)
                    p=D(str(series.op[j][start]));q=D(str(series.op[j][end]))
                    if reason=='stop':
                        q=min(q,p*D('.85'))
                        if D(str(series.low[j][end]))==p*D('.85'):stops.add((sym,entry,exit))
                    assert decision+3600*own['delay']==entry and series.eligible(j,start,end+1)
                    exact=int(stake*keep*q/p)-stake-2*fee
                    decimals[exact-move]+=1
                    if exact!=move:deviations.append([arm,group,sym,date(entry),stake,move,exact])
        std=result['all'][0]
        monthly=result['monthly'][::2]
        gate=next(r for r in gates if r['arm']==arm)
        assert (gate['n'],gate['net'],gate['gap'],gate['btc'])==(std['n'],std['net'],std['gap'],std['btc'])
        tests=independent_gates(arm,result,reference)
        assert gate['tests']==tests and gate['research_only']==all(tests.values())
        assert gate['first_issue']==next((k for k,v in tests.items()if not v),None)
        assert gate['complete_months']==sum(q['net']is not None for q in monthly)
        arms[arm]={'source_result_sha256':workers[arm],'signals_across_full_calendar':sum(j is not None for _,j in selected[arm]),
                   'sales_in_repeated_paths':sum(r['n']for group in ['all','years','monthly']for r in result[group]),
                   'all':[compact(row)for row in result['all']],'years':[compact(row)for row in result['years']],
                   'standard_audit':std['audit'],'standard_closed_by_asset':std['assets'],'tests':tests,
                   'standard_months_resolved':sum(q['net']is not None for q in monthly),
                   'resolved_no_sales':sum(q['net']==0 and q['n']==0 for q in monthly),
                   'resolved_positive_months':sum(q['net']is not None and q['net']>0 for q in monthly),
                   'standard_months_unpriced':[q['start'] for q in monthly if q['net']is None],
                   'failed_gate':gate['first_issue']}
    return dict(arms=arms,matching_scenarios=cases,matching_sales_with_repetitions=ledger_count,
                decimal_minus_binary_microdollars=dict(decimals),decimal_exceptions=deviations,
                exact_threshold_stop_events=len(stops))
def main():
    report=test()
    report.update(protocol_chain=PINS,source_hashes_compared=len(protocol['design']['files']),
                  evidence='Rebuilt from the sealed processed tape. Archive checks restricted to first and last timestamps and the October BTC clock.',
                  preregistered_replay_sha256=preseal,program_sha256=sha(Path(__file__).read_bytes()),
                  processed_tape_sha256=prepared['binary'],clock=clock,matching_decisions=len(x.SLOTS)*4,
                  decisions_with_4_histories=eligible,total_decisions=len(x.SLOTS),months_qualifying=ngood,
                  counts_by_month=cov,asset_eligible_decisions=counts,full_histories_by_count=dict(widths),
                  verified_feature_blocks=checked,rule15_exact_cap=exact_cap,
                  btc_missing_after_standard_entry=len(first_btc_missing),btc_first_missing_utc=date(x.epoch(first_btc_missing[0])))
    for k,v in report['arms'].items():print(k,v['signals_across_full_calendar'],v['all'][0],v['standard_audit'],v['standard_months_resolved'])
    print({k:v for k,v in report.items()if k not in ('arms','counts_by_month','protocol_chain','decimal_exceptions')})
    out=(json.dumps(report,indent=2)+'\n').encode()
    dest=HERE/'receipt.json'
    if dest.exists():assert dest.read_bytes()==out
    else:
        with dest.open('xb') as f:f.write(out)
    print('receipt',sha(out))
if __name__=='__main__':main()
