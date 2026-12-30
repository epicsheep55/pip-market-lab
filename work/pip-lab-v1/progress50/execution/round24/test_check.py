"""Anonymous synthetic rows only. No file from the sample folder is opened here."""
import json
from pathlib import Path
import sys
assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
assert sys.flags.isolated and sys.flags.no_site
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check as c
sys.path.pop(0)


def records(offsets=(90,210,330)):
    return [dict(i=i,at=c.START+n,cycle=i+1,asset=1,pool=2,migration_at=c.START+n-90,
                 dex=True,confirmed=True,source=True,same_mint=True,same_pool=True,covered=True,
                 migration=True,rug=True,macro=True,veto=False,quote=True,amount=500000)
            for i,n in enumerate(offsets)]


def encode(rows):
    return json.dumps(rows,separators=(",",":")).encode()


def run():
    passed = []
    def ok(name,test):
        assert test and name not in passed,name
        passed.append(name)
    def read(rows):
        result = c.evaluate(encode(rows))
        assert not result["approval_granted"] and result["forward_trades"]==0
        return result
    def invalid(name,raw):
        try:
            c.evaluate(raw)
        except ValueError:
            ok(name,True)
        else:
            raise AssertionError(name)
    a = read(records())
    ok("inclusive freshness and coverage",a["coverage"]["ok"] and a["exact50"]==[0,1,2]
       and a["mature"]==3 and a["mature_distinct_pools"]==1 and a["first"]==0)
    rows = records((210,90,330))
    rows[0]["amount"]=499999
    rows[2]["amount"]=500001
    a = read(rows)
    ok("file order over amount and time",a["first"]==0 and not a["chosen_exact50"]
       and a["exact50"]==[1] and a["coverage"]["time_reversals"]==1)
    rows[0].update(quote=False,amount=None)
    a = read(rows)
    ok("quote independent of market",a["first"]==0 and a["qualifying_quoted"]==2)
    rows=records()
    rows[0]["migration_at"]=rows[0]["at"]
    ok("zero migration age",read(rows)["first"]==0)
    for k in c.MARKET+c.VOTES+("veto",):
        rows=records()
        rows[0][k]=k=="veto"
        a=read(rows)
        ok(k,a["first"]==1 and a["mature"]==(2 if k in c.MARKET else 3)
           and a["rejected"]==1 and a["qualifying"]==a["exact50"]==[1,2])
    for k,v in (("missing",None),("future",c.START+90.000001),("stale",c.START-.000001)):
        rows=records()
        rows[0]["migration_at"]=v
        ok(k,read(rows)["mature"]==2)
    rows=records()
    rows[0]["pool"]=1
    ok("distinct identities",read(rows)["first"]==1)
    for item in rows:
        item.update(veto=True,macro=False)
    a=read(rows)
    ok("no match",a["first"] is None and a["outcome"]=="no match" and a["exact50"]==[])
    for name,offsets in (("missing start",(90.000001,210,330)),("missing end",(90,210,329.999999)),
                         ("interior gap",(90,210.000001,330)),("empty",())):
        a=read(records(offsets))
        ok(name,a["first"] is None and a["outcome"]=="missing coverage")
    ok("start included",read(records((0,90,210,330)))["first"]==0)
    invalid("end excluded",encode(records((90,210,330,420))))
    for k,v in (("i",2),("cycle",2),("asset",0),("pool",4),("amount",True),("at",True),
                ("source",1),("quote",False),("extra",1),("veto",None),("migration_at",float("nan"))):
        rows=records()
        rows[0][k]=v
        invalid("invalid "+k,encode(rows))
    invalid("duplicate JSON",encode(records()).replace(b'"i":0',b'"i":0,"i":0',1))
    rows=records()
    del rows[0]["macro"]
    invalid("missing field",encode(rows))
    print(json.dumps(dict(synthetic_checks_passed=len(passed),observations=0)))


if __name__=="__main__":
    run()
