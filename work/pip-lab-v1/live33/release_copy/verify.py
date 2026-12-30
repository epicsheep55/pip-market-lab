"""Audit the initial release evidence only. Never import the installer or launch process."""
import ast,hashlib,json,runpy,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
OP=HERE.parent/'operator'
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify():
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert digest(HERE/'Original.json')=='6a52c18cf52d53502075968a3ca39a9af1532c129221394dd08c49ad6a3aefb8'
    assert digest(HERE/'Initial.json')=='af3810b57fe8b37dcac6c456da1e245c44c817309b41fb2b3db0f5139af98eab'
    proof=json.loads((HERE/'Original.json').read_bytes())
    scripts=json.loads((HERE/'Initial.json').read_bytes())
    checks=runpy.run_path(str(HERE/'handoff.py'))
    assert all(scripts[k]['original_sha256']==checks['PINS'][k] for k in scripts)
    same=all(digest(OP/k)==v['original_sha256'] for k,v in scripts.items())
    if same:
        assert runpy.run_path(str(HERE/'reference/verify.py'))['verify']()==proof['membership']
        assert checks['verify']()==proof['handoff']
    # Run the same static inspection on frozen text. The two scripts are parsed only.
    source=checks['read']
    def preserved(k):
        return scripts[k]['extract'].encode() if k in scripts else source(k)
    checks['verify'].__globals__['read']=preserved
    assert checks['verify']()==proof['handoff']
    assert proof['synthetic']['mixed_cases']==3 and len(proof['synthetic']['cases'])==7
    assert digest(HERE/'critic/copy-only.txt')==runpy.run_path(str(HERE/'critic/verify.py'))['PIN']
    return dict(initial_release='HOLD',full_source_pins_match=same,allowed=14,mixed=3,
                recorded_fault_suite=7,recovery_model_positions=14)
if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
