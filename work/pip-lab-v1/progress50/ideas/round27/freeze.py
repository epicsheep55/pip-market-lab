"""Validate a single shared schedule and pin reused history. No pricing calls."""
from collections import Counter
import csv
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
SOURCE = LAB/'source'
PINS = {
    'ideas/round27/Plan.md':'69bad9eae77526ef266ded0c32037eb6dea4811a880639b85babae975c0770ad',
    'ideas/round27/breadth/Choices.csv':'15464961a3d1f5ff270b3d7fb42ea82cba0cf61d4920fa33181bbc5b92d761b4',
    'ideas/round27/breadth/Receipt.json':'83e725cf67d9c47f1b218be917e62843c4dbcb96ddee1cecea65c76d742d6625',
    'ideas/round27/steady/Check.json':'d83ce06d7e3a82491a80a41b35286668f67f6dfc4a27eeb65c8f42d52950bc71',
    'ideas/round27/residual/Preflight.csv':'e44311e85a80e922a27ad6deaad4d040f6a5075c74f54ecdff149ac24f72a8ec',
    'ideas/round25/Freeze.json':'9b2ff20845193e0fbb29b409779136c4395d72d9430372c456851908b64f60de',
    'ideas/round25/Agreement.json':'06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9',
}


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f,strict=True))


def pack(data):
    return (json.dumps(data,sort_keys=True,indent=2)+'\n').encode()


def save(name,raw,create):
    path = HERE/name
    if create and not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    assert path.read_bytes()==raw,name
    return sha(path)


def calendar(both, original):
    valid = {'','BNB','BTC','ETH','SOL','TAO','XRP','ZEC'}
    assert len(both)==len(original)==1948
    for i,(r,old) in enumerate(zip(both,original,strict=True)):
        t = datetime(2025,8,1)+timedelta(hours=6*i)
        assert t.strftime('%Y-%m-%dT%H:00Z')==r['decision']==old['decision']
        k,b = r['kucoin'],r['binance']
        assert (k,b)==(old['kucoin'],old['binance']) and {k,b}<=valid
        reason = ('both_blank' if k==b=='' else 'agree' if k==b else 'conflict'
                  if k and b else 'only_kucoin' if k else 'only_binance')
        assert r['reason']==reason and r['consensus']==(k if reason=='agree' else '')
        if r['consensus']:
            assert t+timedelta(hours=25)<datetime(2026,12,1)


def freeze(create=False):
    if not __debug__ or not sys.dont_write_bytecode or sys.version_info[:2] != (3,12):
        raise SystemExit('Use Python 3.12 -B -I -S')
    inputs = PINS.copy()
    for name, digest in inputs.items():
        assert sha(LAB/name)==digest,name
    archive = HERE.parent/'round25'
    selections = json.loads((HERE/'breadth/Receipt.json').read_bytes())
    for section in [json.loads((archive/'Freeze.json').read_bytes())['inputs'],selections['inputs']]:
        for name,digest in section.items():
            assert inputs.setdefault(name,digest)==digest
    for name,digest in json.loads((archive/'Agreement.json').read_bytes())['files'].items():
        inputs['ideas/round25/'+name]=digest
    inputs['ideas/round27/breadth/choose.py']=selections['script_sha256']
    for name, digest in inputs.items():
        assert sha(LAB/name)==digest,name
    choices = read(HERE/'breadth/Choices.csv')
    calendar(choices, read(SOURCE/'Picks.csv'))
    for name,count in [('full',1948),('restart',488)]:
        assert Counter(x['reason'] for x in choices[-count:])==selections['checks'][name]['counts']
    former = json.loads((HERE/'steady/Check.json').read_bytes())['daily_records']
    assert len(former['source'])==16
    assert all(not x['exact'] and x['purchases_outside_agreement']>0
               for cases in former.values() for x in cases.values())
    stamp = dict(inputs=inputs, script=sha(HERE/'freeze.py'), clocks={'full':1948,'restart':488},
                 matched={'full':851,'restart':195}, feeds=['kucoin','binance'], micro=[0,200],
                 decision='equal nonempty plurality at same UTC hour', exit='daily',
                 choices=selections['calendar_sha256'], no_prior_equivalent=True)
    return save('Freeze.json',pack(stamp),create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(freeze(bool(sys.argv[1:])))
