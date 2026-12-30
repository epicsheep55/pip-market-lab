"""Compare the prior public mock with the full pinned public decoder. Artificial receipts only."""
import json
from pathlib import Path
from hashlib import sha256
from runpy import run_path
import sys

ROOT = Path(__file__).resolve().parent
PINS = {
    'witness.py':'357596129afa5604c1393c9b35330bb85dbbe5d4f226260a97ba878b149c3f17',
    '../fixture.py':'e31c5b4a952da0fee20538d9a52b2341720a4a564aa652a38c8f230416ec4e10',
    '../Result.json':'fc9d1a87849c53dda1cee601174da0ec6afa853c180d92cbcc8fd3d2d7a17d8c',
    'stop_gap/first.py':'914f386916c415fb4a2ecc3d200644ba50c30feb1a2bcacba0cb12606bfff126',
    'stop_gap/check.py':'122bf3f11691a6b2b6e02c2bf34bb26872356075726b2949e751d4a7adcde380',
    'critic/contrast.py':'18273643d41082353309f8f372e2182d21d1ee46bf102b232ea531f15c484ede',
    'critic/check.py':'4a9b01cd304691be6da154813417ceee19a7a856e1de7c0f0c3115f4d8e35185',
    'critic/limits.py':'f0e7c261985cf119dc45de2cfc8c045dc60904a032e6243a866e66c2c48dfbfd',
    'stop_gap/point.py':'8cc313b50f3253b772849276077e8692310546733a512ae60a6c70694a8e16bb'
}


def deny_io(event,args):
    if event.startswith(('socket.','subprocess.')) or event in {'os.system','os.spawn','os.exec'}:
        raise PermissionError('local fixture only')


def compare(public):
    old = run_path(str(ROOT / '../fixture.py'))['run']
    terms = json.loads((ROOT/'../Result.json').read_bytes())['examples']['pair']
    base = public()
    assert base['observed_inputs'] == terms['observed_inputs']
    assert base['sent'] == terms['sent'] and base['finished']==terms['finished']
    assert base['decoded'] == [[terms[x]['expected'],terms[x]['minimum']] for x in ('entry','exit')]
    def outer(side,body,*_):
        if side == 'entry':
            body['outAmount'] = body['routePlan'][0]['swapInfo']['outAmount'] = '499999'
    original = old(edit=outer)
    held = public(edit=outer)
    assert original['full'] and original['entry']['minimum'] == 496250
    assert original['observed_inputs'] == [500000,496250]
    assert not held['full'] and held['observed_inputs'] == [500000]
    assert held['checks'] == ['entry'] and not held['decoded']
    assert held['paired_raw'] == [None,None,None]
    assert held['reason'] == 'entry unsupported or inconsistent route preview'
    return dict(outer_nominal=499999,unchanged_minimum=496250,
                old_stub_full=original['full'],unchanged_inner_full=held['full'],
                decoder_refusal=held['reason'],calls_to_inert_fixture=len(held['sent']))


def check():
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise RuntimeError('isolated Python 3.12 required')
    sys.addaudithook(deny_io)
    import solders
    assert solders.__version__ == '0.29.0'
    for name,expected in PINS.items():
        assert sha256((ROOT/name).read_bytes()).hexdigest() == expected, name
    module = run_path(str(ROOT/'witness.py'))
    run = module['run']
    checks = {}
    for name in ('stop_gap/first','critic/contrast','stop_gap/check','critic/check','stop_gap/point','critic/limits'):
        test = run_path(str(ROOT/(name+'.py')))['check']
        checks[name] = test() if name.endswith(('first','contrast')) else test(run)
    good = {k:run(program=k) for k in ('legacy','new')}
    assert good['legacy']==good['new'] and good['legacy']['full']
    assert good['new']['paired_raw']==[500000,496250,492529]
    assert not checks['critic/contrast']['old_stub_reads_inner']
    assert checks['critic/limits']['entry_minimum']==checks['stop_gap/first']['nominal_minimum'][0][1]
    return dict(synthetic=True,authority=False,network_calls=0,transactions=0,decoding_stub=False,
                transport='inert',dependency='solders==0.29.0',programs=good,
                contrast=compare(run), independent=checks)


if __name__=='__main__':
    print(json.dumps(check(),sort_keys=True))
