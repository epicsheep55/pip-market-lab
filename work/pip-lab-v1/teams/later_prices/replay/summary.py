"""PIP-200 qualification checks. No price file, no access to lead results."""
from collections import Counter
from datetime import datetime,UTC
import json,sys,hashlib
from pathlib import Path

HOME=Path(__file__).resolve().parent

def check(ok,name):
    if not ok: raise ValueError(name)
def get(name):
    raw=(HOME/name).read_bytes()
    return json.loads(raw),hashlib.sha256(raw).hexdigest()
def save(name,data):
    path=HOME/name
    if not path.exists():
        with path.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),bound=data),fp,sort_keys=True,indent=2)
            fp.write('\n')
    previous,h=get(name)
    check(previous['bound']==data,'report changed')
    print(name,h)
def summarize(phase):
    check(phase in ('fixture','extension'),'phase')
    prior=phase=='fixture'
    prefix='Fixture' if prior else ''
    source,h=get('Fixture.json' if prior else 'Receipt.json')
    digests=source['sealed']['outputs' if prior else 'results']
    cal,c=get(prefix+'Calendar.json')
    values,v=get(prefix+'Results.json')
    check(c==digests[prefix+'Calendar.json'] and v==digests[prefix+'Results.json'],'source hash')
    reviews=cal['reviews']
    first,last=reviews[0][0],reviews[-1][0]+21600
    eligible=sum(r[0]+25*3600<last for r in reviews)
    events=cal['events']
    booked=Counter(r[4] for r in events)
    check(len(events)==sum(r[4]=='ordered' for r in reviews),'order count')
    sold_at=Counter(r[3] for r in events)
    check(len(sold_at)==len(events),'duplicate exits')
    # With D on the six-hour grid, the next possible selection is strictly after the sale.
    gaps=[(r[3]-r[0])//21600+1 for r in events[:-1]]
    saved=sum(5-v for v in gaps)
    needed=(100-1)*5+1-eligible
    check(len(events)<100 or saved>=needed,'turnover bound')
    policy={}
    months={}
    for label,path in values.items():
        account=path['account']
        capital=account['start']
        filled=path['funded']
        funded=account['budget_end'] is not None
        check(account['n']==len(events)==len(path['changes']),'calendar count')
        check(sum(path['changes'])==account['net']==account['credits']-account['debits'],'cash conservation')
        check(sum(path['changes'][:filled])==path['funded_change'],'prefix consistency')
        check((account['first_block'] is None)==funded and funded==(filled==len(events)),'budget status')
        if not funded:
            check(account['first_block']==events[filled][0],'failed decision')
        else:
            check(account['budget_end']==capital+account['net'],'funded cash')
        periods=path['monthly']
        for r in periods:
            check(r['end']==r['opening']+r['net']==r['cash_end']+r['open_cost'],'month conservation')
        check(periods[0]['opening']==capital and periods[-1]['end']==capital+account['net'],'month endpoints')
        check(all(x['end']==y['opening'] for x,y in zip(periods,periods[1:])), 'calendar chaining')
        check(sum(r['credits'] for r in periods)==account['credits'] and
              sum(r['debits'] for r in periods)==account['debits'],'payment timing totals')
        months[label]=dict(complete=funded,
               above_opening=sum(100*r['net']>r['opening'] for r in periods),
               equal_opening=sum(100*r['net']==r['opening'] for r in periods),
               above_initial=sum(100*r['net']>capital for r in periods),
               equal_initial=sum(100*r['net']==capital for r in periods),
               meets_opening_every_month=funded and all(100*r['net']>=r['opening'] for r in periods),
               meets_initial_every_month=funded and all(100*r['net']>=capital for r in periods))
        check(months[label]['above_opening']==account['above_one'] and
              months[label]['above_initial']==account['above_fixed'],'strict threshold')
    for case in ('small','scaled'):
        standard=values[case+'|standard']
        higher=values[case+'|higher']['account']
        account=standard['account']
        capital=account['start']
        end=account['budget_end']
        def gain(value):
            return None if value is None else value>capital
        checks=dict(hundred=standard['funded']>=100,standard_funded=end is not None,cash=gain(end),
                    sol=None if end is None else end>capital+account['sol'],
                    best_sale=gain(standard['no_sale_end']),higher=gain(higher['budget_end']))
        policy[case]=dict(checks=checks,passes=all(checks.values()),
                          remaining_after_sale=account['no_sale_n'],
                          positive_after_best_month=gain(standard['no_month_end']))
    result=dict(receipt=h,method=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                decision=policy,months=months,reviews=len(reviews),admissible_slots=eligible,
                uninterrupted_ceiling=(eligible+4)//5,slots_saved_by_stops_before_final=saved,
                minimum_slots_saved_for_100=max(0,needed),codes=dict(Counter(r[-1] for r in reviews)),
                reasons=dict(booked),first=first,end_exclusive=last)
    save(prefix+'Findings.json',result)
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and
          sys.dont_write_bytecode,'Python 3.12 -I -S -B')
    summarize(sys.argv[1])
