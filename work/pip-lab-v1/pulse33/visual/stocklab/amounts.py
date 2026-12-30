"""Independent stock study evidence and exact checks for one UI state."""
from pathlib import Path
from decimal import Decimal as D,ROUND_HALF_UP
from hashlib import sha256
import json,re,csv

HERE=Path(__file__).resolve().parent
PULSE=HERE.parents[1]
OP=PULSE/'operator/later'
PIN={
 'costs/later/Independent.json':'f1517c6ffb00e52b299fa4da1dd5556305c5fa56f8069d20068d853d5cd7c86f',
 'routing/later/Observed.json':'6f4a1b76dc538e96580e62819fcd5fe6d9f26a839cd52b7cd150899592020f05',
 'dataset/later/Targets.json':'86664005649522545ee4098d91a97812f4ac57758cf26ee3a1433cb5e3e93289',
 'operator/later/SkillOutput.txt':'72ef16ae48b98bcc8b1a9d37d30dbefaa363b784caf2f1a7ff5dd37b2dbac2d0',
 'operator/later/spy.csv':'cac369d05fe8ce7ddb8a06e15882ccb84167731a39c53767da22378788dad381'}
NAMES={'defensive':'Four defensive sectors','sectors_us':'Sector leaders','equal':'Nine sectors','cash':'Cash',
       'spy':'Hold SPY','index_trend':'SPY trend','ai_growth':'Selective NVDA & GOOGL','fixed_ai':'Fixed NVDA & GOOGL'}
MONTHS=('Aug','Sep','Oct','Nov')
def digest(raw):return sha256(raw).hexdigest()
def read(key):
    raw=(PULSE/key).read_bytes()
    assert digest(raw)==PIN[key],key
    return json.loads(raw,parse_float=D)if key.endswith('.json')else raw.decode('utf8')

def money(x,signed=False):
    n=D(x).quantize(D('.01'),rounding=ROUND_HALF_UP)
    return ('−'if n<0 else'+'if n>0 and signed else'')+'$'+f'{abs(n):,.2f}'
def net(x):return money(x,True)
def values(r):
    gains=[D(m['gain'])for m in r['months']]
    final=D(r['final'])
    assert abs(sum(gains)-final+40000)<D('1e-8')
    assert abs(final-D(r['gain'])-40000)<D('1e-8')
    assert abs(sum(gains)/4-D(r['average']))<D('1e-8')
    assert abs(sum(gains)-max(gains)-D(r['gain_without_strongest']))<D('1e-8')
    return [money(final),net(sum(gains)/4),f"{D(r['drawdown_percent']):.2f}%",net(sum(gains)-max(gains))]

def weights(actual,t):
    if not t:assert actual=='100% cash'
    elif len(t)==9:
        assert actual=='Nine equal weights' and len(set(t.values()))==1
    elif len(t)==4:
        assert set(t.values())=={D('.25')}
        assert actual.endswith(' at 25% each') and set(actual.split(' at')[0].split(' · '))==set(t)
    else:
        v={symbol:D(n)/100 for symbol,n in re.findall(r'([A-Z]+) (\d+(?:\.\d+)?)%',actual)}
        assert v==t,(v,t)

def state(x,accounts,targets):
    key,fee=x['id'],x['cost']
    r,b=accounts[key][fee],accounts['spy'][fee]
    assert x['name']==NAMES[key] and x['title']==NAMES[key]+' · monthly changes'
    assert x['cost_text']==f'$1 + {D(fee)/100:.2f}% per side'
    end,avg,decline,removed=values(r)
    assert [x['end'],x['net']]==[end,net(r['gain'])],(key,x['end'],end)
    assert x['tone']=='net '+('plus'if D(r['gain'])>0 else'minus'if D(r['gain'])<0 else'even')
    expected=[['Average per month',avg],['Compared with SPY',net(D(r['final'])-D(b['final']))],
              ['Total modeled fees',money(r['fees'])],['Peak decline',decline],
              ['Without best month',removed],['$4,000 months',f"{r['months_above_or_equal_4000']} / 4"]]
    assert x['facts']==expected,(key,fee,x['facts'],expected)
    assert money(56000-D(r['final'])) in x['goal'] and '$56,000' in x['goal']
    assert len(x['rows'])==8 and [v[0]for v in x['rows']]==list(NAMES)
    for k,title,pressed,active,*nums in x['rows']:
        assert title==NAMES[k]and pressed==str(key==k).lower()and active==(key==k)
        assert nums==values(accounts[k][fee]),(k,fee,nums)
    names=[]
    for i,(m,z,month)in enumerate(zip(r['months'],x['months'],MONTHS,strict=True)):
        assert m['month']==f'2026-{i+8:02d}'and z['month']==month
        assert z['change']==net(m['gain']) and z['notes'][:2]==['End '+money(m['closing']),'Fees '+money(m['fees'])],(key,fee,z)
        weights(z['notes'][2],targets[key][m['month']])
        bar=z['track']*float(m['gain'])/8000
        assert abs(z['bar']-abs(bar))<.05 and abs(z['offset']-z['track']/2-min(bar,0))<.05,z
        names.append(month+' '+money(m['closing'])+', SPY '+money(b['months'][i]['closing']))
    best=MONTHS[int(r['strongest_month'][-2:])-8]
    if key!='cash':
        assert 'Without '+best in x['summary'] and removed in x['summary']
        assert str(r['losing_months'])+' of four months lost money' in x['explain']
        if D(r['gain'])>0:
            assert D(r['gain_without_strongest'])<0 and 'Removing '+best in x['explain']
    else:assert 'original cash' in x['summary'] and D(r['fees'])==0
    assert x['graph']=='Start $40,000. '+'. '.join(names),(x['graph'],names)
    y0=[D(40000)]+[D(m['closing'])for m in b['months']]
    y1=[D(40000)]+[D(m['closing'])for m in r['months']]
    low,high=min(y0+y1),max(y0+y1)
    assert x['titles']==list(map(money,y1)) and money(low)+' to '+money(high)in x['range']
    assert ('Both lines coincide' in x['range'])==(y0==y1)
    def height(val):return 157-144*float((val-low)/(high-low))
    assert abs(x['cash']-height(D(40000)))<.0001
    for got,truth in zip(x['lines'],[y0,y1],strict=True):
        for j,((px,py),v)in enumerate(zip(got,truth,strict=True)):
            assert px==125*j and abs(py-height(v))<.0001,(key,fee,j,px,py,v)

def intraday(x,obs,skill):
    hist=obs['history']['skill']
    stats=obs['simulated_10000']
    sel=obs['selection']
    text=' '.join(x['text'].split())
    assert '10,000 paths · Seed 19' in text and 'seed 19' in skill
    assert 'December 23 at 12:45 p.m.'in text and sel['close_et']=='12:45'
    amounts=[D(t)for t in re.findall(r'\$(\d+\.\d+)',text)]
    assert amounts==[sel['entry'],sel['stop'],sel['target'],stats['median_close'],stats['p5_close'],
                     stats['p95_close'],sel['entry']-sel['stop']],amounts
    assert sel['target']-sel['entry']==sel['entry']-sel['stop']
    bars=[stats[k]for k in ('target','stop','close')]
    assert sum(bars)==10000
    labels=['Target first','Stop first','Neither','Positive outcome']
    assert x['odds']==[[name,f'{count/100:.1f}%']for name,count in zip(labels,bars+[stats['green']],strict=True)]
    for (label,width),count in zip(x['segments'],bars,strict=True):
        assert label==f'{count/100:.2f}%' and abs(width-x['full']*count/10000)<.05
    assert x['signal'] in skill
    assert f"{stats['avg_R']:.3f}".replace('-','−')+' units of risk'in text
    assert f"{hist['triggered']} times in {sel['prior_full']} full sessions" in text
    assert f"target came first {hist['target']} times and the stop came first {hist['stop']} times." in text
    assert hist['close']==1 and 'One reached neither.'in text and f"{hist['avg_R']:+.3f} units"in text
    later=obs['later']
    assert later['outcome']=='target' and later['first_bar_start_et']=='15:50' and later['first_bar_close_et']=='15:55'
    assert 'the target between 3:50 and 3:55 p.m.' in text
    assert 'omit fees and spreads' in text
    records=list(csv.DictReader(read('operator/later/spy.csv').splitlines()))
    interval=[r for r in records if '2026-12-23T17:45'<=r['Timestamp']<'2026-12-23T20:55']
    assert len(interval)==38
    assert all(D(r['High'])<sel['target'] and D(r['Low'])>sel['stop'] for r in interval[:-1])
    assert D(interval[-1]['High'])>=sel['target'] and D(interval[-1]['Low'])>sel['stop']
