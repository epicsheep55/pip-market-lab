"""Proposal seal, replay, and field-level cross-check. Python 3.12 -B -I -S."""
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
import unittest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from reconstruct import *
import cases

FILES = ['Scope.md','days.py','reconstruct.py','cases.py','verify.py','../Plan.md']
CONFIRM = ROOT / 'Before.json'
SCAN = ('ticker','close','return_21_pct','return_63_pct','return_252_pct',
        'drawdown_252_pct','sma_200','above_sma_200','excess_63_pp')
MONTH = ('strategy','cost','period','signal_date','start','end','active','close',
         'units','net','cash','value','fees','sold','realized')


def lock():
    return {k:digest((ROOT / k).read_bytes()) for k in FILES}


def test():
    suite = unittest.defaultTestLoader.loadTestsFromModule(cases)
    trial = unittest.TestResult()
    suite.run(trial)
    need(trial.wasSuccessful() and trial.testsRun == 10 and not trial.skipped, 'synthetic failure')
    return trial.testsRun


def preflight():
    need(not CONFIRM.exists(), 'method already saved')
    n = test()
    saved = {'plan':'PIP-233','seals': lock(),
             'utc':datetime.now(tz=timezone.utc).isoformat(timespec='seconds'),
             'synthetic_cases': n}
    print('preflight',save(CONFIRM,encode(saved)))


def audit(pin):
    b = CONFIRM.read_bytes()
    doc = json.loads(b)
    need(digest(b) == pin and doc['seals'] == lock(), 'scope drift')
    need(test() == doc['synthetic_cases'], 'test drift')


def basename(s):
    need(bool(re.fullmatch('[A-Za-z][A-Za-z0-9_-]*',s)),'label')
    return ROOT / (s+'.json')


def open_doc(path, pin):
    f = Path(path).absolute()
    need(f.resolve() == f and f.is_relative_to(ROOT.parent) and f.suffix == '.json', 'input')
    b = f.read_bytes()
    need(digest(b) == pin, 'input pin')
    def unique(entries):
        value = dict(entries)
        need(len(value) == len(entries), 'duplicate JSON keys')
        return value
    return json.loads(b, object_pairs_hook=unique, parse_float=D)


def check(expected, observed, fields, key):
    def join(a):
        out = {}
        for row in a:
            idx = tuple(row[k] for k in key)
            need(idx not in out,'duplicate row')
            out[idx] = row
        return out
    a, b = map(join, (expected, observed))
    need(a.keys() == b.keys(), 'row keys differ')
    exact, near = Counter(), Counter()
    maxerr = D(0)
    for k, e in a.items():
        for field in fields:
            target, got = e[field], b[k][field]
            if field not in ('ticker','strategy','cost','period','signal_date','start','end') and \
                    target is not None and type(target) is not bool:
                need(type(got) in (int,D,str), f'bad number {k} {field}')
                delta = abs(D(target) - D(got))
                need(delta <= D('0.000000000001'), f'mismatch {k} {field} {delta}')
                maxerr = max(delta,maxerr)
                (near if delta else exact)[field] += 1
            else:
                need(type(target) is type(got) and target == got, f'mismatch {k} {field}')
                exact[field] += 1
    return dict(rows=len(a), fields=len(fields), exact=dict(exact), difference_at_most_1e_12=dict(near),
                maximum_absolute_error=str(maxerr), checked=sum(exact.values())+sum(near.values()))


def compare(snapshot, repin, scan, spin, trial, tpin, name):
    own = open_doc(str(basename(snapshot)),repin)
    primary = open_doc(scan,spin)
    test_result = open_doc(trial,tpin)
    report = dict(review_sha256=repin, scan_sha256=spin, study_sha256=tpin,
                  prices_sha256=own['source'], as_of=own['as_of'], disagreements=0,
                  scan=check(own['instruments'], primary['instruments'], SCAN, ('ticker',)),
                  months=check(own['months'], test_result['months'], MONTH, ('strategy','cost','period')))
    print('verified',save(basename(name),encode(report)),report['scan']['checked'],report['months']['checked'])


def replay(pin, name, csvpath, sourcepin, cutoff):
    doc = official(csvpath, sourcepin, cutoff)
    doc['preflight'] = pin
    print('reference', save(basename(name),encode(doc)), len(doc['months']),
          len(doc['instruments']), len(doc['intervals']))


def main():
    need(__debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
         and sys.flags.isolated and sys.flags.no_site, 'requires CPython 3.12 -B -I -S')
    cmd, *args = sys.argv[1:]
    if cmd == 'preflight':
        need(not args,'usage')
        preflight()
        return
    pin, *parts = args
    audit(pin)
    if cmd == 'replay':
        replay(pin,*parts)
    elif cmd == 'compare':
        compare(*parts)
    else:
        raise ValueError('unknown command')


if __name__ == '__main__':
    main()
