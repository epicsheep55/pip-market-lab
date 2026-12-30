"""Closed synthetic PIP-467 fixtures. Does not import the scanner or access its state."""
from __future__ import annotations

from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
NOW = 1_800_000_000
ROLES = tuple(f'role{i}' for i in range(12))
BASE = 'f590fbdcf1001f6ebc6189f6d9af090e4a3c876b45bfc5646ef7235eb70fe1dd'
DEPS = 'e9bb43f55a984245ece46c97a721bb702e4286b82f8978aaa078bedd235cc9c9'


def check(condition, note):
    if not condition:
        raise ValueError(note)


def pinned(name, digest):
    source = HERE/name
    check(0 < source.stat().st_size < 120_000, 'source size')
    data = source.read_bytes()
    check(sha256(data).hexdigest() == digest, 'source changed: ' + name)
    return data.decode('utf-8')


def reader(source=None):
    # The original helper fragments have no top-level imports or state access.
    env = dict(AGENTS=ROLES, Decimal=Decimal)
    deps = pinned('Dependencies.txt', DEPS)
    baseline = pinned('overlap/original_health.txt', BASE)
    exec(compile(deps + '\n\n' + (source or baseline), '<pinned public functions>', 'exec'), env)
    return env


class Virtual:
    """All state operations terminate here. There is no corresponding disk path."""
    def __init__(self, name=''):
        self.name = name

    def __truediv__(self, name):
        check(name in {'status.json','guardian.json','supervisor.json','STOP','DISARM'}, 'unexpected name')
        return Virtual(name)

    def exists(self):
        return self.name == 'DISARM'


def scan(covered=False, reason='Quote skipped after a failed safety check', **changes):
    return dict(source='live', cycle=8, at=NOW-2, quote_coverage=covered,
                quote_status='Two-way quote checked' if covered else reason,
                reference_only=True, amount=.50) | changes


def status(scans, **changes):
    workers = {name: dict(state='ready', pid=100+i, heartbeat=NOW, started_at=NOW-300,
                          last_pid=100+i, last_at=NOW-2, last_vote='NO', ballots=2,
                          last_source='live') for i,name in enumerate(ROLES)}
    return dict(at=NOW-1, cycle=8, phase='watching', interval=30, mode='live', paper=False,
                pid=3, run_id='synthetic', workers=workers, feed_outages=0, risk_outage=False,
                fault_streak=0, scans=scans, sources={'Jupiter':'3/5 USD marks'}) | changes


def report(env, sample):
    records = {'status.json':sample,
               'guardian.json':dict(pid=1, supervisor_pid=2, guardian_id='test', state='running', at=NOW),
               'supervisor.json':dict(pid=2, worker_pid=3, guardian_pid=1, guardian_id='test',
                                    run_id='synthetic', state='running', at=NOW)}
    env['read'] = lambda virtual: records[virtual.name]
    return env['health'](Virtual(), now=NOW)


def age_example(env):
    # Entry age 55 and exit age 50 at review. A ten-second-old review is still recent.
    token = SimpleNamespace(quote_full=True, quote_status='verified', mint='fixture', pair='pool',
                            quote_mint_in_scope='fixture', quote_pool='pool', quote_at=NOW-65,
                            exit_quote_at=NOW-60, entry_quote_raw=500_000, tokens_quote_raw=100,
                            return_quote_raw=499_000, impact_pct=.2, quote_usdc_price=None)
    plan = SimpleNamespace(amount=.50)
    then = env['quote_problem'](token,plan,NOW-10)
    later = env['quote_problem'](token,plan,NOW)
    check(then == '' and later == 'Entry quote expired or missing', 'recheck the 60-second limit')
    return status([scan(not then, at=NOW-10)], at=NOW-9)


def cases(env):
    skipped = scan()
    complete = scan(True)
    refused = scan(False, 'entry no public Jupiter quote (HTTP 400)')
    timeout = scan(False, 'exit quote timed out')
    yield 'all_skipped', status([skipped]), '1110'
    yield 'deferred', status([scan(False, 'Quote deferred · at least three independent checks cannot pass')]), '1110'
    yield 'entry_refused', status([refused]), '1110'
    yield 'exit_timed_out', status([timeout]), '1110'
    yield 'reference_covered', status([complete]), '1111'
    yield 'coverage_with_risk_outage', status([complete], risk_outage=True), '0011'
    yield 'twelve_voters_risk_outage', status([skipped], risk_outage=True), '0010'
    yield 'worker_fault', status([skipped], fault_streak=1), '0010'
    yield 'no_candidates', status([], feed_outages=1, sources={'Jupiter':'waiting for candidates'}), '0000'
    yield 'marks_unavailable', status([complete], sources={'Jupiter':'0/5 USD marks'}), '1101'
    yield 'one_success_one_failure', status([complete,timeout]), '1111'
    yield 'expired_legs_recent_review', age_example(env), '1111'
    yield 'old_review_recent_status', status([scan(True,at=NOW-61)],at=NOW-60), '1110'
    yield 'status_too_old', status([scan(True,at=NOW-137)],at=NOW-136), '0000'
    yield 'wrong_run', status([complete],run_id='other'), '0000'
    replaced = status([complete])
    replaced['workers'][ROLES[0]]['pid'] = 500
    yield 'new_voter_without_ballot', replaced, '1011'
    # Defensive fixtures, not assertions that normal scanner publication produces such states.
    yield 'mock_in_outage', status([scan(True,source='mock')], feed_outages=1, sources={}), '0001'
    yield 'older_cycle_and_refusal', status([scan(True,cycle=7),refused]), '1111'
    yield 'unrelated_provider_label', status([refused], sources={'Jupiter':'3/5 USD marks · two-way quote'}), '1111'
    yield 'legacy_older_label', status([scan(False,at=NOW-100)],at=NOW-99,
                                      sources={'Jupiter':'1/5 USD marks · two-way quote'}), '1111'
    yield 'invalid_only_row', status([None]), '1110'


def compute():
    env = reader()
    keys = ('recent_market_batch','healthy','jupiter_recent_prices','jupiter_recent_quotes')
    result = {}
    for case, sample, expected in cases(env):
        output = report(env,sample)
        public = {key:output[key] for key in keys}
        check(all(type(v) is bool for v in public.values()), 'expected booleans')
        check(''.join(str(int(v)) for v in public.values())==expected,case)
        public['workers_with_recent_ballots'] = output['workers_with_recent_ballots']
        result[case] = public
    return dict(task='PIP-467', source='pre-change health helper snapshot',
                input='synthetic only', fresh_sales=0, cases=result)


def verify():
    observed = compute()
    check(observed==json.loads((HERE/'Baseline.json').read_bytes()),'baseline matrix mismatch')
    return len(observed['cases'])


if __name__ == '__main__':
    print('Baseline synthetic states checked:',verify())
