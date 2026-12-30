"""Compare the pinned synthetic PIP-83 fixture to an explicitly named staged source copy."""
from pathlib import Path
from copy import deepcopy
import argparse
import hashlib
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
RECEIPT='d3a95147fae8286c04cf3050afec58291101efae668534b71ea623dc51bc3eb9'
DIFFS={'jupiter_plus_primary','flow_plus_primary','jupiter_flow_primary_and_crowded_anchor',
       'jupiter_plus_expiring_primary'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(read):
    tool=runpy.run_path(str(HERE/'check.py'))
    make=tool['definitions']
    make.__globals__['__name__']=__name__
    make.__globals__['raw']=read
    e=make()
    return {label:tool[fn](e) for label,fn in [
        ('clock','parser'),('capacity','budget'),('pool_selection','prices'),
        ('independent_sources','overlap'),('watch','retention')]}


def expected(base,mode):
    target=deepcopy(base)
    if mode in ('clock','both'):
        target['clock']=dict(age_599_999_accepted=False,creation_after_migration_1ms_accepted=False,
            exact_7d_fractional_accepted=True,early_accepted_of_999=0,reversed_accepted_of_999=0)
    if mode in ('sources','both'):
        for case in DIFFS:
            target['independent_sources'][case]=dict(priced=1,forwarded=1,watched=1)
    return target


def differences(a,b):
    return [f'{section}.{case}' for section in a for case in a[section]
            if a[section][case]!=b[section][case]]


def main():
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    args=argparse.ArgumentParser()
    args.add_argument('scratch',type=Path,nargs='?',default=LAB/'sol_notice/v5/scratch')
    args.add_argument('--expect',choices=['unchanged','clock','sources','both'],default='unchanged')
    opt=args.parse_args()
    source=opt.scratch.absolute()
    assert source.name=='scratch' and source.is_relative_to(LAB) and source==source.resolve()
    proof=(HERE/'Evidence.json').read_bytes()
    assert digest(proof)==RECEIPT
    evidence=json.loads(proof)
    copy=(HERE/'Before.json').read_bytes()
    assert digest(copy)==evidence['before_sha256']
    assert digest((HERE/'check.py').read_bytes())==evidence['checker_sha256']
    before_code=json.loads(copy)
    before=run(lambda name:before_code[name].encode())
    assert all(evidence[k]==v for k,v in before.items())
    # Negative control, never allow a stale hit in an otherwise successful candidate.
    rejection=expected(before,'both')
    changed=deepcopy(rejection)
    changed['independent_sources']['expired_jupiter_plus_primary']['forwarded']=1
    assert differences(rejection,changed)==['independent_sources.expired_jupiter_plus_primary']
    inputs={}
    def staged(name):
        assert name in before_code
        path=source/name
        assert path==path.resolve() and path.is_file() and path.stat().st_size<256_000
        data=path.read_bytes()
        inputs[name]=digest(data)
        return data
    after=run(staged)
    assert set(inputs)==set(before_code)
    mismatch=differences(expected(before,opt.expect),after)
    print(json.dumps(dict(baseline_sha256=RECEIPT,expect=opt.expect,
        selected_file_hashes=inputs,changed=sorted(differences(before,after)),
        unexpected=sorted(mismatch),result='FAIL' if mismatch else 'PASS'),indent=2,sort_keys=True))
    return int(bool(mismatch))


if __name__=='__main__':sys.exit(main())
