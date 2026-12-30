"""Unapplied selector, local rate and final evidence checks against a frozen artificial pair."""
from dataclasses import asdict, replace
from decimal import Decimal
from hashlib import sha256
import json
from math import inf, nextafter
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
FIXED = HERE.parent
P = runpy.run_path(str(HERE/'parity.py'))
R = runpy.run_path(str(HERE/'recheck.py'))
U = runpy.run_path(str(FIXED/'opportunity/lead/reference_rate.py'))
S = runpy.run_path(str(FIXED/'routing/select_preview.py'))
require = P['require']


def example():
    e = P['load']()
    fixtures = P['EXEC']['check']()
    require(fixtures == json.loads((FIXED/'execution/Result.json').read_bytes())['examples'],
            'shared example changed')
    f = fixtures['pair']
    token = P['candidate'](e,f,'Build')
    token = replace(token, migration_verified=True, migration_pool=token.pair,
                    migration_mint=token.mint, migration_at=999., contract_safe=True,
                    migration_source='Solana finalized · PumpSwap')
    return e, fixtures, token, e['Plan'](.5,1.)


def snapshot(token, rate=1):
    stamp = U['Stamp'](999.,10_000_000_000,0,0.)
    proof = U['capture'](token, cycle=8, slot=5000, block=4990, raw_usdc=rate,
                         mint_clock=stamp, price_clock=stamp)
    require(proof is not None,'public proof')
    return proof


class Selection:
    """Only the observation, size and rate checks run. Eligibility is an explicit fixture input."""
    def __init__(self, e, token, plan, old=.997):
        self.e, self.plan = e, plan
        self.review = []
        self.now = (1000.,11_000_000_000)
        self.active = True
        self.cycle = 8
        self.readings = []
        self.bound = snapshot(token,Decimal(str(token.quote_usdc_price)))
        self.input = self.bound
        self.book = dict(mode='live', execution='real', protective_stops_active=False,
                         reference_only=True, funded=False, connected=False, armed=False,
                         authorized=False, pending=False, positions=[], stale=[], halt_until=0,
                         usdc_price=old)
        self.original = e['clear_quote'](token,'')
        opts = S['reference_options'](
            self.book,self.original,plan.amount,mode='live',watching=True,
            disarmed=lambda:self.active and self.cycle == 8, cycle=self.cycle,
            proof=self.bound, clock=lambda:self.now, reference_usdc=self.measure,
            eligible=lambda c,t: not e['migration_problem'](c,t), priced=e['priced'],
            on_selected=self.review.append)
        require(opts and opts['preview'] is True and opts['usdc'] == token.quote_usdc_price
                and len(self.review) == 1, 'explicit fixed reference selection')
        for at in (1000.,1002.1,1002.2):
            self.now = at, round((at-989)*1_000_000_000)
            require(opts['reference_guard'](self.original,opts['usdc']) is True, 'dispatch proof')
        self.guard = R['bind_pair'](self.review[0],token)

    def measure(self,c,proof,**kw):
        require(proof is self.bound,'original proof association')
        self.readings.append((kw['now'],kw['tick_ns']))
        # A replacement input is used only for explicit mutation tests.
        return U['reference_usdc'](c,self.input,**kw)

    def review_at(self, token, *, now=1003., tick=14_000_000_000, plan=None, finish=None):
        self.now = finish or (now,tick)
        return R['recheck'](token,plan or self.plan,self.guard,now,tick,
                            clear_quote=self.e['clear_quote'],quote_problem=self.e['quote_problem'])


def erased(row):
    return (row.quote_full is False and row.quote_pool == row.quote_mint_in_scope == ''
            and row.quote_check == '' and all(getattr(row,k) is None for k in (
                'quote_at','exit_quote_at','entry_quote_raw','tokens_quote_raw',
                'return_quote_raw','quote_usdc_price','impact_pct')))


def baseline(e, fixtures, token, plan):
    order = replace(token,quote_usdc_price=None)
    require(P['candidate'](e, fixtures['pair'],'Order').quote_usdc_price is None, 'Order control')
    initial = P['publication'](e,token,plan)
    require(initial == P['publication'](e,order,plan), 'parity at par')
    require(initial['state'] == 'recent' and initial['deadline'] == 1060
            and 'over 5%' in initial['risk'] and initial['approvals'] == 0, 'separate risk')
    step = nextafter(1.,inf)
    a = P['refresh'](e,token,plan,current=step,approved=True)
    b = P['refresh'](e,token,plan,current=step,approved=False)
    require(a.quote_full is False and b is token and
            P['refresh'](e,order,plan,current=step,approved=True) is order, 'conditional refresh')
    require(P['publication'](e,b,plan)['recent'], 'counterexample')
    require(P['publication'](e,a,plan)['state'] == 'failed', 'rechecked control')
    old = runpy.run_path(str(HERE/'first/recheck.py'))
    require(sha256((HERE/'first/recheck.py').read_bytes()).hexdigest() ==
            'ff4ca531074a39f1e2decae6e572b4cd7f84ca4db6384c1c2aed7f36f2e93440','original helper')
    failures = []
    for module in (old,R):
        def apply(c, accept, now):
            return module['recheck'](c,plan,lambda *_:accept,now,0,
                clear_quote=e['clear_quote'],quote_problem=e['quote_problem'])
        zero = apply(replace(token,quote_at=0.,exit_quote_at=1.),True,3.)
        stale = apply(replace(token,quote_check='Two-way quote checked'),False,1003.)
        failures.append([zero.quote_full,e['describe'](stale,plan,1003.)['quote_check']])
    require(failures == [[True,'Two-way quote checked'],[False,'not checked']], 'corrections')
    return dict(at_par=initial, approved_rate_change=P['publication'](e,a,plan)['state'],
                rejected_rate_change=P['publication'](e,b,plan)['state'], before_after=failures)


def integrated(e,fixtures,token,plan):
    results = {}
    def probe(name, *, update=None, setup=None, expected=False, before=None, **kw):
        sel = Selection(e,token,plan)
        if setup:
            setup(sel)
        candidate = replace(token,**(update or {}))
        # The original rejected-reference branch leaves even a changed book untouched.
        returned = P['refresh'](e,candidate,plan,current=before,approved=False)
        require(returned is candidate, 'precondition')
        after = sel.review_at(returned, **kw)
        require((after is returned if expected else erased(after)), name)
        at = kw.get('now',1003.)
        result = P['publication'](e,after,kw.get('plan',plan),review=at,observed=at+1)
        require(result['state'] == ('recent' if expected else 'failed'), 'state ' + name)
        require(bool(result['deadline']) == expected and bool(result['coverage']) == expected
                and result['approvals'] == 0, 'evidence ' + name)
        results[name] = result['status']
        return after

    for name,book in (('no_conversion',None),('historical_conversion',.997),
                      ('different_conversion',1.004),('boolean',True)):
        probe(name,before=book,expected=True)
    probe('social_copy',update={'x_status':'synthetic'},expected=True)
    step = nextafter(1.,inf)
    for name,update in (
        ('decimals',dict(mint_decimals=7)),('price',dict(price=1.05)),
        ('asset',dict(quote_mint='different')),('source',dict(source='mock')),
        ('observation',dict(observed_at=998.)),('migration',dict(migration_at=998.)),
        ('pool',dict(pair='other',quote_pool='other')),
        ('token',dict(mint='other',quote_mint_in_scope='other')),
        ('entry_input',dict(entry_quote_raw=500001)),('intermediate',dict(tokens_quote_raw=496251)),
        ('exit_minimum',dict(return_quote_raw=492528)),('impact',dict(impact_pct=.2)),
        ('changed_entry_clock',dict(quote_at=1000.1)),('changed_exit_clock',dict(exit_quote_at=1002.)),
        ('missing_bound_rate',dict(quote_usdc_price=None)),('bool_rate',dict(quote_usdc_price=True)),
        ('bool_quantity',dict(tokens_quote_raw=True)),('changed_bound_rate',dict(quote_usdc_price=step)),
        ('future_exit',dict(exit_quote_at=1003.01)),('missing_exit',dict(exit_quote_at=None))):
        probe(name,update=update)
    probe('changed_size',plan=replace(plan,amount=.51))
    probe('lost_disarm',setup=lambda s:setattr(s,'active',False))
    probe('new_cycle',setup=lambda s:setattr(s,'cycle',9))
    probe('changed_scope',setup=lambda s:s.book.update(armed=True))
    probe('no_proof',setup=lambda s:setattr(s,'input',None))
    rate_drift = lambda s:setattr(s,'input',snapshot(token,Decimal(str(step))))
    revised = probe('independent_rate_change',setup=rate_drift)
    probe('coincident_drift',setup=rate_drift,update=dict(quote_usdc_price=step))
    probe('mint_exact',now=1029.,tick=40_000_000_000,expected=True)
    probe('mint_tick_late',now=1029.,tick=40_000_000_001)
    probe('mint_wall_late',now=nextafter(1029.,inf),tick=40_000_000_000)
    probe('cross_during_guard',now=1029.,tick=40_000_000_000,finish=(1029.,40_000_000_001))
    probe('backwards_tick',now=1003.,tick=13_199_999_999)
    probe('backwards_wall',now=1002.15,tick=14_000_000_000)
    for name in ('buy_refused','sale_refused'):
        candidate = P['candidate'](e,fixtures[name],'Build')
        output = Selection(e,token,plan).review_at(candidate)
        require(erased(output) and output.quote_status == fixtures[name]['reason'], 'preserve refusal')
        results[name] = output.quote_status
    for name in ('Order','Build'):
        candidate = P['candidate'](e,fixtures['pair'],name)
        result = R['recheck'](candidate,plan,None,1003.,14_000_000_000,
                              clear_quote=e['clear_quote'],quote_problem=e['quote_problem'])
        require(result is candidate, 'ordinary identity')
    return results, revised


def proof_boundaries(e,token,plan):
    a, b = [], []
    for c, target in ((replace(token,quote_usdc_price=None),a),(token,b)):
        for now in (1059.999,1060.,nextafter(1060.,inf),1060.125):
            target.append(P['publication'](e,c,plan,observed=now)['state'])
        target.append(P['publication'](e,c,plan,review=1060.125,observed=1061.)['state'])
        for gap in (12., nextafter(1012.,inf)-1000.):
            moved = replace(c,exit_quote_at=1000.+gap)
            target.append(P['publication'](e,moved,plan,review=1013.,observed=1014.)['state'])
    require(a == b == ['recent','recent','expired','expired','failed','recent','failed'],
            'proof and expiry parity')
    return a


def publication_integrity(e,token,plan,cleared):
    """Signal, evidence hash and explicit clocks must all describe the same candidate."""
    def fingerprint(c):
        raw = json.dumps(asdict(c),sort_keys=True,allow_nan=False,separators=(',',':'))
        return sha256(raw.encode()).hexdigest()
    # Rejected first row plus unrelated covered second row.
    second = replace(token,mint='sibling',quote_mint_in_scope='sibling',quote_at=999.,exit_quote_at=1001.)
    signals = [token,second]
    rows = []
    for c in (cleared,second):
        fields = e['describe'](c,plan,1003.)
        row = dict(at=1003.,source='live',cycle=8,amount=plan.amount,mint=c.mint,
                   evidence_hash=fingerprint(c),approved=False,reference_only=True,**fields)
        if fields['quote_coverage']:
            row.update(quote_at=c.quote_at,exit_quote_at=c.exit_quote_at)
        rows.append(row)
    def matched(row,signal):
        return (row['mint'] == signal.mint and row['evidence_hash'] == fingerprint(signal)
                and row.get('quote_at') == signal.quote_at
                and row.get('exit_quote_at') == signal.exit_quote_at)
    require(not matched(rows[0],signals[0]), 'local-only change should fail')
    signals[0] = cleared
    require(all(matched(r,s) for r,s in zip(rows,signals,strict=True)), 'synchronized update')
    status = P['M']['status'](rows,at=1003.25)
    expected = e['summarize_quotes'](status)
    require((expected['complete'],expected['failed'],expected['fresh_until']) == (1,1,1059.),
            'mixed publication')
    rows[1]['exit_quote_at'] = 1001.1
    require(e['summarize_quotes'](status) == expected and not matched(rows[1],signals[1]),
            'hidden timestamp mutation')
    return dict(corrected_rows=2,failed=1,complete=1,last_deadline=1059,
                local_only_write_rejected=True,unchanged_monitor_can_hide_clock_mismatch=True)


def result():
    e,fixtures,token,plan = example()
    original = baseline(e,fixtures,token,plan)
    outcomes,revised = integrated(e,fixtures,token,plan)
    return dict(baseline=original,integrated=outcomes,matched_timing=proof_boundaries(e,token,plan),
                publication=publication_integrity(e,token,plan,revised))
