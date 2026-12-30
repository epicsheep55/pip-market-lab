"""Read-only, isolated verification of the sealed twelve-screen diagnostic."""
import json
import runpy
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
PINS={
    'band.py':'d330da8a8987ddba9b2a13cc00c3262d8cdbe8990d3adc71f33813673c89f951',
    '../dataset/Receipt.json':'3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f',
    'checks.py':'68aa28f11516529e931567a2f6f43a16fa26da38e773034b310d2b54bf4c72da',
    'Checks.json':'82a583d76eb5fa5a1cffdb53f330067c131528f847af451f5c3b2554f955a690',
    'residual/screens.py':'c364e687688e3f9afc1e7287a4937be346f63b01d556f46b98b97cc94c7f80b4',
    'residual/Screens.json':'95289b535d053dd5458206fed6191f5fdb0ba0e66e3a812ccebb406a08850239',
    'critic/coincidence.py':'9fa36d5beaaf8d0265a14956d3d8d22e8cbf1bf2409486a064c266b05ec8596c',
    'critic/Coincidence.json':'3dd2610c588d3a9d6b9cfb64848a478ffb29e956728cb7f41f01f1cc3fa48256',
}


def read(path):
    return json.loads((HERE/path).read_bytes())


def load(path):
    return runpy.run_path(str(HERE/path))


def result():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    for name,digest in PINS.items():
        assert sha256((HERE/name).read_bytes()).hexdigest()==digest,name
    assert load('checks.py')['checks']()==read('Checks.json')
    independent=load('residual/screens.py')['bound_receipt']()
    assert independent==read('residual/Screens.json')
    challenge=load('critic/coincidence.py')['verify']()
    packet=read('../dataset/Receipt.json')
    interval=load('interval.py')
    base=HERE.parents[1]/'operator'
    labels=Counter()
    receipts=[]
    for cycle in packet['cycles']:
        name=f'screens/{cycle}.json'
        raw=(base/name).read_bytes()
        assert sha256(raw).hexdigest()==packet['files'][name]
        receipt=json.loads(raw)
        assert sum(receipt['label_totals'].values())==receipt['counts']['candidates']
        assert receipt['label_totals'].get('entry_split_refused',0)==receipt['failed']
        labels.update(receipt['label_totals'])
        receipts.append(receipt)
    assert receipts[0]['at']==interval['FIRST']['published']
    parsed=interval['evaluate'](receipts)
    for row,values in zip(parsed.pop('rows'),independent['screens'],strict=True):
        assert [row[key] for key in independent['columns']]==values
    for key,total in parsed['screen_counts'].items():
        assert packet['totals'][key]==total
    assert parsed['entire_packet_upper']==independent['totals']['upper']
    return dict(packet=PINS['../dataset/Receipt.json'],summary=parsed,
                published_labels=dict(sorted(labels.items())),
                synthetic_join_tests=len(challenge['results']),
                hypothetical_return_band=load('band.py')['prove']())


def verify():
    evidence=result()
    assert evidence==read('Result.json')
    owners=read('Owners.json')
    assert [o['id'] for o in owners]==['ideas','residual','critic']
    assert all(set(o)=={'id','task','file'} and o['task'] and (HERE/o['file']).is_file()
               for o in owners)
    assert (HERE/'Review.md').is_file() and (HERE/'Handoffs.md').is_file()
    return evidence['summary']


if __name__=='__main__':
    print('Verified paper fee diagnostic',verify())
