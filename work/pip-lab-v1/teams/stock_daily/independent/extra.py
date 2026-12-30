"""Post-score summaries from the already sealed independent reconstruction."""
from pathlib import Path
from operator import itemgetter
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from release import *

PIN = 'f6b8bd4dd5324cb91da568b91676aeb3a0c9b988f5c3b24f65d9de7834c52436'
PIN2 = '3c97e699aa444b6bc97b364d6e9e61971255380f126c85e38ff76e123c5e6054'
BASE = ROOT.parent/'primary'
passed = Counter()


def verify_item(category, item, expected, actual):
    if isinstance(expected,F):
        need(type(actual) is str and abs(D(words(expected))-D(actual)) <= D('1e-12'),
             f'{category} {item} {words(expected)} vs {actual}')
    else:
        need(type(expected) is type(actual) and expected == actual,f'{category} {item} {expected} vs {actual}')
    passed[category] += 1


def compare_object(label, obj, actual, complete=True):
    if complete:
        need(obj.keys() == actual.keys(), f'keys {label}')
    for k,v in obj.items():
        verify_item(label,k,v,actual[k])


def expanded(rows, first, last, reference):
    span = rows[first:last]
    end = rows[last - 1]
    invested = [i for i in range(first,last) if rows[i]['active'] and
                (i == 0 or rows[i-1]['units'] == 0)]
    basis = F(0)
    for j in range(last):
        if not rows[j]['units']:
            basis=F(0)
        elif j == 0 or rows[j-1]['units'] == 0:
            basis = INITIAL if j == 0 else rows[j-1]['cash']
    return dict(
        months=reference['months'], opening_value=reference['opening'],
        ending_cash=end['cash'],ending_value=reference['value'],
        net=reference['net'],through=reference['last'],monthly_average=reference['per_month'],
        open_units=end['units'],open_cost=basis,months_in_spy=reference['invested'],
        fees=reference['fees'],sales=reference['sales'],purchases=len(invested),
        positive_months=reference['gain_months'],losing_months=reference['loss_months'],
        months_at_goal=reference['income_months'],closed_net=reference['realized'],
        peak_to_trough_usd=reference['peak_loss'],drawdown_pct=-reference['peak_pct'],
        target_gain=F(4000)*len(span),target_met=reference['gain_target'],
        best_net=reference['best'],worst_net=reference['worst'],
        best_month=max(span,key=itemgetter('net'))['period'],
        worst_month=min(span,key=itemgetter('net'))['period'],
        **{'from':reference['first']})


def run_check():
    checked()
    mine = open_doc(ROOT/'DailyProof.json', PIN)
    lead = open_doc(BASE/'Results.json', PIN2)
    need(lead['source_sha256']==mine['archive'] and lead['as_of']==mine['as_of'],'source')
    for f,p in lead['digests'].items():
        open_doc(BASE/f,p)
    primary = open_doc(BASE/'Study.json',mine['primary']['months'])
    scan = open_doc(BASE/'Scan.json',mine['primary']['scan'])
    raw = (LAB/'multi_asset'/'Adjusted.csv').read_bytes()
    need(digest(raw)==mine['archive'],'snapshot')
    ds,cols = table(raw,mine['as_of'])
    data=score(ds,cols)
    doc=dict(data,preflight=SCOPE,source=mine['archive'])
    need(digest(encode(doc))==mine['independent']['Daily'],'frozen results')
    compare_object('manifest',dict(first_session=str(ds[0]),sessions=len(ds),instruments=len(cols),
                                   as_of=str(ds[-1]),source_sha256=digest(raw)),lead,False)
    for role,record in [('scan', scan),('study',primary)]:
        compare_object(role,dict(first_session=str(ds[0]),as_of=str(ds[-1]),
                                 session_count=len(ds),source_sha256=digest(raw)),record,False)
    counts = data['counts']
    for key,val in [('above_sma_200','above_200'),('positive_63','positive_63'),('ahead_of_spy_63','ahead_63')]:
        compare_object('breadth', dict(eligible=counts['eligible_200' if val=='above_200' else 'eligible_63'],
                                       matched=counts[val]),scan['breadth'][key])
    def check_market(label,last,record):
        def ok(s):
            return cols[s][last] * 200 > sum(cols[s][last-199:last+1])
        flags={k:ok(k) for k in CHOICE}
        compare_object(label,dict(missing_sectors=[],required_sectors=9,
                                   sectors_above_200=sum(flags.values()),sectors_evaluated=9,
                                   spy_above_200=ok('SPY'),trend_only=ok('SPY')),record,False)
        compare_object(label,flags,record['sector_above_200'])
    check_market('market', len(ds)-1, scan['market'])
    end=next(i for i in range(len(ds)-1,-1,-1) if ds[i].month != ds[-1].month)
    check_market('incomplete',end-1,primary['coverage']['incomplete']['market'])
    compare_object('incomplete',dict(start=str(ds[end]),signal_date=str(ds[end-1]),through=str(ds[-1]),
                                    scored=False,economic_gain=None),primary['coverage']['incomplete'],False)
    n=len(data['intervals'])
    verify_item('coverage','months',n,primary['coverage']['full_months'])
    verify_item('coverage','intervals',n,len(primary['decisions']))
    for slot,ref in zip(data['intervals'],primary['decisions']):
        expected={k:slot[k] for k in ('trend','close','end','signal_date','period','start')}
        expected.update(passive=True,cash=False,open=slot['px'],sectors_above_200=slot['count'],
                        sectors_evaluated=len(CHOICE),breadth=slot['trend'] and slot['count']>=5)
        compare_object('decisions',expected,ref)
    lengths=Counter()
    for k,record in data['summary'].items():
        cost,rule = k.split('/')
        rows=[r for r in data['months'] if r['strategy']==rule and r['cost']==cost]
        ref=primary['summaries'][cost][rule]
        for label,name,i,j in [('first_year','first',0,12),('following','next',12,n),
                               ('all','all',0,n),('last_year','recent',n-12,n)]:
            compare_object('windows',expanded(rows,i,j,record[name]),ref[label])
            lengths['windows']+=1
        annual=record['rolling']
        count=sum(v['net'] >= 48000 for v in annual)
        verify_item('counts','rolling_years',len(annual),ref['rolling_years'])
        verify_item('counts','rolling_years',len(annual),len(ref['each_year']))
        verify_item('counts','rolling_years_at_goal',count,ref['rolling_years_at_goal'])
        for i, result in enumerate(annual):
            compare_object('rolling',dict(net=result['net'],target_met=result['net']>=48000,
                                          through=result['last'],**{'from':rows[i]['period']}),
                           ref['each_year'][i])
            lengths['rolling']+=1
        if rule=='omit_best':
            verify_item('omissions',cost,data['omitted'][cost],ref['omitted'])
    result=dict(lead=PIN2,proof=PIN,script=digest(Path(__file__).read_bytes()),
                checked=dict(passed),total=sum(passed.values()),differences=0,counts=dict(lengths))
    print(result)
    print('proof',save(ROOT/'SummaryMatch.json',encode(result)))


if __name__ == '__main__':
    run_check()
