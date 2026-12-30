"""PIP-183 first panel only. Rebuild arithmetic from the public per-lot aggregate and hourly cost evidence."""
from collections import Counter
from datetime import datetime,UTC
from decimal import Decimal as D,ROUND_HALF_UP
from pathlib import Path
import sys,json,io,csv,zipfile,hashlib,gzip,re

assert __debug__ and sys.version_info[:2]==(3,12)
here=Path(__file__).resolve().parent
teams=here.parents[1]
repo=teams.parents[2]
ident=sys.argv[1] if len(sys.argv)>1 else '893d5b5a5415'
assert re.fullmatch('[0-9a-f]{12}',ident)
hashes={}
def data(p):
    b=p.read_bytes()
    hashes[p.relative_to(repo).as_posix()]=hashlib.sha256(b).hexdigest()
    return b
def team(rel):
    return json.loads(data(teams/rel))

assert hashlib.sha256(data(teams.parent/'decision_lab'/f'Lab-{ident}.html')).hexdigest().startswith(ident)
cap=json.loads(data(here/f'Pools-{ident}.json'))
assert cap['errors']==[] and cap['boot']==['00:10','reuse','75','separate']
archive=data(repo/'tmp/pip63-sample/SOLUSDC-1m-2026-10-15.zip')
assert hashlib.sha256(archive).hexdigest()==team('creative_pools/Seal.json')['manifest']['conversion']
with zipfile.ZipFile(io.BytesIO(archive)) as f:
    table=list(csv.reader(io.StringIO(f.read('SOLUSDC-1m-2026-10-15.csv').decode())))
assert len(table)==1440
epoch=int(datetime(2026,10,15,tzinfo=UTC).timestamp())*1_000_000
assert all(int(r[0])==epoch+i*60_000_000 for i,r in enumerate(table))
prices=[int(D(r[4])*1_000_000) for r in table]
def charge(mark,lamports=50_000):
    return (mark*lamports+999_999_999)//1_000_000_000
def usd(n,digits=4):
    if n is None:return 'Unknown'
    v=(D(abs(n))/1_000_000).quantize(D(1).scaleb(-digits),rounding=ROUND_HALF_UP)
    return ('−' if n<0 else '')+f'${v:.{digits}f}'
def cents(n,signed=False):
    if n is None:return 'Unknown'
    prefix='−' if n<0 else '+' if signed and n>0 else ''
    return prefix+f'{D(abs(n))/10000:.4f}¢'
def label(n,unit):
    return str(n)+' '+unit+('' if n==1 else 's')

checked=Counter()
bad=[]
notes=[]
def eq(k,x,y):
    checked[k]+=1
    if x!=y:bad.append([key,k,x,y])
def has(k,x,y):
    checked[k]+=1
    if y not in x:bad.append([key,k,x,y])
def fields(k,x,y):
    eq(k,{a:x[a] for a in y},y)
def one(items,**kw):
    x,=[r for r in items if all(r[k]==v for k,v in kw.items())]
    return x

clocks={'00:10':('creative_pools','opening'),'00:33':('pools_later','opening'),
        '23:20':('creative_pools','late'),'23:43':('pools_later','late')}
face=620_000
floor=face*95//100
cash=8_000_000
admission={}
ledgers={}
original_net={}
for clock,(project,part) in clocks.items():
    key=clock
    main=team(f'{project}/{part}.json')
    proof=team(f'{project}/verify/{part}.json')['data']
    extra=team(f'{project}/Supplement.json')['results'][part]
    hour,minute=map(int,clock.split(':'))
    start=60*hour+minute
    # Window j takes the public SOL minute immediately preceding its opening minute.
    marks=prices[start-1:start+15]
    entry=marks[0]
    network=charge(entry)
    provisional=charge(entry,5_050_000)
    exact=face+charge(entry,5080*298)+charge(entry,5080*293)+2*network
    minimum=400000+provisional
    required=floor+2*network
    rounded=floor+2*((network+99)//100)*100
    assert minimum>cash//10 and exact>cash//10
    fields('entry limits',main['admission'],dict(minimum_required=minimum,ticket_required=face+provisional,
           allowance=cash//10,minimum_immediate_receipt=required,minimum_fits=False,ticket_fits=False))
    fields('after refusal',main,dict(admitted=0,unchanged_cash=cash,qualified=False))
    for attempt in extra['dated'][0]['attempts']:
        fields('October refusal',attempt,dict(reserve=exact,estimate_fits=False))
        if 'bought' in attempt: eq('no purchase',attempt['bought'],False)
    earlier=project=='creative_pools'
    entry_summary=admission[clock]=dict(price=entry,minimum_required=minimum,october=exact,network_per_leg=network,
        exact_before_network=required,rounded_before_network=rounded,immediate_after_fees={})
    for cut in [75,150]:
        estimates=[]
        for rank in range(1,4):
            a=one(extra['immediate'],haircut_bps=cut,rank=rank)
            assert a['minimum']==required and a['rounded_screen']==rounded
            for treatment in ('post_buy','unchanged'):
                after=a[treatment]['receipt']-2*network
                assert after<floor
                eq('instant net',a[treatment]['reuse_change'],after-face)
                if earlier:original_net[clock,rank,treatment,cut]=after
                if treatment=='post_buy':estimates.append(after)
        entry_summary['immediate_after_fees'][cut]=estimates
        for setup in ['reuse','new']:
            scenario=one(main['conditional'],haircut_bps=cut,setup=setup)
            strict=one(scenario['cases'],cover='strict')
            for policy in ['separate','clock']:
                key='/'.join([clock,setup,str(cut),policy])
                ref=one(proof['portfolios'],cut=cut,setup=setup,coverage='strict',policy=policy)
                trades=[]
                paid=locked=recovered=closed=wins=0
                for rank in [1,2,3]:
                    slot=one(ref['slots'],rank=rank)
                    r=one(strict[policy]['rows'],rank=rank)
                    # Only one shared bridge, allocated to the first event, not necessarily rank 1.
                    bridge=setup=='new' and rank==(2 if clock=='23:43' else 1)
                    target=charge(entry,298*2575) if setup=='new' else 0
                    deposit=target+(charge(entry,293*2575) if bridge else 0)
                    debit=face+network+deposit
                    paid+=debit
                    locked+=deposit
                    fields('entry reserve',r,dict(paid=debit,target=target,bridge=deposit-target,
                           buy_fee=network,reserved=debit+network))
                    fields('independent entry',slot,dict(basis=debit,locked=deposit))
                    signal=slot['request']
                    reason={'stop':'stop','gain':'profit','calendar':'deadline',None:'absent'}[slot['trigger']]
                    due=signal+2 if signal is not None else 15 if reason=='deadline' else None
                    assert signal is None or 1<=signal<=13
                    assert policy=='separate' or reason!='profit'
                    if reason=='profit':assert r['signal_change']>0
                    fields('signal and deadline',r,dict(signal=signal,due=due,reason=reason))
                    assert due==slot['deadline']
                    if slot['outcome']=='sold':
                        fee=charge(marks[due])
                        receipt=slot['gross_usd']-fee
                        change=receipt-debit
                        fields('net receipt',r,dict(status='sold',recovered=receipt,sale_fee=fee,change=change))
                        recovered+=receipt
                        closed+=1
                        wins+=int(change>0)
                        end=due
                    else:
                        change=None
                        assert r['change'] is None and r['recovered'] is None
                        end=r['missing_at']
                        if due is not None:assert due==end
                        elif earlier: assert end==9
                        else: assert end==3
                    trades.append(dict(rank=rank,reason=reason,signal=signal,end=end,net=change))
                available=cash-paid+recovered
                terminal=available if closed==3 else None
                summary=dict(locked=locked,paid=paid,recovered=recovered,cash=available,terminal=terminal,
                   unresolved=3-closed,closed=closed,wins=wins,change=terminal-cash if terminal is not None else None)
                fields('published cash ledger',strict[policy]['ledger'],summary)
                fields('second cash ledger',ref,dict(locked=locked,paid=paid,received=recovered,cash=available,
                       terminal=terminal,open=3-closed,sold=closed))
                ledgers[key]=dict(**summary,trades=trades)

assert len(ledgers)==len(cap['views'])==32
seen=set()
for v in cap['views']:
    clock,setup,cut,policy=v['state']
    key='/'.join(v['state'])
    assert key not in seen
    seen.add(key)
    a=admission[clock]
    x=ledgers[key]
    alt=ledgers[key.rsplit('/',1)[0]+('/clock' if policy=='separate' else '/separate')]
    gates=v['cards']
    eq('blocked cash',gates[0][1],'$8.00')
    has('admitted orders',gates[0][2],'0 of 3')
    has('provisional reserve',gates[0][2],cents(a['minimum_required']))
    eq('dated gate',gates[1][1],cents(a['october']))
    eq('best immediate',gates[2][1],cents(max(a['immediate_after_fees'][int(cut)])))
    has('resale requirement',gates[2][2],'58.90¢')
    for t,l in zip(x['trades'],v['lanes'],strict=True):
        reason={'stop':'Stop signal','profit':'Profit signal','deadline':'Timer','absent':'No reading'}[t['reason']]
        if t['signal'] is not None:reason+=' '+str(t['signal'])
        eq('signal text',l['left'],['Pick '+str(t['rank']),reason])
        eq('timed result',l['right'],[cents(t['net'],True),('Gap ' if t['net'] is None else 'Sale ')+str(t['end'])])
        markers=[j for j in (t['signal'],t['end']) if j is not None]
        eq('marker count',len(l['markers']),len(markers))
        for j,m in zip(markers,l['markers'],strict=True):
            eq('marker position',round(float(m[:-1])*15/100,4),float(j))
    slip=v['slip']
    eq('ending cash',slip[1],usd(x['terminal']))
    count=label(x['wins'],'win')+' in '+label(x['closed'],'sale')
    if '1 wins' in slip[2]:
        notes.append([key,'singular win'])
    compare=slip[2].replace('1 wins','1 win')
    eq('sale count and net',compare,('' if x['change'] is None else cents(x['change'],True)+' versus cash · ')+count)
    eq('cash breakdown',[b[1] for b in slip[3]],[usd(v) for v in (x['paid'],x['locked'],x['recovered'],alt['terminal'])])
    if x['unresolved']:
        has('unresolved count',slip[4],label(x['unresolved'],'position'))
        has('cash excluding unresolved holdings',slip[4],usd(x['cash']))
    if 'two minutes later' in v['timing']:notes.append([key,'delay is two minute windows, 61 to 179 seconds'])

grid={}
for clock,part in [('00:10','opening'),('23:20','late')]:
    rows=csv.DictReader(io.StringIO(gzip.decompress(data(teams/'reverse_costs'/f'Grid-{part}.csv.gz')).decode()))
    for r in rows:
        bps=int(r['cut_bps'])
        if bps>150:continue
        assert r['state']=='priced'
        section=r['reserves']
        rank=int(r['rank'])
        gross=int(r['before_network_micro'])
        net=gross-2*admission[clock]['network_per_leg']
        assert net==int(r['after_network_micro'])
        if bps in (75,150):assert net==original_net[clock,rank,section,bps]
        grid[clock,rank,section,bps]=(net,gross)
assert len(grid)==1812
limits={}
assert len(cap['rates'])==152 and cap['range']==['0','75','1']
seen=set()
for r in cap['rates']:
    method,bps=r['method'],r['i']
    key=f'{method}/{bps}'
    assert key not in seen
    seen.add(key)
    pct=f'{bps/100:.2f}%'
    eq('slider value',r['label'],pct)
    eq('spoken slider',r['spoken'],pct+' per conversion')
    count=0
    for i,cell in enumerate(r['cells']):
        clock='00:10' if i<3 else '23:20'
        rank=i%3+1
        net,gross=grid[clock,rank,method,bps]
        yes=net>=floor
        count+=int(yes)
        eq('conversion cell',cell,[clock+' · '+str(rank),cents(net),'Meets' if yes else 'Below',yes])
    assert len(r['cells'])==6
    has('passing count',r['summary'],str(count)+' of 6')
for treatment in ('post_buy','unchanged'):
    exact,rounded=[],[]
    for bps in range(151):
        all_six=[grid[clock,rank,treatment,bps] for clock in ('00:10','23:20') for rank in [1,2,3]]
        if min(n for n,g in all_six)>=floor:exact.append(bps)
        if min(g for n,g in all_six)>=599600:rounded.append(bps)
    assert exact==list(range(49)) and rounded==list(range(48 if treatment=='post_buy' else 47))
    limits[treatment]=dict(exact=max(exact),rounded=max(rounded),
        limiting_opening_rank_3={k:grid['00:10',3,treatment,k] for k in (46,47,48,49)})
for text in ['0.48%','0.46%','59.96¢']:has('threshold disclosure',cap['threshold'],text)
result=dict(panel=ident,units='integer micro-USDC, whole basis points, UTC windows',checks=checked,
            discrepancies=bad,captions=notes,limits=limits,admission=admission,ledgers=ledgers,hashes=hashes)
target=here/f'Controls-{ident}.json'
blob=(json.dumps(result,indent=2,ensure_ascii=False)+'\n').encode()
if not target.exists():
    with target.open('xb')as f:f.write(blob)
assert target.read_bytes()==blob
print(sum(checked.values()),'checks',len(bad),'numerical discrepancies',len(notes),'caption occurrences')
print(ascii(bad[:3]))
print(limits)
assert not bad
