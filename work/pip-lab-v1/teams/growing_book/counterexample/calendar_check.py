"""Cross-check price schedules, cutoff classifications, reset effects and missing exposure."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from availability import *

CALENDAR='690b3c02b6f29062dd7b21a43bf9bf4eb3b7ec60dc5c88ab891c22322e32d51d'
AVAIL='ef2b7a38a0dfae751d2df8516f55acfd849b296685c4ea970f69428f55f5e77c'
COVERAGE='d5158b30f1cdb761d2b6777c26f77239483fb3690de8cbc686e5ee57c15b93fa'

def source_audit():
    read(LEAD/'Coverage.md',COVERAGE)
    proto,inventory,events=load(DESIGN)
    primary=json.loads(read(LEAD/'Calendars.json',CALENDAR))
    require(primary['plan']==DESIGN and primary['receipt']==RECEIPT and primary['protocol']==PROTOCOL)
    totals=Counter()
    for group in GROUPS:
        for phase in STAGES:
            for role in ROLES:
                name=f'{group}/{phase}/{role:02}'
                book=primary['calendars'][name]
                ours=inventory[f'{group}/{role:02d}/{phase}']
                require(book['earliest']==ours['start'] and book['right']==ours['end'])
                require(book['role']==role and book['duration']==proto['hours'][role-1])
                require(len(book['events'])==len(events[group,phase,role]))
                totals['calendars']+=1
                for orig,lead in zip(events[group,phase,role],book['events'],strict=True):
                    require(lead==dict(decision=orig['decision'],symbol=orig['symbol'],entry=orig['decision']+H,
                        observed=orig['observed'],kind=orig['kind'],ratio=orig['ratio'],native=orig['size'],net=orig['net']))
                    totals['matched']+=1
                    totals[orig['kind']]+=1
                control=primary['controls'][f'{group}/{phase}']
                require(month_start(control['left'])==ours['start'] and month_start(control['right'])==ours['end'])
                for case in TERMS:
                    require(archived_change(620_000,control['ratio'],case)==ours['sol'][case])
    return totals

def diagnostics():
    totals=source_audit()
    saved=json.loads(read(HERE/'Availability.json',AVAIL))
    clock=json.loads(read(HERE/'Clock.json',CLOCK))
    original=json.loads(read(LEAD/'Calendars.json',CALENDAR))
    require(saved['clock']==CLOCK and saved['method']==fingerprint(HERE/'availability.py'))
    rows={}
    censor={}
    resets={}
    for k,a in saved['accounts'].items():
        g,phase,policy,size,case=k.split('/')
        first=month_start(min(a['roles']))
        last=month_start(move(max(a['roles']),1))
        c=Counter()
        for t in range(first,last,6*H):
            m=month(t)
            i=a['roles'][m]
            if a['missing'] and t>a['missing']['hour']:
                c['after_bought_gap']+=1
                continue
            if not i:
                c['cash_policy']+=1
            else:
                book=original['calendars'][f'{g}/{phase}/{i:02}']
                c['active_grid']+=1
                if book['events'] and book['events'][-1]['kind']=='unpriced' and t>book['events'][-1]['observed']:
                    c['missing_source_active_grid']+=1
                    if k not in censor:
                        censor[k]=dict(first_missing=t,role=i,gap=book['events'][-1]['observed'])
        if k in censor:
            require(a['source_missing']==month(censor[k]['first_missing']))
        else:
            require(a['source_missing'] is None)
        for r in a['holdings']:
            require(r['decision']+H==r['entry'] and a['roles'][month(r['decision'])]==r['role'])
            require(r['pre']>=10*(r['request']+2*TERMS[case][1]) and accepts(r['request'],r['pre'],TERMS[case][1]))
            c['held_price_hours']+=(r['observed']-r['entry'])//H+int(r['exit'] is not None)
            if r['exit'] is not None:
                c['timed_sales' if r['kind']=='time' else 'stopped_sales']+=1
        require(a['sales']==c['timed_sales']+c['stopped_sales'])
        c['scheduled']=a['starts']
        c['unpriced_bought']=int(bool(a['missing']))
        c['cash_month_own_sales']=sum(a['roles'][month(r['exit'])] is None for r in a['holdings'] if r['exit'] is not None)
        rows[k]=dict(c)
        if policy=='Monthly' and size=='Growth':
            tests=list(a['reset'].items())
            resets[k]=dict(active_months_with_free_slots=len(tests),
                months_with_wrong_request=[m for m,t in tests if t['request']!=620_000],
                first_requests={m:r['request'] for m,r in tests},
                first_settled={m:r['settled'] for m,r in tests})
    result=dict(origin=CALENDAR,coverage=COVERAGE,method=fingerprint(HERE/'calendar_check.py'),
                availability=AVAIL,clock=CLOCK,counts=dict(totals),censor=censor,reset=resets,grid=rows)
    return result

if __name__=='__main__':
    result=diagnostics()
    print(write('CalendarCheck.json',result))
    print(result['counts'],result['censor'])
    for k,v in result['grid'].items():
        if k.endswith('Monthly/Growth/standard') or k.startswith('solana/later') and k.endswith('Growth/standard'):
            print(k,v)
