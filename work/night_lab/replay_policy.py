"""Local, read-only replay of a different quote schedule. No transactions or API calls.

Match every valid funded ballot to the observation log. The only outputs are
aggregated diagnostics and an observation fingerprint. No wallet data are stored.
"""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
base=HERE.parent/'pip-night-candidate'
focus=HERE/'study'
state=HERE.parents[1]/'outputs'/'crypto_consensus'/'runtime'/'mainnet'
sys.path[:0]=[str(HERE),str(base)]
from core.models import Candidate,AGENTS
from core.voting_engine import tally
from core.storage import fingerprint
from agents.market import accumulation_signal,volume_signal,entry_signal,ENTRY_READY
from agents.proof import recent_sale
from data.review_memory import remember,directional_counts,measured_surge
from core.pipeline import below_quote_threshold,deferred_quotes
from agents.risk import rug_issues
from workflow import review_id,tag,opportunities,creator_stage,heldout
def valid(r):
    try:
        if r.get('roster')!='flip12-v1' or r.get('mode')!='live' or r.get('source')!='live' or r.get('reference_only') is not False or r.get('faults') or r.get('cycle')<561:return False
        e=r['evidence']
        if not e["mint"]==r["mint"] or fingerprint(e)!=r['evidence_hash']:return False
        d=tally(r['votes'])
        return d.yes==r["yes"] and d.approved==r['approved'] and not d.faults and list(d.vetoes)==r['vetoes']
    except Exception:return False
def livehistory():
    rows=[]
    seen=set()
    for f in ['decisions.3.jsonl','decisions.2.jsonl','decisions.1.jsonl','decisions.jsonl']:
        if not (state/f).exists():continue
        with (state/f).open(encoding='utf8') as t:
            for l in t:
                try:r=json.loads(l)
                except ValueError:continue
                if not valid(r):continue
                key=r['cycle'],r['mint'],r['at']
                if key in seen:continue
                seen.add(key)
                rows.append(r)
    return sorted(rows,key=lambda r:r['at'])
def yes(r):return {v['agent'] for v in r['votes'] if v['vote']=='YES'}
def candidate(r):return Candidate(**r['evidence'])

def rerank_trials(xs):
    from data.review_memory import OFF_BAND_SECONDS
    from data.feeds import _active_pool
    history={};recency={};trials=[];flags=[]
    for r in xs:
        c=candidate(r)
        key=(c.mint,c.pair)
        last=history.get(key)
        cycle=r["cycle"]
        if (last and last.one_sided and last.venue==c.dex_id and last.quote_mint==c.quote_mint
            and last.weak_creator==c.creator and 0<=r["at"]-last.at<=OFF_BAND_SECONDS
            and 1<=cycle-recency[c.mint]<=3 and _active_pool(c,r["at"])
            and c.observed_at>=last.observed_at and not directional_counts(c) and not measured_surge(c)):
            trials.append(r)
        remember(history,r,r['at']);recency[c.mint]=cycle
        if key in history and history[key].one_sided:flags.append(r)
    return dict(records=len(xs),flags=len(flags),trials=len(trials),
      tokens=len(set(r['mint'] for r in trials)),veto_free=sum(not r['vetoes'] for r in trials),
      either_flow=sum(bool(yes(r)&{'WHALE_TRACKER','VOLUME_ANALYST'}) for r in trials),
      high=max((r['yes'] for r in trials),default=None),approved=sum(r['approved'] for r in trials))


def analyze(rows):
    cycles={}
    for row in rows:cycles.setdefault(row['cycle'],[]).append(row)
    counts=Counter()
    by_venue={}
    creators=Counter()
    paths=[]
    for cycle,group in cycles.items():
        tokens=[candidate(r) for r in group]
        deferred=deferred_quotes(tokens,dict(armed=True),cycle,max(r['at'] for r in group))
        for i,(r,c) in enumerate(zip(group,tokens)):
            votes=yes(r)
            creators[creator_stage(c.dev_status,r.get('dev_coverage') is True)]+=1
            q=str(c.quote_status or '')
            trig=entry_signal(c)[0]==ENTRY_READY
            paths.append(opportunities(votes,trig,c.dev_rugs,c.dev_dumps))
            counts['chart']+=int(trig)
            counts['clear']+=int(not r['vetoes'])
            counts['approved']+=int(r['approved'])
            counts['sized']+=int('POSITION_SIZER' in votes)
            counts['together']+=int({'VOLUME_ANALYST','WHALE_TRACKER'}<=votes)
            counts['size_and_rug']+=int({'RUG_GUARD','POSITION_SIZER'}<=votes)
            if below_quote_threshold(c):
                checks={'DEV_WATCHER','VOLUME_ANALYST','WHALE_TRACKER','MIGRATION','SNIPER_EXEC'}
                counts['contradictions']+=int(len(checks-votes)<3)
            # A screening review can involve two or more actual requests.
            # Count the opportunities for screening, never the network calls.
            if not q.startswith(('entry ','exit ','Impact ')) and q!='verified':continue
            counts['screens']+=1
            venue=c.dex_id if c.dex_id in ('raydium','pumpswap') else 'other'
            k=by_venue.setdefault(venue,Counter())
            k['screens']+=1
            k['both']+=int(c.quote_full is True)
            k['impact']+=int('exceeds the 1% cap' in q or (c.impact_pct is not None and c.impact_pct>1))
            k['bridge']+=int('unsupported' in q)
            if i in deferred:
                counts['skips']+=1
                counts['skipped_approved']+=int(r['approved'])
                counts['skipped_clear']+=int(not r['vetoes'])
                counts['skipped_high']+=int(r['yes']>=7)
                counts['skipped_yes']+=int(c.quote_full is True)
    counts.update({key:sum(int(p[key]) for p in paths) for key in (paths[0] if paths else {})})
    return dict(total=len(rows),cycles=len(cycles),distinct=len({r['mint'] for r in rows}),
                counts=counts,rank=rerank_trials(rows),venues=by_venue,creators=creators)

def summarize(sample,rows):
    wanted={review_id(r) for r in sample['reviews'] if not r['reference'] and not r['faults']}
    filtered=[r for r in rows if (r['cycle'],r['at'],hashlib.sha256(r['mint'].encode()).hexdigest()[:18]) in wanted]
    if len(wanted)!=len(filtered) or not wanted:return None
    window=analyze(filtered)
    lockfile=focus/'schedule-validation.json'
    if lockfile.is_file() and lockfile.resolve()==lockfile:
        lock=json.loads(lockfile.read_text('utf8'))
        later=heldout(filtered,lock,base)
        if later:
            values=analyze(later)
            window['holdout']=dict(total=values['total'],cycles=values['cycles'],
                counts=values['counts'],start=later[0]['at'])
    return dict(id=tag(sample['reviews']),window=window)

def main():
    if not all(p.resolve()==p and p.is_dir() for p in (HERE,base,state,focus)):
        raise ValueError('Research folder mismatch')
    d=json.loads((focus/'study.json').read_text('utf8'))
    out=summarize(d,livehistory())
    if out is None:raise ValueError("Unable to match all recorded ballots")
    f=focus/'policy-audit.json'
    tmp=f.with_name(f'.audit-{os.getpid()}.tmp')
    with tmp.open('x',encoding='utf8') as fp:
        json.dump(out,fp,allow_nan=False,indent=1)
    os.replace(tmp,f)
    print(out['window'])

if __name__=='__main__':main()
