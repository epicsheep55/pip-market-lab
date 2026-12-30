"""Read-only verification of PIP-438. Python 3.12 -B -I -S, standard library only."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json,sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PLAN = '66a7d7630a7e1e56eaa7cb7500a4fd0eab90acc327266d977b12eaf5f484f64a'


def sha(data):
    return sha256(data).hexdigest()


def pack(value):
    return (json.dumps(value,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('ascii')


def freeze():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S with no arguments')
    owners = json.loads((HERE/'Owners.json').read_bytes())
    assert len(owners)==len({r['id'] for r in owners})==len({r['file'] for r in owners})==10
    names = ['Plan.md','Owners.json','Failure.md','frontier-first.txt',
             'distance/adversary-first.txt','verify.py']+[r['file'] for r in owners]
    hashes = {k:sha((HERE/k).read_bytes()) for k in names}
    assert hashes['Plan.md']==PLAN
    assert hashes['frontier.py']==hashes['frontier-first.txt']
    assert hashes['distance/adversary-first.txt']=='09136b314e11629eea110b3794010d07357f6f6fa443a2016993c10b017702fc'
    modules = {r['id']:run_path(str(HERE/r['file'])) for r in owners}
    old = run_path(str(HERE/'distance/adversary-first.txt'))
    try:
        old['tests'](modules['costs']['guard'])
    except AssertionError as e:
        assert e.args==([('bad bridge','accepted')],)
    else:
        raise AssertionError('Preserved disagreement disappeared')
    tests = {k:m['tests'](modules['costs']['guard']) if k=='distance' else m['tests']()
             for k,m in modules.items() if k!='costs'}
    assert all(type(n) is int and n>0 for n in tests.values())
    identity = modules['impulse']['load'](LAB)
    seal = dict(task='PIP-438',files=hashes,synthetic_checks=tests,identity=identity,
                archived_inputs=modules['impulse']['PINS'])
    return pack(seal),modules


def build():
    seal,mods = freeze()
    assert seal==(HERE/'Frozen.json').read_bytes()
    rows = mods['costs']['calculate'](LAB,mods)
    preserved = pack(rows)
    independent = mods['critic']['check'](LAB,rows)
    assert preserved==pack(rows)
    assert independent==dict(cases=18,fields=270,paired_controls=6)
    assert all((r['both']>=0)==(r['required'] is not None) for r in rows)
    # Count repeated assumptions separately from economically distinct conditions.
    def total(scope):
        passing = [r for r in scope if r['required'] is not None]
        return dict(cases=len(scope),cap_fits=sum(r['debit_room_lamports']>=0 for r in scope),
                    can_open=len(passing),impossible=len(scope)-len(passing),
                    at_min_zero_each=sum(r['at_min_both']==0 for r in passing),
                    distinct_principals=len({r['principal'] for r in scope}))
    controls = [r for r in rows if r['bridge']!='present']
    assert len(controls)==12
    nominal = {str(k):[mods['breadth']['tier'](k,t) for t in mods['costs']['TIERS']]
               for k in (800,828)}
    result = dict(task='PIP-438',freeze_sha256=sha(seal),capital_cents=800,
                  principal_floor_cents=40,cap_cents=80,nominal_cents=nominal,
                  fee_lamports_per_leg=50000,assumed_extra=0,
                  fresh_pairs=0,verified_trades=0,live_authority=False,observed_fees=False,
                  independent=independent,scenarios=total(rows),distinct_controls=total(controls),
                  meanings=dict(bridge='absent = confirmed unnecessary, present = proven reusable, new = new deposit',
                     reserve='lamports used only for sizing',deposit='new locked lamports at purchase',
                     principal='whole micro-USDC as in the original $8 calculation',
                     strict_min='first principal clearing best opening mark alone, whole micro-USDC',
                     minimum='higher of strict_min and 40-cent floor, whole micro-USDC',
                     maximum='largest cash-compatible amount at actual modeled deposit, no resized fill',
                     short_units='micro-USDC below minimum, otherwise zero',
                     spare_units='micro-USDC below mathematical cash limit, no resizing',
                     fees='entry, sale and both are signed extra lamports per affected leg considering cash and best opening only',
                     at_min='same fee tests plus both gates at exact minimum gross proceeds, null if impossible',
                     proceeds='need95, opening, required, recover_locked and recover_released are gross whole micro-USDC',
                     required='first gross satisfying both tests, null when even the best mark fails',
                     recovery='locked until documented, released assumes full return at unchanged rates without other costs'),
                  rows=rows)
    return pack(result)


def release(out):
    return pack(dict(task='PIP-438',files={n:sha((HERE/n).read_bytes()) for n in
                     ['Frozen.json','Owners.json','Review.md']},result_sha256=sha(out)))


if __name__=='__main__':
    data = build()
    assert data==(HERE/'Result.json').read_bytes()
    receipt = release(data)
    assert receipt==(HERE/'Release.json').read_bytes()
    print('PIP-438 verified',json.loads(data)['distinct_controls'],json.loads(data)['independent'])
    print('Synthetic checks',sum(json.loads((HERE/'Frozen.json').read_bytes())['synthetic_checks'].values()))
    print('Release SHA-256',sha(receipt))
