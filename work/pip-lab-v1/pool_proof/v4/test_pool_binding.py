"""A claimed LP lock must belong to exactly one market with the candidate's two assets."""
import unittest
from dataclasses import replace
from copy import deepcopy
from core.models import Candidate
from data.feeds import _audit, _pool
from live.tokens import USDC, WSOL
from tests.test_feeds import report, MINT, POOL, VAULT, HELD

class Binding(unittest.TestCase):
    c=Candidate(MINT,"DEMO",1.0,1.0,pair=POOL,quote_mint=USDC)
    def market(self):
        r=report()["markets"][0]
        r.update(mintB=USDC,liquidityBAccount={"mint":USDC})
        return r

    def expect_no_lock(self,*entries,c=None):
        target=c or self.c
        orig=deepcopy(entries)
        rows=list(entries)
        self.assertEqual(_pool(target,rows),(None,None))
        result=_audit(target,dict(report(),markets=rows),123)
        self.assertIsNone(result.lp_locked_pct)
        self.assertIsNone(result.largest_pct)
        self.assertIsNone(result.top10_pct)
        self.assertEqual(result.audit_at,123)
        self.assertEqual(entries,orig)

    def test_valid_both_orders_both_quotes(self):
        for quote in (USDC,WSOL):
            current=replace(self.c,quote_mint=quote)
            m=self.market()
            m.update(mintB=quote,liquidityBAccount={"mint":quote})
            rev=dict(m,mintA=quote,mintB=MINT,liquidityB=VAULT,
                     liquidityAAccount=m["liquidityBAccount"],liquidityBAccount=m["liquidityAAccount"])
            rev.pop("liquidityA")
            for r in m,rev:
                data=[dict(m,pubkey=HELD),r]
                self.assertEqual(_pool(current,data),(100,(VAULT,POOL)))
                self.assertEqual(_audit(current,dict(report(),markets=data),123).largest_pct,2.5)

    def test_missing_either_mint(self):
        for k in ("mintA","mintB"):
            m=self.market();del m[k]
            self.expect_no_lock(m)

    def test_wrong_or_untyped_other_mint(self):
        for asset in (WSOL,HELD,POOL,MINT,"",None,True,[],{},[USDC]," "+USDC,USDC+" "):
            m=self.market()
            m.pop("liquidityBAccount")
            m["mintB"]=asset
            self.expect_no_lock(m)

    def test_any_second_same_pool_record_invalidates_lock(self):
        m=self.market()
        for q in ({"pubkey":POOL},dict(m,mintA=HELD),dict(m,mintB=WSOL),dict(m,mintA=[]),m):
            self.expect_no_lock(m,q)
            self.expect_no_lock(q,m)

    def test_vault_mint_conflicts(self):
        for key in ("liquidityAAccount","liquidityBAccount"):
            for detail in ({"mint":HELD},{"mint":None},{"mint":[]},[{"mint":HELD}],"invalid"):
                self.expect_no_lock(dict(self.market(),**{key:detail}))

    def test_empty_duplicate_or_invalid_identity(self):
        for updates in [dict(quote_mint=POOL),dict(quote_mint=MINT),dict(quote_mint=""),
                        dict(quote_mint=[]),dict(pair=""),dict(mint=POOL),dict(quote_mint="1"*44)]:
            other=replace(self.c,**updates)
            self.expect_no_lock(dict(self.market(),mintB=other.quote_mint),c=other)

    def test_unrelated_market_does_not_supply_lock(self):
        self.expect_no_lock(dict(self.market(),pubkey=HELD))
        self.expect_no_lock()
        self.expect_no_lock({"pubkey":POOL,"mintA":MINT,"mintB":USDC})

    def test_incomplete_vault_cannot_reduce_concentration(self):
        m=self.market()
        del m["liquidityAAccount"]
        self.assertEqual(_pool(self.c,[m]),(100,None))
        self.assertEqual(_audit(self.c,dict(report(),markets=[m]),123).largest_pct,20)

    def target(self,program,quote,reversed_order=False):
        from solders.pubkey import Pubkey
        from solders.token.associated import get_associated_token_address as ata
        out=report()
        out['tokenProgram']=program
        def reserve(mint,program):
            return str(ata(Pubkey.from_string(POOL),Pubkey.from_string(mint),Pubkey.from_string(program)))
        base=reserve(MINT,program)
        counter=reserve(quote,report()['tokenProgram'])
        out["topHolders"][0]["address"]=base
        m=out['markets'][0]
        for role,mint,key in zip(('B','A')if reversed_order else ('A','B'),(MINT,quote),(base,counter)):
            m['mint'+role]=mint
            m['liquidity'+role]=key
            m['liquidity'+role+'Account']={'mint':mint,'owner':POOL}
        return replace(self.c,quote_mint=quote,dex_id="pumpswap"),out

    def test_derived_reserves_for_both_programs(self):
        from data.feeds import SPL,SPL_2022
        for program in (SPL,SPL_2022):
            for quote in (USDC,WSOL):
                for reverse in (False,True):
                    c,raw=self.target(program,quote,reverse)
                    info=_audit(c,raw,456)
                    self.assertEqual((info.lp_locked_pct,info.largest_pct,info.top10_pct),(100,2.5,11.5))
                    other=SPL if program==SPL_2022 else SPL_2022
                    self.assertIsNone(_audit(replace(c,token_program=other),raw,456).lp_locked_pct)
                    self.assertIsNone(_audit(c,dict(raw,tokenProgram=other),456).lp_locked_pct)

    def test_conflicting_addresses_both_sides(self):
        from data.feeds import SPL,SPL_2022
        for program in (SPL,SPL_2022):
            for reverse in (False,True):
                c,raw=self.target(program,USDC,reverse)
                for a,b in (('A','B'),('B','A')):
                    for k in (POOL,MINT,USDC,"1"*44,VAULT,raw['markets'][0]['liquidity'+b],[],True):
                        r=deepcopy(raw)
                        r['markets'][0]['liquidity'+a]=k
                        v=_audit(c,r,123)
                        self.assertEqual((v.lp_locked_pct,v.largest_pct,v.top10_pct,v.audit_at),(None,None,None,123))
                    r=deepcopy(raw)
                    r['markets'][0]['liquidity'+a+'Account']['owner']=HELD
                    self.assertIsNone(_audit(c,r,123).lp_locked_pct)

    def test_omission_distinct_from_contradiction(self):
        from data.feeds import SPL
        c,raw=self.target(SPL,USDC)
        del raw['markets'][0]['liquidityB']
        self.assertEqual(_audit(c,raw,123).largest_pct,2.5)
        del raw['markets'][0]['liquidityA']
        self.assertIsNone(_audit(c,raw,123).largest_pct)

    def test_nonholder_addresses_cannot_inflate_baseline(self):
        from data.feeds import SPL,SPL_2022
        for program in (SPL,SPL_2022):
            for quote in (USDC,WSOL):
                for reverse in (False,True):
                    c,raw=self.target(program,quote,reverse)
                    key='liquidityA'if reverse else'liquidityB'
                    other=raw['markets'][0][key]
                    for addr in (c.mint,c.pair,quote,other,"1"*44,"",{},[],None):
                        r=deepcopy(raw)
                        r['topHolders'][1].update(address=addr)
                        t=_audit(c,r,123)
                        self.assertEqual((t.top10_pct,t.largest_pct,t.audit_at),(None,None,123))
                    for wrong in (dict(owner="1"*44),dict(owner=None),dict(mint=quote),dict(mint=0),dict(mint=None)):
                        r=deepcopy(raw)
                        r['topHolders'][1].update(wrong)
                        self.assertIsNone(_audit(c,r,123).largest_pct)
                    raw['topHolders'][1]['mint']=MINT
                    self.assertEqual(_audit(c,raw,123).largest_pct,2.5)

    def test_visible_pool_without_exemption_not_a_baseline(self):
        from data.feeds import SPL,SPL_2022
        for program in (SPL,SPL_2022):
            for order in (False,True):
                c,r=self.target(program,USDC,order)
                key='liquidityB' if order else 'liquidityA'
                for event in ('missing_address','missing_owner','partial','wrong_owner','extra','mirrored'):
                    raw=deepcopy(r)
                    m=raw['markets'][0]
                    h=raw['topHolders']
                    if event=='missing_address':m.pop(key)
                    if event=='missing_owner':m[key+'Account'].pop('owner')
                    if event=='partial':m['lp'].update(lpLockedPct=99,lpUnlocked=200)
                    if event=='wrong_owner':h[0]['owner']=HELD
                    if event=='extra':h.append(dict(address=VAULT,owner=POOL,pct=0.1))
                    if event=='mirrored':h.append(dict(address=m[key],owner=HELD,pct=0.1))
                    v=_audit(c,raw,123)
                    self.assertEqual((v.top10_pct,v.largest_pct,v.audit_at),(None,None,123))
                    self.assertEqual(v.lp_locked_pct,99 if event=='partial'else 100)

    def test_no_visible_vault_no_exemption_needed(self):
        from data.feeds import SPL
        c,r=self.target(SPL,WSOL)
        r['topHolders'].pop(0)
        r['markets'][0].pop('liquidityA')
        r['markets'][0]['lp'].update(lpLockedPct=99,lpUnlocked=200)
        v=_audit(c,r,123)
        self.assertEqual((v.lp_locked_pct,v.top10_pct,v.largest_pct),(99,11.5,2.5))

    def test_keep_invalid_audit_time_and_warnings(self):
        c=self.c
        r=report()
        del r["markets"][0]["mintB"]
        r["rugged"]=True
        r["token"]["freezeAuthority"]=HELD
        item=_audit(c,r,1920)
        self.assertEqual((item.top10_pct,item.largest_pct,item.lp_locked_pct),(None,None,None))
        self.assertIs(item.contract_safe,False)
        self.assertIs(item.freeze_disabled,False)
        self.assertEqual(item.audit_at,1920)

    def test_valid_partial_percentage_never_excludes_a_vault(self):
        m=self.market()
        m["lp"].update(lpLockedPct=99,lpUnlocked=200)
        self.assertEqual(_pool(self.c,[m]),(99,None))
        self.assertEqual(_audit(self.c,dict(report(),markets=[m]),123).largest_pct,20)
