"""PIP-200. Fixture and seal read only historical controls through July. Extension requires two pins."""
import json
import sys
from pathlib import Path
from datetime import datetime, UTC
sys.path.insert(0,str(Path(__file__).resolve().parent))
from local import HERE, read, check, sha, emit, july, historical, earlier_segment, endpoints, H, original_rules, extension
from schedule import run_clock, complete, describe
from money import all_cases
from verify import prove_old, independent
from tests2 import test

PRIOR = {
    'FixtureCalendar.json':'b4b54cf5a768c26baf929cd34059338551f5334039a59bfa7fb7ba4dcc59aa0f',
    'FixtureResults.json':'631dab25d2f07cc76b2941a31f59fbadbcf6b237a13b08b614b70e4254aea726'}
BIND = {
    'Plan.md':'888852d84e336076a61a7d627ca5c3a7b4c1e0f5e5155cc258beceb05d2e4d32',
    'Schema.md':'9ce6d8945306587667b22dd5536987c9e0338bdc452175b82e7a1641a200a822',
    'replay/Frozen.json':'1358aa3a4f790414dfe85b3b93ab3aff161f662cc0e0534ef9b51c6c1ffdab8b',
    'replay/Fixture.json':'d8e62f0d434007ea9520014ce13fb54190edf2a1091cd3518132f5f1bb839048',
    'critic/Proof.json':'39ee3a2cc13380f100fa7e1b3d5562876ace981029b8e9e7533e14c3b121106b'}


def fixture(verify=False):
    for file,h in BIND.items():
        read(HERE/file,h)
    pins=historical()
    _,source=july(pins)
    checks=test()
    a,b=endpoints('validation')
    market=earlier_segment(pins,a-168*H,b)
    calendar=run_clock(original_rules(pins),market,'validation')
    check(complete(calendar))
    results,details=all_cases(calendar,'validation')
    original=prove_old(calendar,results,pins)
    own={'FixtureCalendar.json':emit('FixtureCalendar.json',calendar,verify),
         'FixtureResults.json':emit('FixtureResults.json',results,verify)}
    agreement=independent(own,PRIOR)
    proof=dict(tests=checks,july=source,inputs=pins,checked=original,summary=describe(calendar),matched=agreement)
    return emit('Fixture.json',proof,verify)


def bound():
    hashes=BIND.copy()
    hashes.update({'replay/FixtureAgreement.json':'b3985fbe62b965d29d1b63228475a8e3f3e800ca78580a875f0647f7e376e276',
                   'replay/FixtureFindings.json':'d7ad851001411e4d6a10c94056d1a3955f34f4fd7b35198a18472eabfd42aed7',
                   'critic/Adverse.md':'9a2a8cc8771f770fae6daa9287fbd9f48a6eee29477cfcd97f172cef4cc45b04'})
    for file in ('schedule.py','local.py','money.py','run.py','verify.py','tests.py','tests2.py',
                 'Tests-1.log','Tests-2.log','critic/Critique.md','Prior-source-1.log'):
        hashes[file]=sha(read(HERE/file))
    for file,h in hashes.items():
        read(HERE/file,h)
    return dict(files=hashes,fixture=fixture(True),python='3.12 -I -S -B')


def score(seal,manifest,verify):
    frozen=json.loads(read(HERE/'Seal.json',seal))
    check(frozen['binding']==bound(),'changed seal')
    data=json.loads(read(HERE/'Fixture.json',frozen['binding']['fixture']))
    pins=data['inputs']
    warm,proof=july(pins)
    check(proof==data['july'],'warm-up mismatch')
    bars,available=extension(manifest,warm)
    calendar=run_clock(original_rules(pins),bars,'extension')
    clock=describe(calendar)
    check(clock['reviews']==488 and clock['admissible']==484 and clock['timed_capacity']==97)
    outputs={'Calendar.json':emit('Calendar.json',calendar,verify)}
    check(complete(calendar),'required prices unavailable')
    results,details=all_cases(calendar,'extension')
    outputs['Results.json']=emit('Results.json',results,verify)
    outputs['Diagnostics.json']=emit('Diagnostics.json',dict(clock=clock,**details),verify)
    receipt=emit('Receipt.json',dict(seal=seal,inputs=available,records=outputs),verify)
    print('Receipt.json',receipt)
    print(json.dumps(outputs,sort_keys=True))


if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    if sys.argv[1:]==['fixture']:
        print('Fixture.json',fixture())
    elif sys.argv[1:]==['seal']:
        binding=bound()
        print('Seal.json',emit('Seal.json',dict(binding=binding,utc=datetime.now(UTC).isoformat())))
    else:
        check(len(sys.argv)==4 and sys.argv[1] in ('score','repeat','match'), 'arguments')
        if sys.argv[1]=='match':
            lead=json.loads(read(HERE/'Receipt.json',sys.argv[2]))['records']
            other=json.loads(read(HERE/'replay'/'Receipt.json',sys.argv[3]))
            files=['Calendar.json','Results.json']
            peer={file:sha(read(HERE/'replay'/file)) for file in files}
            check(peer==other['sealed']['results'],'peer receipt')
            evidence=independent({key:lead[key] for key in files},peer)
            print('Match.json',emit('Match.json',dict(lead=sys.argv[2],peer=sys.argv[3],checked=evidence)))
        else:
            score(sys.argv[2],sys.argv[3],sys.argv[1]=='repeat')
