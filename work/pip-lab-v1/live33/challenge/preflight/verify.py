"""PIP-470 read-only synthetic preflight, run from the lab root with Python 3.12 -B -I -S."""
from pathlib import Path
from hashlib import sha256
import json,re,runpy,sys

HERE=Path(__file__).resolve().parent
LOCK='b7abd26e58cdfa0a1d97a405e3abc670cc1db7c0a601f8b20ff97f0d37ffae33'

def proof():
    blob=(HERE/'Release.json').read_bytes()
    assert sha256(blob).hexdigest()==LOCK
    files=json.loads(blob)
    for name,pin in files.items():
        p=HERE/name
        assert p==p.resolve() and p.is_relative_to(HERE)
        assert sha256(p.read_bytes()).hexdigest()==pin,name
        if p.suffix=='.md':
            for link in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
                dest=(p.parent/link).resolve()
                assert dest.is_relative_to(HERE.parents[2]) and dest.is_file(),link
    owners=json.loads((HERE/'Owners.json').read_bytes())
    assert {o['id'] for o in owners}=={'challenge','reference','critic'}
    assert len(owners)==len({o['file'] for o in owners})==len({o['task'] for o in owners})==3
    assert all(o['file'] in files for o in owners)

def checker(path):
    return runpy.run_path(str(HERE/path))['verify']

def verify():
    if not (__debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
            and sys.version_info[:2]==(3,12)):
        raise RuntimeError('Run Python 3.12 -B -I -S without optimization')
    proof()
    receipt=json.loads((HERE/'Witness.json').read_bytes())
    maximum=checker('reference/bounds.py')()['maximum']
    assert [maximum[h]['joint_max'] for h in ['24','72']]==[291,112]
    assert maximum['24']['per_block']==receipt['joint_counts']
    assert maximum['24']['arm_sale_row_ceiling']==receipt['arm_sales']==1164
    minimal=checker('reference/minimal.py')()['tests']
    assert minimal['last_refusal']['after']['joint_counts']==[25,25,25,24]
    assert minimal['fourth_refusal']['after']['final_sold_per_arm']==[27]*4
    clocks=checker('reference/clock_cases.py')()
    assert len(clocks['valid_accepted'])==13 and len(clocks['invalid_rejected'])==21
    attempts=checker('critic/attack.py')()['cases']
    assert attempts['intact']['first_protected']=='-0.0770634'
    assert all(attempts[k]['first_protected']=='0.1073736' for k in ('omit_all_four','erase_two_fills'))
    corrected=checker('critic/wrapper.py')()
    assert corrected['original_verified'] and corrected['false_passes_blocked']==2
    assert corrected['wrapper']==receipt['pins']['validated.py']
    # Reuse the exact venue perturbations, substituting only the isolated driver's path and pin.
    fn=checker('critic/prefix.py')
    before=fn()
    assert before['synthetic_prefixes']==17 and before['driver']==receipt['pins']['challenger.py']
    fn.__globals__.update(DRIVER=HERE.parents[1]/'ideas/next/validated.py',PIN=corrected['wrapper'])
    assert fn()==dict(before,driver=corrected['wrapper'])
    assert checker('witness.py')()==receipt
    return dict(joint=receipt['joint_counts'],arm_sales=receipt['arm_sales'],decisions=receipt['pre_entry_observations'],
                regimes=['original','corrected'],causal_prefixes_per_driver=before['synthetic_prefixes'],
                blocked_false_passes=corrected['false_passes_blocked'],fresh_sales=receipt['fresh_sales'],
                status=receipt['status'])

if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
