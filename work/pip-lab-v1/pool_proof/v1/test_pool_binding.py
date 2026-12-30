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
        self.assertEqual(result.largest_pct,20)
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

    def test_valid_partial_percentage_never_excludes_a_vault(self):
        m=self.market()
        m["lp"].update(lpLockedPct=99,lpUnlocked=200)
        self.assertEqual(_pool(self.c,[m]),(99,None))
        self.assertEqual(_audit(self.c,dict(report(),markets=[m]),123).largest_pct,20)
