"""Read the previously verified PIP-177 code in place. No prior artifact is written."""
from pathlib import Path
from hashlib import sha256
from datetime import UTC, datetime
import json
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
OLD = LAB/'teams/creative_pools/verify'
SHIFT = 23*60


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def archive():
    hashes = read(OLD/'ReviewReceipt.json')['hashes']
    for filename, checksum in hashes.items():
        file = OLD/filename
        assert file.resolve().parent==OLD
        assert sha(file)==checksum
    return sha(OLD/'ReviewReceipt.json')


def save(name,data):
    path = HERE/name
    assert path.resolve().parent == HERE
    encoded = (json.dumps(data,sort_keys=True,allow_nan=False,indent=2)+'\n').encode('ascii')
    if not path.exists():
        with path.open('xb') as stream:
            stream.write(encoded)
    assert path.read_bytes()==encoded


assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode
assert sys.flags.isolated and sys.flags.no_site
PRIOR = archive()
sys.path.insert(0,str(OLD))
import independent as m
from supplement import reverse
from source import public_reader, EARLY


def inputs():
    assert archive()==PRIOR
    assert m.inventory()==read(OLD/'Before.json')['sources']
    original = read(OLD/'Comparison.json')['lead']
    assert all(sha(OLD.parent/k)==v for k,v in original.items())
    for k,v in read(OLD.parent/'Seal.json')['manifest']['files'].items():
        assert sha(OLD.parent/k)==v
    for k,v in read(OLD.parent/'Supplement_seal.json')['manifest']['frozen'].items():
        assert sha(OLD.parent/k)==v
    assert sha(HERE.parent/'Plan.md')==FINGERPRINT
    return dict(plan=FINGERPRINT,prior=PRIOR,original=original,code={k:sha(HERE/k) for k in (
        'frozen.py','replay_later.py','membership.py','synthetic.py')})


def seal():
    data = inputs()
    if not (HERE/'Before.json').exists():
        save('Before.json',dict(utc=datetime.now(UTC).isoformat(),python=sys.version.split()[0],sources=data))
    assert read(HERE/'Before.json')['sources']==data


def checked():
    assert inputs()==read(HERE/'Before.json')['sources']
    return sha(HERE/'Before.json')


def run(function):
    try:
        function()
    except Exception as exc:
        print('Stopped',type(exc).__name__)
        frame = exc.__traceback__
        while frame:
            print(Path(frame.tb_frame.f_code.co_filename).name,frame.tb_lineno)
            frame = frame.tb_next
        sys.exit(1)


FINGERPRINT = '13a45beca3fdf57e208e0f0696798fa0e2a21dab66a9338a27f120f0d5e8ee6a'
if __name__=='__main__':
    run(seal)
