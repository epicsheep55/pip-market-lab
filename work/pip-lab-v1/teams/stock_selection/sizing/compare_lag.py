"""Reconcile both independent implementations of prior-close order sizing."""
import json
import sys
from pathlib import Path
DIR = Path(__file__).resolve().parent
sys.path.insert(0,str(DIR))
from lag import inputs, LOCK
from compare import REVIEW, records
from study import sha, read, freeze, pack, require, PAIRS

def check():
    raw = read(DIR/'Evidence.json')
    receipt = json.loads(raw)
    require(sha(raw)=='f858af1eba71a6e0bcbd499f47be46c9158b87192acf86dbab21c652b2e914fe', 'sizing output')
    require(receipt['lock']==sha(read(LOCK)) and inputs()==json.loads(read(LOCK))['inputs'], 'input check')
    require(receipt['paths']==sha(read(DIR/'Paths.csv')), 'ledger check')
    other = REVIEW/'sizing'
    challenge = read(other/'Results.json')
    for file,digest in json.loads(challenge)['hashes'].items():
        require(sha(read((other/file).resolve()))==digest, 'review digest')
    allow = set(PAIRS) | {'equal','prior','spy','qqq'}
    def key(r):
        return r['key'],r['cost'],r['start'],r['months']
    left = {key(r):r for r in records('Paths',DIR) if r['key'] in allow}
    right = {key(r):r for r in records('Paths',other)}
    require(len(left)==len(right)==7424 and left.keys()==right.keys(), 'cases')
    errors = {k:max(abs(float(v[k])-float(right[i][k])) for i,v in left.items()) for k in ('cash','drawdown')}
    require(errors['cash']<1.e-5 and errors['drawdown']<1.e-8, 'comparison')
    result = dict(paired=len(left), errors=errors, lead=sha(raw), review=sha(challenge), check=sha(read(DIR/'compare_lag.py')))
    print(freeze(DIR/'Match.json',pack(result)), result)

if __name__ == '__main__':
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
            '3.12 -B -I -S')
    check()
