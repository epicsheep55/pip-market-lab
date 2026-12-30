"""Offline examples only. All labels and prices in this file are invented."""
from audit import *
from test_warmup import example,raw,NOW
from agents.risk import rug_guard,macro_chief
from agents.common import Context
from agents.trade import plan_and_limits
from dataclasses import replace
from types import SimpleNamespace
import asyncio,random,unittest,copy

def sample(i=1,**changes):
    t=NOW+300*i
    p=dict(age_minutes=16,lp_locked_pct=100,creator='Fixture',seller_wallets=1,flow_at=t,sale_at=t)
    p.update(changes)
    return example(i,**p)
def claimed(r,risk,market,others=()):
    enabled=frozenset(others)|{k for k,v in ((RUG,risk),(MACRO,market)) if v is None}
    u=raw(replace(r,signals=enabled))
    for v in u['votes']:
        why={RUG:risk,MACRO:market}.get(v['agent'])
        if why is not None:v['reason']=why
    return u

def veto(r):
    return asyncio.run(rug_guard(SimpleNamespace(token=r.coin,now=r.at)))
def issues(record):
    v=veto(record)
    if v['vote']!='NO':raise ValueError('unblocked')
    return rug(record.coin,record.at,v['reason'])

class Rules(unittest.TestCase):
    def test_plan(self):
        limits=verify()['study']
        self.assertEqual(limits[0][1],limits[1][0])
        self.assertEqual([e-a for a,e in limits],[38400,38400])
        self.assertEqual(len(RESEARCH),9)
    def test_missing(self):
        self.assertEqual(veto(sample())['vote'],'YES')
        for name,changes in [
          ('audit_data',{'audit_at':None}),('quote_age',{'observed_at':NOW}),
          ('mint_data',{'mint_disabled':None}),('freeze_data',{'freeze_disabled':None}),
          ('contract_data',{'contract_safe':None}),('largest_data',{'largest_pct':None}),
          ('concentration_data',{'top10_pct':None}),('lock_data',{'lp_locked_pct':None}),
          ('depth_data',{'liquidity_usd':None}),('age_data',{'age_minutes':None}),
          ('sale_data',{'creator':''}),('sale_data',{'sale_at':NOW})]:
            self.assertEqual(issues(sample(**changes)),('missing',(name,)))
    def test_values(self):
        for name,changes in [('mint_active',{'mint_disabled':False}),('freeze_active',{'freeze_disabled':False}),
          ('largest_limit',{'largest_pct':10.01}),('concentration_limit',{'top10_pct':40.0000001}),
          ('lock_limit',{'lp_locked_pct':98.999}),('depth_limit',{'liquidity_usd':24999.99}),
          ('age_limit',{'age_minutes':9.999}),('deployer',{'dev_rugs':1}),('deployer',{'dev_dumps':2})]:
            self.assertEqual(issues(sample(**changes)),('threshold',(name,)))
        self.assertEqual(veto(sample(top10_pct=40,largest_pct=10,age_minutes=10,lp_locked_pct=99,liquidity_usd=25000))['vote'],'YES')
    def test_ambiguous(self):
        self.assertEqual(issues(sample(contract_safe=False)),('indeterminate',('contract_flag',)))
        self.assertEqual(issues(sample(top10_pct=1)),('indeterminate',('inconsistent',)))
        self.assertEqual(issues(sample(creator='',liquidity_usd=80000,age_minutes=2,largest_pct=None,contract_safe=False)),
                         ('mixed',('contract_flag','largest_data','age_limit')))
        r=sample(age_minutes=5)
        self.assertEqual(rug(r.coin,r.at,'different issue'),('unresolved',()))
        r=sample(creator='')
        self.assertEqual(rug(r.coin,r.at+900,veto(r)['reason']),('unresolved',()))
    def test_macro(self):
        r=sample()
        def kind(s,**kwargs):
            if kwargs.get('quote_full') and kwargs.get('quote_status')=='verified':
                defaults=dict(quote_mint_in_scope=r.coin.mint,quote_pool=r.coin.pair,quote_at=r.at-1,
                    exit_quote_at=r.at,entry_quote_raw=500000,return_quote_raw=495000,
                    tokens_quote_raw=50000,impact_pct=.1)
                kwargs=defaults|kwargs
            return macro(replace(r.coin,**kwargs),r.at,s,.5)
        for s in ACCOUNT:self.assertEqual(kind(s),'account')
        text='24h BTC -6.0% SOL +2.0% range 3.0%'
        self.assertEqual(kind(text,btc_change_pct=-6),'market_limit')
        self.assertEqual(kind(text,btc_change_pct=-5.99),'unresolved')
        self.assertEqual(kind(MISSING_MARKET,macro_at=None),'market_data')
        self.assertEqual(kind(MISSING_MARKET),'unresolved')
        self.assertEqual(kind('Migration check failed · unconfirmed',migration_verified=False,migration_status='unconfirmed'),'migration')
        self.assertEqual(kind('Migration check failed · other',migration_verified=False,migration_status='unconfirmed'),'unresolved')
        for s in DEFER:
            self.assertEqual(kind(s,quote_status=s),'deferred')
            self.assertEqual(kind(s,quote_status=s,macro_at=NOW-1200),'unresolved')
            self.assertEqual(kind(s,quote_status=s,quote_full=True),'unresolved')
        self.assertEqual(kind('unverified route',quote_status='unverified route'),'quote')
        self.assertEqual(kind('Missing full entry and exit quotes'),'quote')
        for s in set(ACCOUNT)|{IMMEDIATE,GAS,MISSING_MARKET,text,'Impact 12.00% exceeds the 1% cap'}:
            self.assertEqual(kind(s,quote_status=s),'unresolved')
        for s in QUOTE:self.assertEqual(kind(s,quote_status='verified',quote_full=True),'unresolved')
        ok=dict(quote_status='verified',quote_full=True)
        self.assertEqual(kind('Entry quote expired or missing',quote_at=None,**ok),'quote')
        self.assertEqual(kind(impact_text(1.01),impact_pct=1.01,quote_at=None,**ok),'unresolved')
        self.assertEqual(kind(IMMEDIATE,entry_quote_raw=550000,**ok),'unresolved')
        for s,k in ((IMMEDIATE,'round_trip'),(GAS,'fee')):
            self.assertEqual(kind(s,quote_status='verified',quote_full=True,impact_pct=1),k)
            self.assertEqual(kind(s,quote_status='verified',quote_full=True,impact_pct=1.001),'unresolved')
        for amt in [1.001,2,3.401]:
            self.assertEqual(kind(impact_text(amt),quote_status='verified',quote_full=True,impact_pct=amt),'impact')
    def test_grid(self):
        start=NOW;end=NOW+50000
        other=[x for x in RESEARCH if x not in (RUG,MACRO)]
        records=[];numbered=Counter()
        for r in (False,True):
            for m in (False,True):
                for j in range(8):
                    x=sample(len(records)+1,largest_pct=5 if r else 12)
                    records.append(claimed(x,None if r else veto(x)['reason'],None if m else 'Missing full entry and exit quotes',other[:j]))
                    numbered[j+int(r)+int(m)]+=1
        a,base,err=review(records,start,end)
        self.assertEqual(check_counts(a),32)
        self.assertEqual(a['base']['seven_risk_clear'],dict(checks=3,mints=1))
        self.assertEqual(a['base']['seven']['checks'],sum(v for k,v in numbered.items()if k>=7))
        self.assertEqual([x['checks']for x in a['risk'].values()],[8]*4)
        self.assertEqual(a['single']['largest_limit']['checks'],16)
        self.assertEqual(sum(x['mints']for x in a['risk'].values()),4)
        self.assertEqual(ref.evaluate(records,start,end)['stats'],base)
        self.assertEqual(err,{'candidate_records':32})
        self.assertEqual(review(reversed(records),start,end)[0],a)
        for t,k in [('cross','2_both_passed'),('rug','threshold'),('roles','WHALE_TRACKER'),('macro','quote')]:
            broken=copy.deepcopy(a)
            broken[t][k]['checks']+=1
            with self.assertRaises(ValueError):check_counts(broken)

    def test_duplicates_and_malformed(self):
        s=next(iter(DEFER))
        x=sample(1,lp_locked_pct=None,quote_status=s)
        rec=claimed(x,veto(x)['reason'],s)
        bad=copy.deepcopy(rec)
        bad['evidence']['symbol']='Other'
        for v in bad['votes']:v['reason']='Not for aggregate 808455'
        a,b,e=review([rec,bad,None],NOW,NOW+600)
        self.assertEqual(a['base']['stated_both']['checks'],1)
        self.assertEqual(a['macro']['deferred']['checks'],1)
        self.assertEqual(a['rug']['missing']['checks'],1)
        self.assertEqual(e['checksum'],1)
        self.assertEqual(e['file_issues'],1)
        for term in (b'Synthetic1',b'808455',b'Example',b'LP lock',b'Fictional',b'Fixture'):
            self.assertNotIn(term,encode(a))
        a,b,e=review([rec,rec,bad],NOW,NOW+600)
        self.assertFalse(a['base'])
        self.assertEqual(e['duplicate'],2)
        self.assertEqual(check_counts(a),0)
        self.assertFalse(review([rec],NOW,x.at)[0]['base'])
        self.assertEqual(review([rec],x.at,x.at+100)[0]['macro']['deferred']['checks'],1)
    def test_deferred_vs_earlier(self):
        q=next(iter(DEFER))
        x=sample(1,quote_status=q,btc_change_pct=-6)
        y=claimed(x,None,'24h BTC -6.0% SOL +2.0% range 3.0%')
        x2=sample(2,quote_status=q,migration_verified=False,migration_status='unclear')
        y2=claimed(x2,None,'Migration check failed · unclear')
        info,_,_=review([y,y2],NOW,NOW+1200)
        self.assertEqual(info['base']['deferred_other']['checks'],2)
        self.assertEqual(info['macro']['market_limit']['checks'],1)
        self.assertEqual(info['macro']['migration']['checks'],1)
        self.assertNotIn('deferred',info['macro'])
        self.assertEqual(info['base']['deferred']['mints'],1)

if __name__=='__main__':unittest.main()
