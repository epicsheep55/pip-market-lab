"""Separate restart checks for the staged reader and proposed display-only guards."""
from __future__ import annotations
import ast
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
BASE = runpy.run_path(str(HERE.parent/'integrated.py'))
CRITIC = runpy.run_path(str(HERE/'critic/check.py'))
M, CHECK, NOW = BASE['M'], BASE['CHECK'], BASE['NOW']
HASH = 'd63f2c29c108fd6d3cfb2343d9e1223128ece78a7f0092afc4f9beb99b9b6c10'


def amended(env):
    src = M['pinned']('disconnect/proposal/core/health.py',HASH)
    wanted = {'health','_quote_state','_review_with_current_workers'}
    nodes = [f for f in ast.parse(src).body if isinstance(f,ast.FunctionDef) and f.name in wanted]
    CHECK(len(nodes)==3, 'candidate definitions')
    exec(compile(ast.Module(body=nodes,type_ignores=[]), '<proposed guards>', 'exec'),env)
    return env


def extras():
    def startup(age,phase):
        return M['status']([],at=NOW-age,cycle=41,phase=phase,sources={},reserved_cycle=42)
    for name, age, phase, previous in (
        ('replacement_starting',25,'starting','pending'),
        ('replacement_scanning',30,'scanning','legacy_unverified'),
        ('inherited_old_time',150,'scanning','stale')):
        yield name, startup(age,phase), previous, 'pending', False
    data = startup(1,'watching')
    data.pop('reserved_cycle')
    data.update(cycle=42,feed_outages=1,quote_monitor=dict(
        cycle=42,at=NOW-1,skipped=0,requested=0,complete=0,failed=0,fresh_until=0))
    yield 'empty_published', data, 'no_candidates','no_candidates',False
    for age in (20,48,48.125):
        # First leg was 12 seconds old at publication. Reserved work cannot extend it.
        at = NOW-age
        row = M['scan'](True,cycle=40,at=at-2,quote_at=at-12,exit_quote_at=at-8)
        current = M['status']([row],at=at,cycle=40,phase='scanning',reserved_cycle=41,
                              scan_started_at=NOW-1,progress_at=NOW,quote_monitor=dict(
                                  cycle=40,at=at,skipped=0,requested=1,failed=0,complete=1,
                                  fresh_until=at+48))
        state = 'recent' if age<=48 else 'expired'
        yield f'reserved_age_{age}',current,state,state,age<=48


def compare():
    CHECK(sys.version_info[:2]==(3,12) and __debug__, 'Python 3.12 required')
    CHECK(CRITIC['verify']()==22,'independent handoffs')
    old = CRITIC['compute']()
    candidate = amended(CRITIC['reader']())
    output = {}
    changes = []
    for name,records,initial in CRITIC['samples']():
        candidate['read'] = lambda p:records[p.name.removesuffix('.json')]
        h = candidate['health'](M['Virtual'](), NOW)
        b = candidate['ballots'](M['Virtual'](), NOW)
        flags = ''.join(str(int(h[k])) for k in
                        ('connected','recent_market_batch','healthy','jupiter_recent_quotes'))+str(int(b['current']))
        if flags!=initial:
            changes.append(name)
        CHECK(flags[:2]+flags[3:]==initial[:2]+initial[3:] and
              h['healthy'] is old[name]['generation_matched_health'],name)
        output[name]=dict(initial=initial, proposed=flags, quote=h['jupiter_quote_state'])
    CHECK(set(changes)=={'new_pid_first_return','reused_pid_first_return'},changes)
    initial = BASE['staged_reader']().__dict__
    follow = {}
    for name,sample,before,after,fresh in extras():
        prior = M['report'](initial,sample)
        next_ = M['report'](candidate,sample)
        CHECK(prior['jupiter_quote_state']==before and next_['jupiter_quote_state']==after and
              prior['jupiter_recent_quotes'] is next_['jupiter_recent_quotes'] is fresh, name)
        follow[name]=dict(initial=before,proposed=after,recent=fresh)
    controls = 0
    for name,sample,expected in BASE['CASES']['cases']():
        BASE['add_clocks'](sample,name)
        CHECK(M['report'](candidate,sample)==M['report'](initial,sample),name)
        controls+=1
    CHECK(controls==32,'comparison count')
    return dict(proposed_sha256=HASH, flags=['connected','recent_market_batch','healthy',
                'jupiter_recent_quotes','ballots_current'], handoffs=output, startup_and_reserved=follow,
                unchanged_main_cases=controls, new_sales=0)


def verify():
    CHECK(compare()==json.loads((HERE/'Result.json').read_bytes()), 'restart evidence changed')
    print('Verified 22 handoffs, 7 startup and timing cases and 32 unchanged comparison cases.')


if __name__ == '__main__':
    verify()
