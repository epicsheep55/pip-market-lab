"""Offline display audit. No renderer, price feeds, publisher or simulation imports."""
import calendar
import csv
import hashlib
import itertools
import json
import re
import statistics
import subprocess
import sys
from decimal import Decimal as D, ROUND_HALF_UP
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / 'operator/cohort'
DEST = HERE.parents[4] / 'outputs/Pip-Pulse/Starts.html'
FIRST = '0b40bfe2ce0807833c391cf6ebd3f2e005794d9794d29d1d1fca6b72afdf95c4'
SECOND = 'a799f9404851e19c69d4886aae9c5bd6ea910a402e1329df3f101d3b6b236312'
CSV = '613a4bea226b0bdc4c933c584be9531dc79d37661a772a494c2418418f022828'

class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.inputs, self.labels, self.links = [], {}, {}, []
        self.label = None
    def handle_starttag(self,t,a):
        q = dict(a)
        if 'id' in q:
            assert q['id'] not in self.ids
            self.ids.append(q['id'])
        if t == 'input':
            assert q['type']=='radio'
            self.inputs[q['id']]=(q['name'],q['value'],'checked' in q)
        if t == 'label':
            self.label=q['for']
        if t == 'a':
            self.links.append(q['href'])
    def handle_data(self,t):
        if self.label:
            self.labels[self.label]=t
    def handle_endtag(self,t):
        if t=='label':
            self.label=None

def cash(x,d=2):
    return '$'+format(D(x).quantize(D(1).scaleb(-d),rounding=ROUND_HALF_UP), f',.{d}f')

def delta(x):
    return ('−' if x<0 else '+' if x>0 else '')+cash(abs(x))

def ym(i):
    return f'{2020+i//12:04d}-{i%12+1:02d}'

def label(i,full=False):
    names=calendar.month_name if full else calendar.month_abbr
    return f'{names[1+i%12]} {2020+i//12}'

def audit(edition,digest):
    assert re.fullmatch('[a-z0-9]{3,18}',edition)
    data = (BASE/edition/'Starts.html').read_bytes()
    assert hashlib.sha256(data).hexdigest()==digest
    assert hashlib.sha256((BASE/'Starts.csv').read_bytes()).hexdigest()==CSV
    html=data.decode('utf8')
    parser=Controls()
    parser.feed(html)
    picks={(k,v):parser.labels[id_] for id_,(k,v,_) in parser.inputs.items()}
    assert picks=={('strategy','Hold'):'Buy once',('strategy','Fixed'):'Reset monthly',
                   ('months','12'):'12 months',('months','16'):'16 months',
                   ('rate','Base'):'0.20%',('rate','Stress'):'0.50%'}
    defaults={k:v for k,v,ch in parser.inputs.values() if ch}
    assert defaults==dict(strategy='Hold',months='12',rate='Base')
    assert len(parser.links)==8
    for href in parser.links:
        u=urlsplit(href)
        assert not any((u.scheme,u.netloc,u.query))
        if u.path:
            path=(DEST.parent/unquote(u.path)).resolve()
            assert path.is_relative_to(HERE.parents[4]) and path.is_file(),href
        else:
            assert u.fragment in parser.ids
    js,=re.findall('<script>(.*?)</script>',html,re.S)
    model, _=json.JSONDecoder().raw_decode(js.split('const experiment=',1)[1])
    with (BASE/'Starts.csv').open('r',newline='',encoding='ascii') as fp:
        source=list(csv.DictReader(fp))
    assert len(source)==len(model['rows'])==560
    fields='method horizon start end cost required ending fees drawdown_pct meets months_at_goal omitted_asset omitted_ending closed_sales'.split()
    assert model['rows']==[{k:q[k] for k in fields} for q in source]
    combos=[dict(strategy=m,months=h,rate=c) for m,h,c in itertools.product(
        ('Hold','Fixed'),('12','16'),('Base','Stress'))]
    bundle=dict(ids=parser.ids,defaults=defaults,combos=combos,js=js)
    out=subprocess.run(['node',str(HERE/'inspect.cjs')],input=json.dumps(bundle).encode('ascii'),
                       capture_output=True,timeout=20,check=True)
    test=json.loads(out.stdout)
    assert len(test['groups'])==8
    improved='picked' in parser.ids
    assert improved==(edition!='first')
    if improved:
        assert 'aria-label="Previous start month"' in html and 'aria-label="Next start month"' in html
    initial='2025-12' if improved else '2020-01'
    first,=[r for r in source if (r['method'],r['horizon'],r['cost'],r['start'])==('Hold','12','Base',initial)]
    assert test['initial']['ending']==cash(first['ending'])
    assert test['initial']['span']==('Dec 2025 – Nov 2026' if improved else 'Jan 2020 – Dec 2020')
    assert test['initial']['success']=='11 / 72' and test['touchMoves']==(1104 if improved else 0)
    assert test['initial']['goalName']=='Reached $88,000'
    checks, warnings, winners=[],[],[]
    for group in test['groups']:
        s=group['summary']
        m,h,c=group['picks'].values()
        records=[r for r in source if r['method']==m and r['horizon']==h]
        rows=[r for r in records if r['cost']==c]
        horizon=int(h)
        n=84-horizon
        goal=40000+4000*horizon
        assert len(rows)==len(group['rows'])==n
        assert all(q['status']=='settled' and q['refused_buys']=='0' for q in rows)
        ends=[D(r['ending']) for r in rows]
        def passing(tier,omit=False):
            return {r['start'] for r in records if r['cost']==tier and D(r['ending'])>=goal
                    and (not omit or D(r['omitted_ending'])>=goal)}
        joint=passing('Base') & passing('Stress')
        stable=passing('Base',True)&passing('Stress',True)
        hits=sum(e>=goal for e in ends)
        losers=sum(e<40000 for e in ends)
        median=statistics.median(ends)
        assert not any(q['start']>='2022-01' and D(q['ending'])>=goal for q in rows)
        assert not any(int(q['months_at_goal'])>=horizon for q in rows)
        assert s['goalName']=='Reached '+cash(goal,0) and s['success']==f'{hits} / {n}'
        assert re.search(rf'\b{len(joint)} start(?:s)? at both cost levels',s['goalDetail'])
        assert s['middle'] in (cash(median,0),cash(median))
        assert s['medianDetail']==delta(median-40000)+' vs cash'
        assert s['losers']==f'{losers} / {n}' and s['steady']==f'0 / {n}'
        assert s['worst'] in ('Lowest finish '+cash(min(ends),0),'Lowest finish '+cash(min(ends)))
        assert s['range']==f'First month of each {horizon}-month simulation'
        assert f'{n-24} starts from 2022 onward, 0 reached {cash(goal,0)}' in s['timing']
        assert re.search(rf'\b{len(joint)} start(?:s)? reached the ending target',s['overlap'])
        if improved:
            assert f'contributor, {len(stable)} still reached' in s['overlap']
            assert s['measure']==('Includes gains and losses on unsold coins' if m=='Hold' else 'All coins sold at each month-end')
        else:
            assert f'left {len(stable)} that still reached' in s['overlap']
            if m=='Fixed' and 'Includes changes in unsold coins' in html:
                warnings.append([m,h,c,'measure','All coins are sold at month-end.'])
        assert ('at the end' in s['policy'])==(m=='Hold')
        assert ('month-end' in s['policy'])==(m=='Fixed')
        for field in ('goalDetail','overlap'):
            if re.search(r'\b1 starts\b',s[field]):
                warnings.append([m,h,c,field,'1 starts'])
        grid=['',*'JFMAMJJASOND']
        for i,(row,seen,ending) in enumerate(zip(rows,group['rows'],ends,strict=True)):
            if i%12==0:
                grid.append(str(2020+i//12))
            grid.append(i)
            assert row['start']==ym(i) and row['end']==ym(i+horizon-1)
            assert row['required']==str(goal) and int(row['meets'])==(ending>=goal)
            assert int(row['closed_sales'])==(3 if m=='Hold' else 3*horizon)
            if row['start'] in joint:
                winners.append(set(range(i,i+horizon)))
            assert seen['index']==i
            assert seen['span']==label(i)+' – '+label(i+horizon-1)
            assert seen['ending']==cash(ending)
            if improved:
                assert seen['picked']==label(i)+' · '+cash(ending)
            assert seen['change']==delta(ending-40000)+' vs cash'
            assert seen['changeStyle']==('positive' if ending>=40000 else 'negative')
            cat,symbol,msg=('hit','✓','reached target') if ending>=goal else (
                ('loss','−','loss') if ending<40000 else ('up','+','gain below target'))
            assert seen['category']==cat and seen['symbol']==symbol
            assert seen['title']==seen['aria']==f'{label(i,True)} · {cash(ending)} · {msg}'
            assert seen['details']==[
                'Average change / month',delta((ending-40000)/horizon),
                'Months gaining $4,000',row['months_at_goal']+' / '+h,
                'Worst drop from a peak',f"{D(row['drawdown_pct']):.2f}%",
                'Modeled costs',cash(row['fees']),'Simulated sales',row['closed_sales'],
                'Above target' if ending>=goal else 'Below target',cash(abs(ending-goal))], (row,seen)
            if ending>=goal:
                assert row['omitted_asset']=='BNB' and 'Without BNB' in seen['fragile']
                assert cash(row['omitted_ending']) in seen['fragile']
            else:
                assert 'missed the target' in seen['fragile']
        assert group['calendar']==grid and rows[-1]['end']=='2026-11'
        checks.append(dict(method=m,months=h,fee=c,starts=n,hits=hits,both=len(joint),
                           both_without_BNB=len(stable),losses=losers,median=cash(median),
                           last_start=rows[-1]['start']))
    assert set.intersection(*winners)=={12,13}
    assert sum(x['starts'] for x in checks)==560
    assert (not warnings if improved else len(warnings)==8)
    return dict(edition=edition,sha256=digest,csv=CSV,rows=560,links=8,selectors=8,
                touch_moves=test['touchMoves'],keyboard_moves=64,initial=test['initial'],
                data_cells=560*len(fields),common_months=['2021-01','2021-02'],groups=checks,
                display_issues=warnings)

if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    print(json.dumps([audit('first',FIRST),audit('second',SECOND)],indent=2))
