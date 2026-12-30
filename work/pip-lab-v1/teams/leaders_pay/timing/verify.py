"""Use originally sealed hashes for two incorrect duplicate constants in journal.py."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check, pricing
from journal import HERE, LEAD, LAB, PINS, require, hash_file, SCHEDULE, export

if __name__ == '__main__':
    require(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and
            sys.dont_write_bytecode,'Python 3.12 -B -I -S')
    require(hash_file(HERE/'Seal.json')=='aaba6ec60a9d884adc72c0fb28d08561aeb75169938c537bfe28b702332d084b',
            'original seal')
    require(hash_file(HERE/'PricingSeal.json')=='e891d29e94fbba9d0a58357ef1e9cfde2696bbe6f549592d735240fea85d1d91',
            'supplement seal')
    require(hash_file(LEAD/'Seal.json')=='97c5d5d4f5435839da47eb1db6f7342f618d422b8d609813baabcfe90bc4e00e',
            'lead seal')
    fixed = json.loads((HERE/'Seal.json').read_bytes())
    source = json.loads((LEAD/'Seal.json').read_bytes())['files']
    correction = {}
    for f in [HERE/'Plan.md',SCHEDULE]:
        key = f.relative_to(LAB).as_posix()
        require(hash_file(f)==fixed[key], 'timing seal mismatch')
        if f == SCHEDULE:
            require(source[key]==fixed[key], 'schedule receipt mismatch')
        correction[key]=dict(previous=PINS[f],sealed=fixed[key])
        PINS[f]=fixed[key]
    export('Correction.json',dict(adapter=hash_file(HERE/'verify.py'),pins=correction))
    check.run()
    pricing.diagnose()
