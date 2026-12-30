"""Offline raw-row probes. Only the named research adapter is executed."""
from __future__ import annotations
import ast
import collections
from copy import deepcopy
from hashlib import sha256
from importlib.util import spec_from_file_location, module_from_spec
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
COPIED = LAB/'entry_clock/boundary3/scratch'
SEALED = json.loads((HERE/'Seal.json').read_bytes())
BASE = 1798467300
ROLES = tuple('WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST LIQUIDITY_WARDEN TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC EXIT_MANAGER MACRO_CHIEF'.split())


def read_literal(file, label):
    tree = ast.parse((COPIED/file).read_text('utf-8'))
    return next(ast.literal_eval(x.value) for x in tree.body if isinstance(x,ast.Assign)
                and isinstance(x.targets[0],ast.Name) and x.targets[0].id==label)


def digest(raw):
    return sha256(raw).hexdigest()


def encoded(v):
    return json.dumps(v,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(',',':')).encode()


def adapter(file):
    assert file.name in ('First.py','match.py','Revised.py','Final.py')
    src = file.read_bytes()
    for stmt in ast.walk(ast.parse(src)):
        if isinstance(stmt,ast.Import):
            assert all(alias.name in ('collections','math','hashlib','json','re','decimal') for alias in stmt.names)
        if isinstance(stmt,ast.ImportFrom):
            assert stmt.module in ('__future__','fractions','decimal')
    spec = spec_from_file_location('watch_tested',file)
    m = module_from_spec(spec)
    spec.loader.exec_module(m)
    assert file.read_bytes()==src
    return m,digest(src)


SPL = read_literal('data/feeds.py','SPL')
EXT = read_literal('live/tokens.py','TOKEN_2022')
WSOL = read_literal('live/tokens.py','WSOL')
USDC = read_literal('live/tokens.py','USDC')
MIGRATION = read_literal('data/migration.py','_SOURCE')


def synthetic_key(index):
    # Synthetic byte patterns only. No historical market identifiers used.
    abc = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
    v = int.from_bytes(bytes([index])*32,'big')
    out = ''
    while v:
        v, digit = divmod(v,58)
        out = abc[digit]+out
    return out


def sample(elapsed=100,cycle=4,token=1,pool=2,program=SPL,quoted=WSOL,amount=750000,units=112233,
           back=741000,digits=6,guard=True):
    t = BASE+elapsed
    mint, pair = synthetic_key(token), synthetic_key(pool)
    yes = {'RUG_GUARD','MIGRATION'} if guard else set()
    votes = [dict(agent=agent, vote='YES' if agent in yes else 'NO',confidence=0,reason='synthetic')
             for agent in ROLES]
    c = dict(symbol='TEST',source='live',price=1.1,mint=mint,pair=pair,dex_id='pumpswap',quote_mint=quoted,
             token_program=program,mint_decimals=digits,migration_verified=guard,migration_at=t-40,
             migration_mint=mint,migration_pool=pair,migration_source=MIGRATION,
             migration_status='completed curve and active canonical pool',quote_full=True,
             quote_at=t-3,exit_quote_at=t,quote_usdc_price=None,quote_pool=pair,quote_mint_in_scope=mint,
             quote_status='verified',entry_quote_raw=amount,tokens_quote_raw=units,return_quote_raw=back,
             impact_pct=.3,btc_change_pct=0,sol_change_pct=0,volatility_pct=5,liquidity_usd=70000,whale_wallets=0,
             mint_check='verified' if program==SPL else 'verified · restricted routes')
    return dict(mode='live',source='live',event='skip',reference_only=True,entered=False,approved=False,
                roster='flip12-v1',faults=[],cycle=cycle,at=t,evidence=c,evidence_hash=digest(encoded(c)),
                symbol='TEST',mint=mint,price=1.1,votes=votes,yes=len(yes),migration_coverage=guard,
                token_program='SPL' if program==SPL else 'Token-2022',quote_coverage=True,
                quote_status='Two-way quote checked',mint_check=c['mint_check'],
                vetoes=[a for a in ('RUG_GUARD','MACRO_CHIEF') if a not in yes],
                amount=amount/1_000_000,plan=dict(amount=amount/1_000_000,gas_usd=.02))


def edit(d,top=None,inner=None,omit=()):
    v=deepcopy(d)
    v.update(top or {})
    c=v['evidence']
    c.update(inner or {})
    for k in omit:
        del c[k]
    v['evidence_hash']=digest(encoded(c))
    return v


def challenge(m):
    a=sample()
    b=sample(1000,5)
    tests=collections.Counter()
    issues=[]
    def check(category, condition, detail):
        tests[category]+=1
        if not condition:
            issues.append(detail)
    def parsed(v):
        try:
            return m.parse(v,BASE)
        except (ValueError,TypeError,KeyError,ArithmeticError):
            return None
    def qualified(v):
        result=parsed(v)
        return result is not None and result[2]=='usable' and result[3]['guard']
    check('source',m.STABLE==USDC and m.NATIVE==WSOL and set(m.PROGRAMS)=={SPL,EXT},'program_constants')
    check('source',set(m.NAMES)==set(ROLES) and tuple(m.VETO)==('RUG_GUARD','MACRO_CHIEF'),'roster_constants')
    for v in (a,b):
        check('controls',qualified(v),'base_row')
    for prog in (SPL,EXT):
        for denomination in (USDC,WSOL):
            check('controls',qualified(sample(program=prog,quoted=denomination)),'valid_token_pair')
    for k,bad in {'cycle':[0,True,1.0,-2],'at':[False,BASE-1,BASE+7200],'entered':[0,True],
                  'reference_only':[False,1],'approved':[0,True],'source':['mock'],'mode':['mock'],
                  'roster':['strength-pool-v1'],'event':['approval'],'faults':[['fault']],
                  'yes':[True,1],'vetoes':[[]],'price':[True,2],'symbol':['wrong'],'mint':['wrong']}.items():
        for x in bad:
            check('decision',parsed(edit(a,top={k:x})) is None,'invalid_'+k)
    check('decision',parsed(dict(a,evidence_hash='0'*64)) is None,'evidence_hash')
    for k,bad in {'vote':['Y',True],'agent':['TENTH','MIGRATION'],'confidence':[False,101,-1],
                  'reason':['',' ',None,'a'*513]}.items():
        for x in bad:
            v=deepcopy(a)
            v['votes'][0][k]=x
            check('decision',parsed(v) is None,'vote_'+k)
    for agent in ('POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER'):
        v=deepcopy(a)
        next(vote for vote in v['votes'] if vote['agent']==agent)['vote']='YES'
        v['yes']+=1
        check('decision',parsed(v) is None,'wallet_vote')
    for k in ('entry_quote_raw','tokens_quote_raw','return_quote_raw'):
        for n in (0,-1,True,False,1.0,2**64,None):
            check('quote',not qualified(edit(a,inner={k:n})),'bad_'+k)
    for k in ('tokens_quote_raw','return_quote_raw'):
        for n in (1,2**64-1):
            check('quote',qualified(edit(a,inner={k:n})),'good_'+k)
    for k,values in {'quote_mint':['unsupported'],'token_program':['',None,'unsupported'],
                     'quote_pool':['mismatch'],'quote_mint_in_scope':['mismatch'],
                     'quote_full':[1,False],'quote_status':['not checked'],'quote_usdc_price':[1.0,False],
                     'impact_pct':[-.0001,1.01,False],'dex_id':['raydium']}.items():
        for n in values:
            check('quote',not qualified(edit(a,inner={k:n})),'bad_'+k)
    check('quote',not qualified(edit(a,omit=['quote_usdc_price'])),'missing_quote_rate')
    check('quote',not qualified(sample(amount=1000001)),'over_max_amount')
    check('quote',not qualified(edit(a,top={'amount':.5})),'decision_amount_mismatch')
    check('quote',not qualified(edit(a,top={'plan':{'amount':.5}})),'plan_amount_mismatch')
    for t0,t1,expected in ((60,48,True),(60.001,48.001,False),(59,46.999,False),
                           (1,1,True),(1,2,False),(0,-.001,False),(.01,0,True)):
        v=edit(a,inner={'quote_at':a['at']-t0,'exit_quote_at':a['at']-t1})
        check('clock',qualified(v)==expected,'buy_sell_clock')
    for t,expected in ((-1,False),(0,True),(90,True),(90.0001,False)):
        check('clock',qualified(edit(a,inner={'migration_at':a['at']-t}))==expected,'migration_clock')
    for k,v in {'migration_verified':1,'migration_pool':'other','migration_mint':'other','migration_source':''}.items():
        check('guard',not qualified(edit(a,inner={k:v})),'guard_'+k)
    for value in (-1,19,True,None,2.0):
        v=parsed(sample(digits=value))
        check('precision',v is not None and v[3]['scale'] is None and v[2]=='usable','missing_precision_retention')
    for value in (0,18):
        v=parsed(sample(digits=value))
        check('precision',v is not None and v[3]['scale']==value,'valid_precision_retention')
    # Additional producer-consistency checks distinguish contradictions from honest missing data.
    for name,v in {
        'contradictory_program_label':edit(a,top={'token_program':'Token-2022'}),
        'contradictory_quote_coverage':edit(a,top={'quote_coverage':False}),
        'contradictory_migration_coverage':edit(a,top={'migration_coverage':False}),
        'null_symbol':edit(a,top={'symbol':None},inner={'symbol':None}),
        'blank_symbol':edit(a,top={'symbol':' '},inner={'symbol':' '}),
        'noncanonical_mint':edit(a,top={'mint':'bad'},inner={'mint':'bad','migration_mint':'bad','quote_mint_in_scope':'bad'}),
        'noncanonical_pool':edit(a,inner={'pair':'bad','migration_pool':'bad','quote_pool':'bad'}),
        'other_migration_source':edit(a,inner={'migration_source':'unknown'}),
    }.items():
        check('extra_consistency',not qualified(v),name)
    return dict(cases=dict(tests),failures=issues)


if __name__=='__main__':
    assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and __debug__
    f=HERE/'First.py' if sys.argv[1]=='first' else LAB/'watch_lots/match.py'
    m,pin=adapter(f)
    if sys.argv[1]=='first':
        assert pin==SEALED['match.py']
    report=challenge(m)
    print(json.dumps(dict(adapter=pin,probe=digest(Path(__file__).read_bytes()),**report)))
