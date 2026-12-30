"""PIP-470. Offline synthetic fixtures and pinned sanitized release artifacts only."""
from pathlib import Path
from hashlib import sha256
import json,runpy,sys

ROOT=Path(__file__).resolve().parent

def check(file):
    return runpy.run_path(str(ROOT/file))['verify']()

def verify():
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated
    receipt=check('receipt.py')
    survey=check('reference/verify.py')
    vacancy=check('reference/vacancy.py')
    pending=check('reference/pending.py')
    boundary=check('boundary.py')
    faults=check('critic/verify.py')
    assert all(x['source_sha256']==faults['source'] for x in (survey,vacancy,pending))
    assert all(x['installer_calls']==x['restarts']==0 for x in (survey,vacancy,pending))
    assert boundary['actual_restarts']==boundary['installer_calls']==0
    assert [x['owner_retained'] for x in (survey,vacancy,pending)]==[13,6,2]
    assert sum(x['owner_identity_retained'] for x in boundary['rows'].values())==7
    assert faults['scenarios']==17 and faults['synthetic_only'] is True
    missing=faults['cases']['before_prior_record']
    assert missing['retained_backup_matches'] and missing['missing']==missing['prior_pending']==['b.dat']
    assert missing['checks'][-1]=='old-failed'
    # Reconcile prior witnesses without evaluating any earlier copier or tests.
    before=ROOT.parents[1]/'copy_final'
    history=(before/'Cases.json').read_bytes()
    assert sha256(history).hexdigest()=='806fca943594b81b6edef611ac02ba960ccefbd15a959956a7489497fa32c7aa'
    assert sha256((before/'reference/remove.py').read_bytes()).hexdigest()=='f770c0da34da3a22677076e616b34ec6490966697e59f886ebc0fe71211119f7'
    original=json.loads(history)['ownership']['synthetic_cases']
    current=survey['synthetic_cases']
    for old,new in zip(original,current[:10],strict=True):
        assert all(old[k]==new[k] for k in ['existing','timing','owner_content'])
    assert [i for i,row in enumerate(original) if not row['owner_retained']]==[1,5,6]
    assert [r['timing'] for r in current[10:]]==['before_publish','before_unlink','before_unlink']
    result={'release':receipt,'first_thirteen':survey,'vacancy':vacancy,
            'pending':pending,'receipt_boundary':boundary,'interruption':faults}
    proposed=check('critic/proposal.py')
    assert proposed['offline_proposal'] and proposed['production_changes']==0
    assert len(proposed['recovered'])==3 and len(proposed['refused'])==4
    assert proposed['original_source']==faults['source']
    result['separate_proposal']=proposed
    return result

if __name__=='__main__':
    output=verify()
    data=(json.dumps(output,sort_keys=True,indent=2)+'\n').encode('ascii')
    path=ROOT/'Cases.json'
    if sys.argv[1:]==['--record']:
        with path.open('xb') as f:
            f.write(data)
    assert data==path.read_bytes()
    print(json.dumps(dict(owners_preserved=28,ownership_cases=28,interruption_cases=17,
                          receipt_mutations_rejected=8,changed_sources=14,
                          first_cycle=17738,approved=0,sha256=sha256(data).hexdigest())))
