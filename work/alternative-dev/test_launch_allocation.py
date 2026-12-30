"""Deterministic fixtures for the research-only launch allocation screen."""
from dataclasses import replace
from datetime import datetime, UTC
import copy
import sys
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pip-signal-research"))
from data import launch_origin as launch
from data.mock import strong
from live.tokens import TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL
from tests.test_launch_origin import creation, _pool
from tests.test_creator import NEW, OWNER, OLD, address, sig
from launch_allocation import STANDARD_ISSUE as TOTAL, measure, screen


NOW = 1_800_000_000
WHEN = NOW - 3600


def stamp(ts):
    return datetime.fromtimestamp(ts, UTC).isoformat()


def fixture(*, direct=TOTAL//100, other=0, quote="", checked=False):
    tx=creation(WHEN, quote)
    q=quote or WSOL
    proof=launch.Origin(OWNER, sig(2), 2, WHEN, (NEW,_pool(q),q,launch.sharing_address(NEW),stamp(WHEN+1)))
    c=strong(NOW,source="live",mint=NEW,pair=_pool(q),quote_mint=q,creator=OWNER,
             token_program=TOKEN_2022,dev_rugs=None,dev_dumps=None,dev_at=None,
             dev_prior_launches=None,dev_status="creator signature check pending",
             migration_verified=True,migration_source="fixture",
             migration_pool=_pool(q),migration_mint=NEW,migration_at=NOW)
    m=tx["transaction"]["message"]
    meta=tx["meta"]
    keys=m["accountKeys"]
    accounts=m["instructions"][0]["accounts"]
    authority,curve,vault=accounts[1:4]
    def instruction(kind,**info):
        return dict(programId=TOKEN_2022,stackHeight=2,parsed=dict(type=kind,info=info))
    def checked_raw(value):return dict(amount=str(value),decimals=6)
    def addbalance(account,owner,value):
        ids=[k["pubkey"] for k in keys]
        if account not in ids:
            keys.append(dict(pubkey=account,signer=False,writable=True,source="transaction"))
            meta["preBalances"].append(0)
            meta["postBalances"].append(10)
            ids.append(account)
        key=ids.index(account)
        keys[key]["writable"]=True
        meta["postTokenBalances"].append(dict(mint=NEW,owner=owner,accountIndex=key,
             programId=TOKEN_2022,uiTokenAmount=checked_raw(value)))
    init=meta['innerInstructions'][0]["instructions"]
    issue=instruction("mintTo",mint=NEW,account=vault,mintAuthority=authority,amount=str(TOTAL))
    if checked:
        issue=instruction("mintToChecked",mint=NEW,account=vault,mintAuthority=authority,tokenAmount=checked_raw(TOTAL))
    init.append(issue)
    init.append(instruction("setAuthority",authority=authority,mint=NEW,authorityType="mintTokens",newAuthority=None))
    addbalance(vault,curve,TOTAL-direct-other)
    for idx,(owner,amount) in enumerate([(OWNER,direct),(address(25),other)]):
        if not amount:continue
        target=address(30+idx)
        addbalance(target,owner,amount)
        m["instructions"].append(dict(programId=str(launch._PUMP),accounts=[address(22)],data="test"))
        transfer=instruction("transferChecked",source=vault,authority=curve,mint=NEW,
                             destination=target,tokenAmount=checked_raw(amount))
        meta["innerInstructions"].append(dict(index=len(m["instructions"])-1,instructions=[transfer]))
    return tx,proof,c

class LaunchAllocation(unittest.TestCase):
    def test_boundaries_and_new_layouts(self):
        for quote in ("",WSOL,USDC):
            for checked in (True,False):
                for direct,other,verdict in (
                    (0,0,"REVIEW"), (1,0,"SCREEN_CLEAR"),
                    (TOTAL//100,0,"SCREEN_CLEAR"), (TOTAL//100+1,0,"REVIEW"),
                    (TOTAL//10,0,"REVIEW"), (1,1,"REVIEW"), (0,100,"REVIEW")):
                    with self.subTest(quote=quote,checked=checked,direct=direct,other=other):
                        tx,p,c=fixture(quote=quote, checked=checked,direct=direct,other=other)
                        result=measure(tx,p)
                        self.assertIsNotNone(result)
                        self.assertEqual((result.issue,result.curve,result.direct,result.other),
                                         (TOTAL,TOTAL-direct-other,direct,other))
                        self.assertEqual(screen(c,result,NOW),verdict)
                        self.assertIsNone(c.dev_at)
                        self.assertIsNone(c.dev_rugs)
                        self.assertIsNone(c.dev_dumps)
                        self.assertNotIn(p.signer,repr(result))

    def test_observed_quantity_example_with_synthetic_metadata(self):
        # Published SOLC aggregate quantities in a synthetic fixture.
        # No historical identity, transaction, or live vote is recreated.
        tx,p,c=fixture(direct=9922060766182)
        children=tx["meta"]["innerInstructions"][0]["instructions"]
        def step(name,depth=2,**info):
            return {"programId":TOKEN_2022,"stackHeight":depth,
                    "parsed":{"type":name,"info":info}}
        children.insert(0,step("initializeMetadataPointer"))
        children[2:2]=[
            step("getAccountDataSize",3),step("initializeImmutableOwner",3),
            step("initializeAccount3",3),step("initializeTokenMetadata"),
            step("updateTokenMetadataAuthority",metadata=NEW,
                 updateAuthority=OWNER,newAuthority=None)]
        value=measure(tx,p)
        self.assertIsNotNone(value)
        self.assertEqual(value.curve,990077939233818)
        self.assertEqual(screen(c,value,NOW),"SCREEN_CLEAR")
        self.assertEqual(screen(c,value,NOW,cap_bps=99),"REVIEW")
        for change in (dict(metadata=OLD),dict(newAuthority=OWNER),dict(updateAuthority="")):
            altered=copy.deepcopy(tx)
            altered["meta"]["innerInstructions"][0]["instructions"][6]["parsed"]["info"].update(change)
            self.assertIsNone(measure(altered,p))

    def test_issue_must_reconcile_with_every_raw_balance(self):
        for case in ("mintTo missing","bad issue","string number","decimals","negative",
                     "boolean","overflow","duplicate","foreign","inflated","missing","bad key",
                     "prior","unmarked curve","spoofed vault","no curve","stale signer",
                     "unbalanced transfer","new destination","second issuance","supply shift",
                     "omitted ownership","mislabelled program","no immutable mint"):
            tx,p,_=fixture()
            meta=tx["meta"]
            msg=tx["transaction"]["message"]
            init,transfer=meta["innerInstructions"]
            minted=init["instructions"][1]["parsed"]["info"]
            moved=transfer["instructions"][0]["parsed"]["info"]
            balances=meta["postTokenBalances"]
            amount=balances[1]["uiTokenAmount"]
            if case=="mintTo missing":init["instructions"].pop(1)
            elif case=="bad issue":minted["amount"]=str(TOTAL-1)
            elif case=="string number":amount["amount"]="1e13"
            elif case=="decimals":amount["decimals"]=5
            elif case=="negative":amount["amount"]="-1"
            elif case=="boolean":amount["amount"]=True
            elif case=="overflow":amount["amount"]=str(2**65)
            elif case=="duplicate":balances.append(copy.deepcopy(balances[1]))
            elif case=="foreign":balances[1]["mint"]=OLD
            elif case=="inflated":amount["amount"]=str(TOTAL//100+1)
            elif case=="missing":balances.pop()
            elif case=="bad key":balances[1]["accountIndex"]=True
            elif case=="prior":meta["preTokenBalances"]=[copy.deepcopy(balances[1])]
            elif case=="unmarked curve":balances[0]["owner"]=OWNER
            elif case=="spoofed vault":balances[1]["owner"]=balances[0]["owner"]
            elif case=="no curve":balances.pop(0)
            elif case=="stale signer":msg["accountKeys"][0]["signer"]=False
            elif case=="unbalanced transfer":moved["tokenAmount"]["amount"]="999"
            elif case=="new destination":moved["destination"]=address(88)
            elif case=="second issuance":init["instructions"].insert(2,copy.deepcopy(init["instructions"][1]))
            elif case=="supply shift":
                minted["amount"]=str(TOTAL-1)
                balances[0]["uiTokenAmount"]["amount"]=str(TOTAL-TOTAL//100-1)
            elif case=="omitted ownership":balances[1].pop("owner")
            elif case=="mislabelled program":balances[1]["programId"]=TOKEN_PROGRAM
            elif case=="no immutable mint":init["instructions"].pop()
            else:self.fail(case)
            with self.subTest(case=case):
                self.assertIsNone(measure(tx,p))

    def test_wrong_instruction_or_authority(self):
        for case in ("mint authority","token recipient","set authority","restore",
                     "unchecked transfer","wrong source","wrong curve","wrong parent",
                     "unchecked mode","foreign burn","delegation","unknown instruction",
                     "reordered","inner layer","malformed","bad mint"):
            tx,p,_=fixture()
            init,transfer=tx["meta"]["innerInstructions"]
            steps=init["instructions"]
            mint_info=steps[1]["parsed"]["info"]
            revoke=steps[2]["parsed"]["info"]
            paid=transfer["instructions"][0]
            moved=paid["parsed"]["info"]
            if case=="mint authority":mint_info["mintAuthority"]=OWNER
            elif case=="token recipient":mint_info["account"]=address(22)
            elif case=="set authority":revoke['authorityType']="freezeAccount"
            elif case=="restore":revoke["newAuthority"]=OWNER
            elif case=="unchecked transfer":paid["parsed"]["type"]="transfer"
            elif case=="wrong source":moved["source"]=address(22)
            elif case=="wrong curve":moved["authority"]=address(22)
            elif case=="wrong parent":tx["transaction"]["message"]["instructions"][1]["programId"]=address(33)
            elif case=="unchecked mode":paid["parsed"]["type"]="transferCheckedWithFee"
            elif case=="foreign burn":steps.append(dict(programId=TOKEN_PROGRAM,parsed=dict(type="burn",info=dict(account=address(44)))))
            elif case=="delegation":steps.append(dict(programId=TOKEN_2022,parsed=dict(type="approve",info=dict(owner=OWNER))))
            elif case=="unknown instruction":steps.append(dict(programId=TOKEN_2022,parsed=dict(type="newInstruction",info={})))
            elif case=="reordered":steps[1],steps[2]=steps[2],steps[1]
            elif case=="inner layer":steps[1]["stackHeight"]=3
            elif case=="malformed":steps[1].pop("parsed")
            elif case=="bad mint":moved["mint"]=OLD
            else:self.fail(case)
            with self.subTest(case=case):
                self.assertIsNone(measure(tx,p))

    def test_scope_and_clock(self):
        tx,p,c=fixture()
        for i,bad in enumerate([OLD,_pool(USDC),USDC,OWNER,stamp(WHEN+301)]):
            alt=replace(p,scope=(*p.scope[:i],bad,*p.scope[i+1:]))
            self.assertIsNone(measure(tx,alt))
        for kwargs in ({"signer":address(8)},{"signature":sig(8)},
                       {"slot":True},{"slot":3},{"block_time":WHEN-1}):
            self.assertIsNone(measure(tx,replace(p,**kwargs)))
        self.assertIsNone(measure({},p))
        self.assertIsNone(measure(None,p))
        self.assertIsNone(measure(tx,None))
        self.assertEqual(screen(c,None,NOW),"UNKNOWN")

    def test_retain_all_vetoes_and_no_rebinding(self):
        tx,p,c=fixture()
        proof=measure(tx,p)
        self.assertEqual(screen(c,proof,NOW),"SCREEN_CLEAR")
        for fields in (dict(dev_rugs=1),dict(dev_dumps=1),dict(dev_dumps=False),
                       dict(dev_rugs=-1),dict(dev_rugs="0"),dict(top10_pct=50),
                       dict(mint_disabled=False),dict(freeze_disabled=False),
                       dict(contract_safe=False),dict(lp_locked_pct=20),
                       dict(sale_at=None),dict(migration_at=NOW-91),
                       dict(migration_verified=False),dict(audit_at=NOW-601),
                       dict(pair=_pool(USDC)),dict(mint=OLD),dict(creator=p.scope[3]),
                       dict(creator=address(11)),dict(quote_mint=USDC),dict(token_program=TOKEN_PROGRAM),
                       dict(dex_id="raydium"),dict(source="mock")):
            with self.subTest(fields=fields):
                self.assertNotEqual(screen(replace(c,**fields),proof,NOW),"SCREEN_CLEAR")
        self.assertNotEqual(screen(c,proof,NOW+121),"SCREEN_CLEAR")
        for cap in (0,101,False,True,0.1):
            self.assertEqual(screen(c,proof,NOW,cap_bps=cap),"UNKNOWN")

    def test_history_warnings_cannot_be_dismissed_as_missing(self):
        tx,p,c=fixture()
        allocation=measure(tx,p)
        for msg in ("unexplained creator token outflow", "new status", "unknown",
                    "creator transactions verified 999/2", "creator transactions verified 0/0",
                    "creator transactions verified 43/153, unresolved authority or ownership change",
                    "creator identity conflicts with launch index", "unverified",
                    "current signed mint creation could not be verified", "", None):
            self.assertEqual(screen(replace(c,dev_status=msg),allocation,NOW),"UNKNOWN")
        for msg in ("creator transactions verified 2/100", "creator transaction check pending, 2/100 verified",
                    "creator transactions verified 2/1000, extended public review"):
            self.assertEqual(screen(replace(c,dev_status=msg),allocation,NOW),"SCREEN_CLEAR")

    def test_allocation_does_not_rewrite_existing_votes(self):
        # A positive history is outside the scope of every measurement here.
        from agents.proof import dev_complete
        tx,p,c=fixture()
        self.assertFalse(dev_complete(c,NOW))
        value=measure(tx,p)
        self.assertEqual(screen(c,value,NOW),"SCREEN_CLEAR")
        self.assertFalse(dev_complete(c,NOW))
        prior=replace(c,dev_at=NOW,dev_dumps=0,dev_rugs=0,dev_prior_launches=1)
        self.assertEqual(screen(prior,value,NOW),"HISTORY_AVAILABLE")
        self.assertEqual(screen(replace(prior,dev_rugs=1),value,NOW),"BLOCKED")

if __name__=="__main__":
    unittest.main()
