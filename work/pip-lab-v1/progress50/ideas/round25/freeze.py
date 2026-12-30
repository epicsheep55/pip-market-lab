"""Pin the sole spending rule, its catalog references and the reused ledgers."""
from pathlib import Path
from hashlib import sha256
import json
import csv
import sys
from datetime import datetime, timedelta

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
SOURCE = LAB / 'source'
PIN = {
    'ideas/round25/Plan.md': '7027ae8cd9cdec1c8c1cd4434449473190423bcfcbbab574ae97430f125fb1ca',
    'lookup/Catalog.json': 'f0c4148b67071fc6071a84005b928ca8712c8c1a4494b09f5c6d4ff68854c044',
    'lookup/Linked.json': '592d09a88f0abf526bb70f31b59250bada87532ea6c62853e6fe2903a922e2a4',
    'source/Agreement.json': 'a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3',
    'source/Receipt.json': '74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9',
    'source/Cost-inputs.json': '5f88e41b15d5321b4c6a43a018d9d8ce05b6acef86850dfb3ab9340afa9ecf01',
    'source/Choices.json': 'ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c',
}


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(name, payload, create):
    path = HERE / name
    if create and not path.exists():
        with path.open('xb') as f:
            f.write(payload)
    assert path.read_bytes() == payload, name
    return sha(path)


def pack(record):
    return (json.dumps(record, sort_keys=True, indent=2) + '\n').encode()


def freeze(create=False):
    if not __debug__ or not sys.dont_write_bytecode or sys.version_info[:2] != (3,12):
        raise SystemExit('Requires Python 3.12 -B -I -S')
    inputs = dict(PIN)
    def load(name):
        return json.loads((SOURCE / name).read_bytes())
    assert load('Agreement.json')['primary'] == inputs['source/Receipt.json']
    receipt = load('Receipt.json')
    assert receipt['inputs'] == inputs['source/Cost-inputs.json']
    for filename, digest in load('Cost-inputs.json').items():
        assert inputs.setdefault(filename, digest) == digest
    for parent in (receipt, load('Choices.json')):
        for name, digest in parent['files'].items():
            inputs['source/' + name] = digest
    for name, digest in inputs.items():
        assert sha(LAB / name) == digest, name
    elections = read(SOURCE / 'Picks.csv')
    start = datetime(2025,8,1)
    restart = datetime(2026,8,1)
    end = datetime(2026,12,1)
    assert len(elections) == (end-start).days * 4 == 1948
    assert (end-restart).days * 4 == 488
    names = {'', 'BNB', 'BTC', 'ETH', 'SOL', 'TAO', 'XRP', 'ZEC'}
    for i, item in enumerate(elections):
        assert item['decision'] == (start + timedelta(hours=6*i)).strftime('%Y-%m-%dT%H:00Z')
        assert {item['kucoin'],item['binance']} <= names
    proposal = dict(feeds=['kucoin','binance'], clocks={'full':1948,'restart':488},
                    micro=[0,200], purchase_debit_max='0.62', principal_min='0.42',
                    elapsed_hours_strictly_less_than=168, exit='daily',
                    order=['blank','busy','late','budget','close','open','bought'],
                    script=sha(HERE/'freeze.py'), inputs=inputs)
    return save('Freeze.json', pack(proposal), create)


if __name__ == '__main__':
    assert sys.argv[1:] in ([], ['create'])
    print(freeze(bool(sys.argv[1:])))
