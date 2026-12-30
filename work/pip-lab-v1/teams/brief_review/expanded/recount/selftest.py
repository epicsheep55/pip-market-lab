"""All rows below are fabricated. No application or journal access."""
import hashlib
import importlib.util
import json
from math import nextafter, inf, nan
from pathlib import Path
import sys

spec = importlib.util.spec_from_file_location('independent', Path(__file__).with_name('recount.py'))
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)
BASE = 1798420876
END = 1798460280
OLD = 'Entry quote was older than the price used for the vote.'
SOL = 'Buy skipped. The trial swap would move unexpected SOL.'
AGENTS = ('WHALE_TRACKER','DEV_WATCHER','RUG_GUARD','X_SENTIMENT','VOLUME_ANALYST','LIQUIDITY_WARDEN',
          'TG_SCANNER','MIGRATION','POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER','MACRO_CHIEF')
assert checker.START == BASE and checker.END == END


def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def fixture(at=BASE, cycle=1, pool='test', previous=(), reason=SOL, lower=True):
    token = 'example'
    e = dict(mint=token, symbol='test', pair=pool, quote_mint='unit', token_program='plain', dex_id='pumpswap',
             source='live', price=1.0, liquidity_usd=100000, observed_at=at-5, audit_at=at-8, top10_pct=10,
             largest_pct=2, mint_disabled=True, freeze_disabled=True, contract_safe=True,
             quote_full=True, quote_status='verified', quote_pool=pool, quote_mint_in_scope=token,
             quote_at=at-12, exit_quote_at=at, entry_quote_raw=620000, return_quote_raw=619999 if lower else 620000,
             tokens_quote_raw=125, impact_pct=0, quote_usdc_price=1.0, mint_decimals=6)
    votes = [dict(agent=x, vote='NO' if x in ('X_SENTIMENT','TG_SCANNER') else 'YES',
                  confidence=70, reason='trial') for x in AGENTS]
    point = dict(pool=[token,pool,'unit','pumpswap','plain'], cycle=cycle, at=at-1, observed_at=at-5,
                 price=1.0, depth=100000, audit_at=at-8, top=10, largest=2, mint_disabled=True,
                 freeze_disabled=True, safe=True)
    hist = dict(verified=True,flagged=False,previous=list(previous),current=point)
    d = dict(mint=token, symbol='test', price=1.0, source='live', mode='live', event='approval',
             approved=True, reference_only=False, at=at, market_at=at-1, cycle=cycle, votes=votes, yes=10,
             evidence=e, evidence_hash=digest(e), roster='strength-pool-v1', faults=[], vetoes=[],
             market_hash=digest({'version':'strength-pool-v1','history':hist}), plan={'amount':.62,'gas_usd':.01})
    msg = dict(at=at, pending=False, armed=False, message=reason, blocked_cycle=cycle,
               blocked_ballot=digest([d['roster'],d['evidence_hash'],d['market_hash'],votes]))
    return d, msg, dict(point,at=at)


def trial():
    good = failed = 0
    def rejects(records, messages):
        nonlocal failed
        try:
            checker.counts(records, messages)
        except ValueError:
            failed += 1
        else:
            raise AssertionError('synthetic contradiction passed')
    d,m,p = fixture()
    for stamp in (BASE, BASE+60, nextafter(BASE+60, -inf)):
        assert checker.counts([d],[dict(m,at=stamp)])['first_sol'] == 1
        good += 1
    b,mb,_ = fixture(BASE+120,2,previous=[p],reason=OLD)
    c,mc,_ = fixture(BASE+135,3,'different',reason=OLD,lower=False)
    s,_,_ = fixture(BASE+180,4,'skip')
    s.update(event='skip',approved=False)
    ref = dict(at=BASE, source='live', reference_only=True, event='skip',approved=False)
    records = [dict(at=END),c,s,ref,b,d]
    notices = [mc,mb,m]
    before = digest([records, notices])
    assert checker.counts(iter(records), iter(notices)) == dict(reviews=4, unique_pools=3, approvals=3,
        approval_pools=2, sol=1, old=2, first_sol=1, first_old=1, reverse_below=2)
    assert digest([records,notices]) == before
    good += 2
    prior,_,history = fixture(BASE-3601)
    near,mn,_ = fixture(BASE,2,previous=[history])
    assert checker.counts([near,prior],[mn])['reviews'] == 1
    good += 1
    rejects([near],[mn])
    rejects([d],[])
    rejects([d,d],[m])
    rejects([dict(ref,approved=True)],[m])
    rejects([dict(ref,event='error')],[])
    for alt in (m, dict(m,message=OLD),dict(m,at=END),dict(m,armed=True)):
        rejects([d],[m,alt])
    for k,values in {
        'at':(nextafter(BASE,-inf),nextafter(BASE+60,inf),False,nan,inf),
        'blocked_cycle':(True,1.0,'1',2),'blocked_ballot':('x'*64,None),
        'pending':(0,1,True,None),'armed':(0,1,True,None),'message':(SOL+' ',OLD.lower(),None)
    }.items():
        for v in values:
            rejects([d],[{**m,k:v}])
    for change in (dict(yes=True),dict(cycle=True),dict(approved=1),dict(yes=11),dict(vetoes=['RUG_GUARD']),
                   dict(market_hash='a'*64),dict(evidence_hash='b'*64),dict(votes=d['votes'][::-1]),
                   dict(votes=d['votes'][:-1]+[d['votes'][0]]),dict(faults=['fixture']),
                   dict(market_at=BASE+1),dict(price=2.0),dict(plan={'amount':.63,'gas_usd':.001})):
        rejects([{**d,**change}],[m])
    for change in (dict(quote_full=1),dict(quote_at=BASE-13),dict(quote_pool='other'),
                   dict(quote_mint_in_scope='different'),dict(exit_quote_at=BASE+1),
                   dict(entry_quote_raw=True),dict(impact_pct=1.1),dict(quote_usdc_price=.99)):
        e = {**d['evidence'],**change}
        alt = dict(d,evidence=e,evidence_hash=digest(e))
        note = dict(m,blocked_ballot=digest([alt['roster'],alt['evidence_hash'],alt['market_hash'],alt['votes']]))
        rejects([alt],[note])
    print(json.dumps(dict(positive_checks=good, rejected_controls=failed, failures=0),sort_keys=True))


if __name__ == '__main__':
    assert sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and __debug__
    trial()
