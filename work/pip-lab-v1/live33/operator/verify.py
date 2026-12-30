"""Independently replay the handoff, release and anonymous observation checks."""
from pathlib import Path
from collections import Counter
from itertools import combinations
import hashlib,json,sys
HERE=Path(__file__).resolve().parent
LIVE=HERE.parent
LAB=LIVE.parent
def read(p):
    return json.loads(p.read_bytes())
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def ids(lead,who):
    name=who.split('/')[-1]
    target=('/root/'+lead)+('' if name==lead else '/'+name)
    assert who in (name,target)
    return target
def registry():
    prev=read(LAB/'relay33/operator/Roster.json')
    assert len(prev['teams'])==prev['leads']==11 and prev['total']==33
    used=set()
    records=[]
    teams=[]
    for i,team in enumerate(prev['teams']):
        lead=team['lead']
        specialist=team['specialist']
        assert team['critic']=='critic'
        roles=[lead,specialist,'critic']
        people=[ids(lead,n) for n in roles]
        teams.append(dict(lead=lead,specialist=specialist,critic='critic',task=i+460))
        folder=LIVE/lead
        assert (folder/'Handoffs.md').is_file()
        for phase,loc in [('investigation',folder),('field',LIVE/'field'/lead)]:
            assert all((loc/k).is_file() for k in ('Review.md','verify.py','Owners.json'))
            rows=read(loc/'Owners.json')
            assert len(rows)==3 and {ids(lead,r['id']) for r in rows}==set(people)
            for row in rows:
                owner=ids(lead,row['id'])
                path=(loc/row['file']).resolve(strict=True)
                assert path.is_relative_to(loc.resolve()) and path.is_file() and path.stat().st_size>0
                rel=path.relative_to(LIVE)
                assert str(rel).casefold() not in used
                used.add(str(rel).casefold())
                task=row['task'].strip()
                assert task
                records.append(dict(phase=phase,owner=owner,task=task,file=rel.as_posix(),digest=sha(path)))
    assert len(records)==len(used)==66
    assert sorted(Counter(r['owner'] for r in records).values())==[2]*33
    assert len({r['task'].casefold() for r in records})==66
    assert len({r['digest'] for r in records})==66
    return dict(teams=teams,records=records,distinct_assignments=33,delivery_phases=2,
                roadmap_owner='evidence50',not_a_measure_of_concurrency=True)

def verify():
    roster=registry()
    qa=read(HERE/'Checks.json')
    used={item['item']:item['exit'] for run in qa for item in run['out']}
    assert len(used)==34 and not any(used.values())
    assert [r['item']for q in qa for r in q['out'] if r['exit']]==['opportunity']
    assert all((LIVE/k/'verify.py').is_file()for k in used)
    assert all('field/'+r['lead'] in used for r in roster['teams'])
    assert all(('dataset/next' if r['lead']=='dataset' else r['lead'])in used for r in roster['teams'])
    assert sha(HERE/'trial02.json')==read(HERE/'tests02.json')['manifest']==read(HERE/'installed.json')['manifest']==read(HERE/'ready.json')['verified']
    files=read(HERE/'trial02.json')
    assert len(files)==337 and all(sha(HERE/'trial02'/k)==h for k,h in files.items())
    cert=read(HERE/'installed.json')
    assert cert['disarmed']and cert['stopped_between_scans']and cert['unchanged_account_while_copying']
    assert len(cert['changed'])==14 and cert['before_cycle']==17737 and cert['prior_warning_count']==104
    assert read(HERE/'tests01.json')['checks']['failed']==16
    checks=read(HERE/'tests02.json')['checks']
    assert all(checks[k]==0 for k in ('errors','exit','failed','skipped','denied','expected_failures'))
    assert checks['tests']==cert['tests']==2216
    rec=LIVE/'field/dataset/Receipt.json'
    assert sha(rec)=='3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f'
    receipt=read(rec)
    assert all(sha(HERE/k)==v for k,v in receipt['files'].items())
    assert receipt['cycles']==list(range(17738,17750)) and receipt['discrepancies']==[]
    tally=Counter()
    reasons=Counter()
    for i in receipt['cycles']:
        r=read(HERE/'screens'/f'{i}.json')
        n=r['counts']['candidates']
        assert r['cycle']==i and r['counts']['workers']==12 and r['projected'] and not r['technical_pass']
        assert n==r['row_counts']['matched']==r['row_counts']['reference']
        assert 12*n==r['row_counts']['ballots']
        reasons.update(r['label_totals'])
        for k in ('reports','requested','candidates','complete'):tally[k]+=r['counts'][k]
        for k in ('ballots','matched','reference','approved','entered'):tally[k]+=r['row_counts'].get(k,0)
        tally.update(failed=r['failed'],skipped=r['skipped'])
    assert all(receipt['totals'][k]==v for k,v in tally.items())
    assert reasons==Counter(safety=21,recency=1,entry_split_refused=9)
    assert (tally['reports'],tally['requested'],tally['candidates'],tally['complete'])==(30,9,31,0)
    mem=read(HERE/'Memory.json')
    assert mem['write_claim_verified'] and mem['repeat_overlap']==dict(both=5,neither=80,new_only=0,old_only=222)
    assert mem['staged_repeats']['explicit_adverse']==5
    assert sha(LIVE/'field/visual/PriceChecks.html')=='8b44b9750bd0d499ff21fda7db188f494ee88d71816c41815437e30ffc21b97e'
    later=read(HERE/'split/Observed.json')
    assert later['cycle']>receipt['cycles'][-1] and later['same_cycle_after']and later['public']and later['watch_only']
    assert later['status']=='unsupported route split' and later['amount_raw']==820000
    step,hop=later['steps']
    assert step['starts_path'] and step['bridge'] and step['bps_ok']and step['alts']==3
    assert hop['matches_pool'] and hop['pool'] and hop['bps_ok'] and hop['alts']==0
    assert 0<later['received']-later['dispatched']<8
    return roster,dict(teams=len(roster['teams']),owners=33,role_pairs_per_phase=sum(1 for _ in combinations(range(33),2)),
        unique_files=len(roster['records']),independent_checks_by_team=11,verified_scripts=len(used),
        first_trial_failed=16,corrected_suite=checks['tests'],verified_files=len(files),
        scanner_cycles=len(receipt['cycles']),aggregate=dict(tally),reasons=dict(reasons),historical_only=mem['repeat_overlap'],
        separate_split_diagnostic=dict(cycle=later['cycle'],alternatives=step['alts'],amount_raw=later['amount_raw']),
        step_one=[1,4],fresh_sales=[0,100],permission=False)
def run():
    values=verify()
    for name,obj in zip(('Roster.json','Verification.json'),values,strict=True):
        f=HERE/name
        if sys.argv[1:]==['publish'] and not f.exists():
            with f.open('x',encoding='utf-8')as fp:json.dump(obj,fp,indent=2,sort_keys=True)
        assert read(f)==obj
    print(json.dumps(values[-1]))
if __name__=='__main__':run()
