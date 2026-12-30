"""Compare visible results and all daily selector readings with the independently rebuilt paths."""
from collections import Counter,defaultdict
from datetime import date
from decimal import Decimal as D,ROUND_HALF_UP
import csv,json,hashlib,sys,re
from pathlib import Path

assert __debug__
here=Path(__file__).resolve().parent
lab=here.parents[2]
uid=sys.argv[1] if len(sys.argv)>1 else '4a31bdb7de28'
assert re.fullmatch('[0-9a-f]{12}',uid)
input_digests={}
def raw(p):
    data=p.read_bytes()
    input_digests[p.relative_to(lab).as_posix()]=hashlib.sha256(data).hexdigest()
    return data
def team(name):
    return list(csv.DictReader(raw(lab/'teams'/name).decode('utf-8-sig').splitlines()))
def attrs(x,**kw):
    return [r for r in x if all(r[k]==v for k,v in kw.items())]
def precise(v,n=4):
    return f"{D(v).quantize(D(1).scaleb(-n),rounding=ROUND_HALF_UP):.{n}f}"
def amount(x,n=4,signed=False):
    return ('−' if x<0 else '+' if x>0 and signed else '')+'$'+precise(D(abs(x))/1_000_000,n)
def day(d):
    t=date.fromisoformat(d)
    m='Jan Feb Mar Apr May Jun Jul Aug Sept Oct Nov Dec'.split()[t.month-1]
    return f'{t.day} {m} {t.year}'

raw(lab/'creative_view'/f'Panel-{uid}.html')
ref=json.loads(raw(here/'Reference.json'))
cap=json.loads(raw(here/f'Capture-{uid}.json'))
assert cap['errors']==[] and cap['id']==uid
info=cap['staticInfo']
assert info['initial']==['later','standard','Keep']
curves=defaultdict(list)
for r in csv.DictReader(raw(here/'Points.csv').decode().splitlines()):
    curves[r['window'],r['cost'],r['mode']].append(r)
sizes=attrs(team('creative_resize/Accounts.csv'),excluded='',haircut='0')
lots=attrs(team('creative_resize/Sales.csv'),excluded='',haircut='0')
titles={'Keep':'Keep','Replace':'Replace','Reset':'Reset','Hold':'Hold three','BTC':'Hold BTC'}
checks=Counter()
errors=[]
wording=[]
records=[]
def check(label,seen,want):
    checks[label]+=1
    if seen!=want:
        errors.append(dict(state=current,label=label,observed=seen,expected=want))
def has(label,text,fragment):
    checks[label]+=1
    if fragment not in text:errors.append(dict(state=current,label=label,observed=text,expected=fragment))
all_keys={(w,c,k) for w in ('early','later') for c in ('standard','stress') for k in titles}
for v in cap['views']:
    w,f,k=v['selected']
    current='/'.join(v['selected'])
    all_keys.remove((w,f,k))
    views=ref['periods'][w][f]['views']
    x=views[k]
    alt=ref['periods'][w]['standard' if f=='stress' else 'stress']['views'][k]
    opp='Keep' if k in ('Hold','BTC') else 'Hold'
    other=views[opp]
    for code,title in [('mainKey',titles[k]),('otherKey',titles[opp]),('balance',amount(x['final'])),
                       ('sales',str(x['sales'])),('win',f"{x['wins']} of {x['sales']}"),
                       ('gain',amount(x['gross'],6,True)),('costs',amount(-x['fees'],6,True)),
                       ('net',amount(x['net'],6,True)),('without',amount(x['without_best'],6,True)),
                       ('drawdown','−'+precise(str(x['drawdown_pct']),2)+'%'),
                       ('declines',f"{x['rejected']} on {x['distinct_declined_dates']} dates" if x['rejected'] else '0')]:
        check(code,v[code],title)
    change=amount(x['net'],4,True)+' ('+('+' if x['net']>0 else '−')+precise(D(abs(x['net']))/80_000,2)+'%)'
    check('change',v['change'],change)
    has('announced ending value',v['vote'],amount(x['final'],6))
    has('cost each side',v['priceHint'],'0.20% + $0.0031' if f=='standard' else '0.50% + $0.0062')
    has('control lead',v['reason'],amount(abs(x['final']-other['final'])))
    has('control winner',v['reason'],titles[k if x['final']>other['final'] else opp]+' finished')
    if x['first_declined']:
        has('first declined',v['reason'],day(x['first_declined']))
    else:
        has('largest gain',v['reason'],amount(x['best']['net'],4,True))
        has('best name',v['reason'],x['best']['ticker'])
    has('entry dates',v['evidence'],str(x['entry_dates'])+' entry date')
    has('other fee case',v['evidence'],amount(alt['final'])+' after '+str(alt['sales'])+' sale')
    if x['sales']==1 and any(re.search(r'\b1 sales\b',v[p]) for p in ('evidence','vote')):
        wording.append(current+' singular sale')
    if k=='BTC':
        has('singular entry',v['evidence'],'1 sale from 1 entry date.')
        has('singular comparison',v['evidence'],'after 1 sale.')
        has('singular announcement',v['vote'],'. 1 sale.')
        has('BTC comparison size',v['method'],'$1.86')
        has('BTC exemption',v['method'],'exceeds')
    elif k=='Hold':
        has('passive lot size',v['method'],'62¢ each')
    else:
        for text in ('62¢','six rising','15%','10%'): has('active guardrails',v['method'],text)
    check('button order',[b[0] for b in v['balances']],list(titles))
    for name,text,aria in v['balances']:
        b=views[name]
        check('button money',text,amount(b['final'],4 if abs(b['net'])<10_000 else 2))
        has('button exact money',aria,amount(b['final'],6))
    pricing=[('Fixed62','Fixed 62¢'),('Fixed42','Fixed 42¢'),('Flexible','Flexible 42–62¢')]
    check('size variants',len(v['sizes']),3)
    for (variant,title),visible in zip(pricing,v['sizes'],strict=True):
        z,=attrs(sizes,window=w,cost=f,mode=variant)
        ledger=attrs(lots,window=w,cost=f,mode=variant)
        value=8_000_000+sum(int(q['net']) for q in ledger)
        assert value==int(z['final']) and int(z['sales'])==len(ledger)
        assert sum(int(q['stake'])<620000 for q in ledger)==int(z['below62'])
        if variant=='Fixed62':
            assert value==views['Keep']['final']
        if variant=='Flexible':
            assert int(z['below62'])==(6 if (w,f)==('later','stress') else 0)
        check('size labels',visible,[title,f"{len(ledger)} sales · {precise(z['drawdown_pct'],2)}% drawdown",amount(value)])
    if w=='later':
        standard=ref['periods'][w]['standard']['views']['Keep']
        for num in [amount(standard['net'],6),amount(abs(standard['without_best']),6),
                    str(standard['sales']),str(ref['periods'][w]['stress']['views']['Keep']['sales'])]:
            has('later Keep context',v['stressReason'],num)
    curve=curves[w,f,k]
    comparator=curves[w,f,opp]
    check('daily length',len(v['dates']),len(curve))
    for observed,y,z in zip(v['dates'],curve,comparator,strict=True):
        assert y['date_utc']==z['date_utc']
        expected=day(y['date_utc'])+' UTC. '+titles[k]+' '+amount(int(y['equity']),6)+'. '+titles[opp]+' '+amount(int(z['equity']),6)
        check('daily UTC primary and comparator',observed,expected)
    records.append(dict(state=current,final=v['balance'],net=v['net'],days=len(curve),first=v['dates'][0],last=v['dates'][-1]))
assert not all_keys

current='cross-study text'
assert ref['venue_reference_usdt']['DOGE']=='1' and list(ref['venue_reference_usdt'].values()).count('5')==11
has('minimums',info['proof'],'On 28 Dec 2026 the reference minimum was $1 for DOGE and $5 for each other coin.')
has('minimum size range',info['proof'],'Every 42–62¢ buy fell short.')
has('timing',info['sources'][1],'28-day ranking uses Saturday’s close for Monday’s open')
for sym in ref['venue_reference_usdt']:has('ticker',info['sources'][1],sym)
ideas=info['ideas']
assert len(ideas)==6
results={}
protect=attrs(team('creative_protect/Trades.csv'),case='standard',delay='1')
for method in ('sma','three_quarters','half'):
    x=attrs(protect,rule=method)
    n=sum(int(a['net']) for a in x)
    count=sum(int(a['net'])>0 for a in x)
    assert len(x)==12 and count==(4 if method=='sma' else 7)
    if method=='sma':
        assert int(max(x,key=lambda a:int(a['exposed_days']))['net'])>n/2
    results['protect_'+method]=[len(x),count,8_000_000+n]
    has('BTC exits',ideas[0],amount(8_000_000+n,2))
has('BTC wins',ideas[0],'4 to 7 of 12')
sw=attrs(team('creative_switch/Decisions.csv'),phase='later',cost='standard',policy='cautious')
for group in ('majors','solana'):
    z=attrs(sw,group=group)
    active=attrs(z,reason='closed')
    assert len({a['week'] for a in active})==1
    value=8_000_000+sum(int(x['net']) for x in active)
    assert value==int(z[-1]['settled'])
    results['switch_'+group]=[len(active),value]
    has('weekly choice',ideas[1],amount(value))
friction=attrs(team('creative_friction/Sales.csv'),case='standard')
for rule in ('original','both'):
    trades=attrs(friction,rule=rule,window='full')
    balance=8_000_000+sum(int(x['net_pnl']) for x in trades)
    costs=sum(int(x['gross_pnl'])-int(x['net_pnl']) for x in trades)
    results['friction_'+rule]=[len(trades),balance,costs]
    has('lower turnover',ideas[2],amount(balance,2))
    has('sale count',ideas[2],str(len(trades)))
assert results['friction_original'][-1]>results['friction_both'][-1]
assert sum(int(x['gross_pnl']) for x in attrs(friction,rule='both',window='later'))<0
effects=[int(x['delta']) for x in team('creative_shelter/Effects.csv') if x['arm'] in ('early','delayed','early_brake')]
assert len(effects)==24 and effects.count(0)==23 and min(effects)==-2652
results['shelter']=[len(effects),effects.count(0),min(effects)]
changed,=[r for r in team('creative_shelter/Effects.csv') if r['arm'] in ('early','delayed','early_brake') and int(r['delta'])]
assert int(changed['changed'])==6 and int(changed['less_spent'])==60000
assert 'hypothetical internal labels with no custody protection' in raw(lab/'teams/creative_shelter/Plan.md').decode()
has('reserve totals',ideas[3],'24 reserve comparisons, 23 totals stayed the same')
has('reserve change',ideas[3],'Six smaller purchases lowered the other total by '+amount(-int(changed['delta']),6))
has('custody',ideas[3],'without separate custody')
orders=attrs(team('creative_opportunity/Orders.csv'),arm='laggard',window='full')
for group,fee in [('majors','standard'),('majors','stress'),('solana','standard')]:
    totals=Counter()
    for x in attrs(orders,group=group,cost=fee):
        totals[x['symbol']]+=int(x['net'])
    if group=='majors' and fee=='standard':
        assert [s for s,v in totals.items() if v>0]==['ZECUSDT']
    value=8_000_000+sum(totals.values())
    results['laggard_'+group+'_'+fee]=value
    has('laggard balance',ideas[4],amount(value,2))
bees=team('beebots/beebots-30-days-hourly.csv')
separate=0
for sym in ('breezy','bizzy','boozy'):
    numbers=[int(D(x[sym+'_usd'])*100) for x in bees]
    trigger=next(i for i,n in enumerate(numbers) if n*100>=33300*101)
    assert trigger<100
    separate+=numbers[trigger+1]
assert separate==102741
results['bee_cents']=[separate,separate-4235]
for n in results['bee_cents']:has('bee exits',ideas[5],f'${D(n)/100:,.2f}')

receipt=dict(panel=uid,source_sha256=input_digests,validated=checks,mismatches=errors,wording=wording,states=records,
             secondary_ledger_results=results)
dest=here/f'Final-{uid}.json'
blob=(json.dumps(receipt,indent=2,ensure_ascii=False)+'\n').encode()
if not dest.exists():
    with dest.open('xb')as f:f.write(blob)
assert dest.read_bytes()==blob
print('States',len(records),'checks',sum(checks.values()),'discrepancies',len(errors),'wording',len(wording))
print(ascii(errors[:4]))
assert not errors and not wording
