"""PIP-466 optional guard. All records and restart segments stay in memory."""
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
OMIT = object()
PIN = 'bb83a103234d73bd2f3332a9a2ef4e5769c6165b667ffdcb2b26fb55d6b6d05b'


def require(ok, why):
    if not ok:
        raise ValueError('Optional limit mismatch: ' + why)


def build():
    require(sys.version_info[:2] == (3,12), 'Python 3.12')
    h = runpy.run_path(str(HERE.parent/'regression/check.py'))
    f = runpy.run_path(str(HERE.parent/'final/check.py'))
    env, helpers = h['helpers']()
    versions = [h['load'](env,n) for n in ('baseline','candidate','strict')]
    base, delivered, strict = [v[0] for v in versions]
    require(versions[1][1] == f['FINAL'] and versions[2][1] == PIN, 'source pins')
    require(env['MIN_AGE_MINUTES'] == 10 and env['MIN_DEPTH'] == 25_000, 'risk minimums')
    replay, make, start = h['replay'], h['record'], h['START']

    def row(t, age, depth):
        record = make(env,t)
        for key, value in [('age_minutes',age),('liquidity_usd',depth)]:
            if value is OMIT:
                record['evidence'].pop(key)
            else:
                record['evidence'][key] = value
        return record

    def path(implementation, age, depth):
        item = replay(implementation,[row(t,age,depth) for t in (0,30)],60)
        if item is None:
            return [0,0]
        require(item['reason']==h['WEAK'] and item['repeated'], 'repeat hint')
        review = implementation['LastReview'](**item)
        recovery = row(60,10,25_000)['evidence']
        recovery.update(notes=(), audit_at=start+60, contract_safe=True, mint_disabled=True,
                        freeze_disabled=True, largest_pct=4, top10_pct=30, lp_locked_pct=100)
        current = env['Candidate'](**recovery)
        require(not env['rug_issues'](current,start+60), 'fresh recovery at both minima')
        return [1,review.penalty(current,start+60)]

    pairs = {}
    for label, age, depth, expected in [
        ('both_below',9.999,24999.99,[1,0,1]), ('age_below',9.999,25000,[1,0,1]),
        ('depth_below',10,24999.99,[1,0,1]), ('both_at_minimum',10,25000,[1,0,0]),
        ('both_above',10.001,25000.01,[1,0,0]), ('age_absent',OMIT,25000,[1,0,1]),
        ('age_null',None,25000,[1,0,1]), ('depth_absent',10,OMIT,[0,0,0]),
        ('depth_null',10,None,[0,0,0])]:
        results = [path(op,age,depth) for op,_ in versions]
        require(results==[[x,x] for x in expected],label)
        pairs[label] = results

    malformed = [True,False,'10','25000',[],{},-1,0,1e21,float('inf'),float('-inf'),float('nan')]
    patterns = {}
    for field in ('age','depth'):
        kept = 0
        for value in malformed:
            age, depth = (value,25_000) if field=='age' else (10,value)
            actual = path(strict,age,depth)
            require(actual==path(base,age,depth),'malformed '+field)
            kept += actual[0]
        patterns[field] = dict(tested=len(malformed), baseline_hints_retained=kept)
    for label, extra in [('extra_veto',{}),('contract',{'contract_safe':False}),
                         ('migration',{'migration_verified':False}),('deployer',{'dev_rugs':1})]:
        r = row(30,10,25_000)
        if label=='extra_veto':
            r['vetoes'].append('POSITION_SIZER')
        r['evidence'].update(extra)
        outcomes = [replay(o,[r],60) for o,_ in versions]
        require(outcomes[0]==outcomes[1]==outcomes[2] and outcomes[2]['reason']==h['WEAK'],label)
    checks = h['challenge'](env,base,strict)
    require(not checks['changed_controls'] and len(checks['supported'])==3, 'earlier controls')
    clock = f['timing'](h,env,strict)
    require(clock == f['timing'](h,env,delivered), 'expiry')
    return dict(optional=True, scope='two synthetic timeouts with one market, recovery at both minima',
                source_sha256=[digest for _,digest in versions], helpers_ast_sha256=helpers,
                versions=['baseline','19799233','optional_strict'], values=['repeat_hint','penalty_at_recovery'],
                boundaries=pairs, malformed=patterns, retained_deployment_controls=4,
                earlier_controls=len(checks['controls']), archive_replay=True, clock=clock,
                synthetic_only=True, trade_authority=False)


def serialized():
    return json.dumps(build(),indent=2,allow_nan=False)+'\n'


def verify():
    require(serialized()==(HERE/'Counts.json').read_text(encoding='utf-8'), 'saved results')
    return True


if __name__=='__main__':
    verify()
    print('PIP-466 verified optional thresholds, malformed inputs, previous controls and expiry.')
