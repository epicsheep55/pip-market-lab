"""Twelve scheduled slots. Only supplied aggregate observations are eligible."""
from pathlib import Path
import runpy,json,math
HERE=Path(__file__).resolve().parent
base=runpy.run_path(str(HERE/'build.py'))
load_first=base['load_first']
assess=base['assess']
stats=base['stats']
instant=base['instant']
KEYS='candidates reports requested skipped failed pairs approved vetoed full_worker_slots stale outage fresh omissions holds'.split()


def validate(row,cycle):
    if type(row)!=dict or row.keys()!=load_first().keys():
        raise ValueError('Unexpected receipt fields')
    for k in ('cycle','approved','skipped','failed','vetoed'):
        if type(row[k])!=int or row[k]<0:
            raise ValueError('Invalid receipt count')
    for k in ('at','published'):
        if type(row[k]) not in (float,int) or not math.isfinite(row[k]) or row[k]<=0:
            raise ValueError('Invalid timestamp')
    if row['cycle']!=cycle or row['at']<row['published']:
        raise ValueError('Unexpected cycle or publication time')
    c=row['counts']
    result=assess(c)
    if result['state']=='invalid':
        raise ValueError('Inconsistent technical counts')
    n=c['candidates']
    if not (n<=6 and row['skipped']+c['requested']==n and row['failed']+c['complete']==c['requested']):
        raise ValueError('Inconsistent check counts')
    if row['approved']+row['vetoed']>n or type(row['vote_counts'])!=list or len(row['vote_counts'])!=n:
        raise ValueError('Inconsistent candidate counts')
    if any(type(v)!=int or not 0<=v<=12 for v in row['vote_counts']):
        raise ValueError('Unknown vote count')
    if abs(c['now_ms']-row['at']*1000)>1.01:
        raise ValueError('Reported and observed clocks differ')
    return result


def summarize(rows):
    first=load_first()
    if type(rows)!=list or len(rows)!=12 or not rows or rows[0]!=first:
        raise ValueError('Expected fixed first record and exactly twelve slots')
    out=dict.fromkeys(KEYS,0)
    out.update({'pass':0,'later':0,'states':[],'observed':0,'start':None,'end':None})
    prior=0
    for offset,row in enumerate(rows):
        cycle=first['cycle']+offset
        if row is None:
            out['states'].append((cycle,'Missing'))
            continue
        result=validate(row,cycle)
        if row['published']<=prior:
            raise ValueError('Out-of-order publication')
        prior=row['published']
        if offset==0: out['start']=instant(row['published'])
        if offset==11: out['end']=instant(row['published'])
        c=row['counts']
        out['observed']+=1
        for key in ('candidates','reports','requested','omissions','holds'):
            out[key]+=c[key]
        for key in ('failed','approved','vetoed','skipped'):
            out[key]+=row[key]
        out['pairs']+=c['complete']
        out['full_worker_slots']+=int(c['workers']==12)
        out['stale']+=int(bool(c['complete'] and not result['fresh']))
        out['outage']+=int(c['risk_outage'])
        out['fresh']+=int(result['fresh'])
        passed=result['technical_pass']
        out['pass']+=int(passed)
        out['later']+=int(passed and offset>0)
        label={'pass':'Pass','no_candidates':'Empty','no_checks':'Skipped','no_reports':'No data',
               'partial_reports':'Partial','blocked':'Held','no_pair':'No pair','expired':'Expired'}[result['state']]
        out['states'].append((cycle,label))
    assert out['pass']==out['later'] and out['reports']+out['omissions']==out['candidates']
    return out


def section(out):
    n=out['candidates']
    metrics=stats([
       ('pass','All scans',f"{out['pass']}/12"),
       ('later','Later scans',f"{out['later']}/11"),
       ('reports','RugCheck reports',f"{out['reports']}/{n}"),
       ('checked','Candidates checked',f"{out['requested']}/{n}"),
       ('skipped','Skipped',out['skipped']),
       ('failed','Failed checks',out['failed']),
       ('pairs','Quote pairs',out['pairs']),
       ('approved','Approved',out['approved']),
       ('entered','Entries',out['entered']) if 'entered' in out else ('vetoed','Vetoed',out['vetoed']),
       ('workers','All 12 workers',f"{out['full_worker_slots']}/12"),
       ('stale','Expired scans',out['stale']),
       ('outage','Risk outages',out['outage'])],'window')
    slots=[]
    for cycle,state in out['states']:
        color='pass' if state=='Pass' else ('absence' if state in ('Missing','Expired','No data') else 'neutral')
        slots.append(f'<div data-cycle="{cycle}">{cycle}<span class="{color}">{state}</span></div>')
    clock=f"Last scan published {out['end']}" if out['end'] else 'Last scan unavailable'
    if 'observed_end' in out:
        clock+=f" and observed {out['observed_end']}"
    missing=12-out['observed']
    scope=f'{missing} missing. Candidate totals use observed scans only.' if missing else 'All 12 scans were recorded.'
    note=''
    if 'entered' in out:
        note="""<p class="note"><strong>All 9 checks ended in a split-route refusal.</strong> Pip skipped 21 candidates for safety and 1 because the recency check failed. All 31 reviews were for reference only.</p>
<p class="footnote">Partial means one safety report was missing. Skipped means no candidate reached a price check. No pair means a check failed to return both prices.</p>"""
    return f"""<section class="panel" id="window" aria-labelledby="batch-title">
<p class="label">12 scans after release</p>
<div class="lead"><h2 id="batch-title">Technical passes</h2><p>{clock}</p></div>
<p class="note">The first cycle is included once in 12. Later scans cover the remaining 11. {scope}</p>
<div class="marker">{''.join(slots)}</div>
{metrics}
{note}
<p class="terms">A pass requires every safety report, at least one current quote pair, all 12 workers and no outage or independent hold. A check counts one candidate, even when a local refusal stops the request.</p>
<p class="footnote">A scan counts as expired only when it had a complete pair and none remained current at observation.</p>
</section>"""


def page(rows):
    return base['render'](section(summarize(rows)))
