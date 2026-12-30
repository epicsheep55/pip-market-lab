"""Compare source arithmetic, schedule, six paths and equal-length sales with an independent reader."""
import sys, json, csv, copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from price import HERE, check, digest, day, score, checked, CAL, save, tally

SECOND=HERE.parent/'teams/jev_replay_check'
TAGS={
 HERE/'Results.json':'137ce60d77660bb472e9dbfd6581406aec81a0f9684df019f9cb1703b0135d92',
 HERE/'Recorded.json':'cab0d2c5dd2130bdcb4bcb3433cdc158e936dc1d2a06028837065ff5c6610396',
 HERE/'Calendar.json':CAL,
 SECOND/'Picks.csv':'33fcf90aba33f8f684d4621bd9df1575a218c4b4bbb0142ff3240490bb371164',
 SECOND/'Totals.json':'5f8dd0bee23522109f412ed10b00d8a9d4361223888fcbcc0f407ff42e160f0e'}
def read(p):
    check(p.resolve()==p)
    b=p.read_bytes()
    check(digest(b)==TAGS[p])
    if p.suffix=='.json':return json.loads(b)
    return list(csv.DictReader(b.decode().splitlines()))

def agree(x,y):
    field={'at_least_15pct_down':'down15','best_asset':'highest','completed':'sales','fixed_cost':'fixed',
        'gross':'gross','gross_wins':'gross_wins','net':'net','net_by_asset':'by_symbol','net_excluding_best_asset':'highest_removed',
        'net_excluding_best_sale':'best_removed','settled_cash':'last_cash','variable_cost':'rate_and_rounding','wins':'net_wins'}
    # The second reader removes the single largest sale even when all outcomes lost.
    # Retain its exact figure and prove both definitions using that same largest sale.
    for to,fr in field.items():
        if to=='net_excluding_best_sale':
            top=y['best_sale']['net']
            check(x[fr]==x['net']-max(0,top) and y[to]==x['net']-top)
        else:check(x[fr]==y[to])
    check(x['largest_gain']==max(0,y['best_sale']['net'] if y['best_sale'] else 0))
def peer(x,y):
    check(x['peer_sum_by_five']==y['sum_five_net'] and x['starts_with_missing_peer']==len(y['missing_sets']))
    check((None if x['peer_delta_by_five'] is None else x['peer_delta_by_five']/5)==y['selection_minus_mean_other'])

def compare(report,details,cal,rows,second):
    picks=[dict(date=day(t['t']),timestamp=str(t['t']),symbol=t['s']) for p in cal['periods']for t in p['schedule']]
    check(rows==picks)
    common=second['common_standard']
    both=second['common_all_modes']
    names=['gross','standard','stress']
    states={'unknown':'unknown','complete':'reached_end','capacity':'size_limit'}
    check(common==min(len(f['standard'])for f in details) and both==min(len(l[k])for l in details for k in names))
    output=[]
    for i,date in enumerate(('2024-01-01','2025-04-01')):
        p=second[date]
        src=report['reproduced']['details'][i]
        t=p['source']
        check([src[k]for k in ('eligible','trigger','longs','shorts')]==[t[k]for k in ('complete','triggers','long','short')])
        check(round(src['total_signed_bp']/src['trigger'],3)==t['gross_log_bp_15'])
        check(round(src['correct']/src['trigger']*100,2)==t['hit_pct_15'])
        w=report['periods'][i]
        check(len(w['missing_scheduled'])==p['chosen_missing_15m'])
        check(len(w['missing_scheduled'])+len(w['missing_scheduled_peer'])==p['all_six_missing_15m'])
        d=details[i]
        for case in names:
            a=w['accounts'][case]
            b=p[case]
            check((a['status'],a['blocked_on'],a['end_cash'])==(states[b['status']],b['first_unfilled_day'],b['terminal']))
            agree(tally(d[case]),b['booked'])
            agree(a['summary'],b['booked'])
            if a['first100']:agree(a['first100'],b['first_100'])
            agree(tally(d[case][:both]),p['equal_all_modes'][case])
        x=tally(d['standard'][:common])
        agree(x,p['equal_standard'])
        for r,n in [(w['accounts']['standard']['summary'],'standard_peers_booked'),(w['accounts']['standard']['first100'],'standard_peers_first_100'),
                    (x,'equal_standard_peers'),(tally(d['standard'][:both]),'equal_all_modes_peers')]:peer(r,p[n])
        output.append(dict(first_100=w['accounts']['standard']['first100'],common_standard=x,
          common_all={k:tally(d[k][:both]) for k in names},at_midnight=sum(r['t']%86400==0 for r in cal['periods'][i]['schedule'])))
    return dict(sources={p.name:h for p,h in TAGS.items()},checker=digest(Path(__file__).read_bytes()),matched_picks=len(picks),
         common_all=both,common_standard=common,stress_best_sale_convention="positive only vs largest signed",windows=output,matched=True)

if __name__=='__main__':
    args=[read(p) for p in TAGS]
    with checked()as d:
        x,y=score(d)
    x['fills']=save('Recorded.json',y)
    check(json.loads(json.dumps([x,y],allow_nan=False))==args[:2])
    q=compare(*args)
    print(save('Match.json',q),q['matched_picks'],q['common_all'],q['common_standard'])
    for w in q['windows']:
        print(w['at_midnight'],w['common_standard']['net'],[x['net'] for x in w['common_all'].values()])