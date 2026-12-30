"""Seal first, then run with the seal digest. Existing evidence must be identical."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pool import RATES, START, require, account, passive, reprice
from study import (HERE, UNIVERSES, SCHEDULE, pinset, read, digest, ranking_module,
                   Hourly, prepare, bounds)
from controls import compare, ledger, opportunity
from tests import proofs

FILES = ['Plan.md','Schema.md','pool.py','study.py','tests.py','controls.py','run.py',
         'Preflight-1.txt','Preflight-2.txt']
FROZEN = {
    'Plan.md': '17c49f9ca83633bdc53f443bc34110895c229a683cb4ac5ca9ec99ac2498b71e',
    'Schema.md': 'b7c04743e831369c476647060e54f611002429f1b7203da7d42d0b11895e51cd',
    'critic/Critique.md': '7a180e0f94dd56c7c56621dbac9a350ca6ddf100248e2dd52f16355785cb2bd9',
    'critic/Proof-3.json': '63fac583d38c3c1e0de00ec1a6907bf407874e81a31057915b9d3a40d3c337a2',
    'review/Frozen.json': '63dc951ad3d30e3d74e4810154e0d113795b8ba092f1d0c18291a085e77af315'}


def encode(obj):
    return (json.dumps(obj, sort_keys=True, allow_nan=False, separators=(',',':'))+'\n').encode('ascii')


def save(name, obj, check=False):
    raw = encode(obj)
    target = HERE/name
    require(target.resolve() == target and target.parent == HERE and not target.is_symlink())
    if not check and not target.exists():
        with target.open('xb') as f:
            f.write(raw)
    require(read(target) == raw, name+' changed')
    return digest(raw)


def contract():
    require(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    hashes = {p: digest(read(HERE/p)) for p in FILES}
    for name, known in FROZEN.items():
        hashes[name] = digest(read(HERE/name, known))
    require(proofs() == json.loads(read(HERE/'Preflight-2.txt')), 'preflight repeat')
    return dict(files=hashes, sources=pinset(), after_scoring={'teams/week_reference/Screen.json': SCHEDULE},
                tests=46, python='3.12 -I -S -B', scope='PIP-189')


def run(pin, check=False):
    seal = json.loads(read(HERE/'Seal.json',pin))
    require(seal['method'] == contract(), 'seal mismatch')
    source_pins = seal['method']['sources']
    rules = ranking_module()
    signals, audit, observed, fixed, lots, diag = {}, {}, {}, {}, {}, {}
    for group in UNIVERSES:
        source = Hourly(group, source_pins)
        inputs, coverage = prepare(source, rules)
        for period, (a,b) in bounds(group).items():
            segment = group+'|'+period
            stream = signals[segment] = inputs[period]
            audit[segment] = coverage[period]
            for rate in RATES:
                sol, gaps = passive(source.bar, source.sol, a, b, rate)
                for policy in ('family','raw'):
                    name = segment+'|'+rate+'|'+policy
                    account_result, extra, prices = account(stream, source.bar, a, b, rate, policy, sol)
                    extra['sol_gaps'] = gaps
                    observed[name], diag[name] = account_result, extra
                    lots[name] = ledger(account_result, prices)
                    if rate == 'standard':
                        fixed[segment+'|'+policy] = reprice(account_result['positions'], prices)
        del source
    require(len(signals) == len(audit) == 4 and len(observed) == len(lots) == len(diag) == 16 and len(fixed) == 8)
    proof = {}
    for tag, results in [('Signals',signals),('Accounts',observed),('Fixed',fixed),('Coverage',audit),
                         ('Lots',lots),('Diagnostics',diag),('Checks',compare(observed,fixed,diag))]:
        filename = tag+'.json'
        proof[filename] = save(filename,results,check)
    # First use of the prior calendars. The write-once scoring outputs are already complete.
    proof['Overlap.json'] = save('Overlap.json', opportunity(signals,observed,lots,diag),check)
    receipt = dict(seal=pin, hashes=proof)
    print('Receipt.json',save('Receipt.json',receipt,check))
    print(json.dumps(proof, sort_keys=True))


if __name__ == '__main__':
    if sys.argv[1:] == ['seal']:
        method = contract()
        print('Seal.json',save('Seal.json',dict(method=method, utc=datetime.now(timezone.utc).isoformat())))
    else:
        require(len(sys.argv) == 3 and sys.argv[1] in ('score', 'check'), 'use seal, score SHA, or check SHA')
        run(sys.argv[2],sys.argv[1] == 'check')
