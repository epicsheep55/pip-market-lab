"""Cross-quote coverage certificates. Counts only, no prices or ranking changes."""
from pathlib import Path
from hashlib import sha256
import json

RELEASED = [["floors-18.json","3aaddc04321a92fd9035026109928f074712826a8e7ed20a90884c67d413feff"],["floors-20.json","97dcf39daf865154b487c5839c9a914125757f12e0562021367206ebb0aefb4d"]]
VOTES = frozenset("ai defi gaming infrastructure majors memes networks payments scaling".split())


def population(f,n):
    assert f["n"] == n and not f["missed"] and f["before_ready"]==n
    total = f["all"]
    assert total["slots"]==len(f["by_slot"])==n
    assert sum(x["obs"] for x in f["by_slot"])==total["obs"]
    assert all(x["slots"]==1 and x["obs"]==x["assets"]==x["pairs"]
               for x in f["by_slot"]), "unresolved simultaneous pair overlap"
    assert set(f["by_quote"])=={"USDC","USDT"}
    usd,stable = (f["by_quote"][k] for k in ("USDT","USDC"))
    assert usd["obs"]+stable["obs"]==total["obs"]
    assert usd["assets"]==usd["pairs"]==total["assets"]
    assert stable["pairs"]==stable["assets"]==total["pairs"]-total["assets"]
    assert total["obs"]==total["above"] and total["minimum"]>.82
    teams = f["by_team"]
    assert set(teams)==VOTES|{"other","stable"}
    # Additivity of unique bases means the team sets do not overlap.
    for field in ("obs","assets","pairs"):
        for selected,key in ((VOTES,"voting"),({"other","stable"},"tracking"),(teams.keys(),"all")):
            assert sum(teams[c][field] for c in selected)==f[key][field]
    assert f["voting"]["above"]==f["voting"]["obs"]
    assert f["flagged"]["minimum"]==5 and f["flagged"]["obs"]==f["flagged"]["above"]
    persistent = {}
    for t,x in teams.items():
        dual = x["pairs"]-x["assets"]
        absent = n*x["assets"]-x["obs"]
        persistent[t]=(max(0,x["assets"]-absent),max(0,x["assets"]-absent-dual))
    continuous = [sum(persistent[t][j] for t in VOTES) for j in (0,1)]
    assert stable["slots"]==n
    max_universal_usdt = min(x["obs"] for x in f["by_slot"])-1
    lower = {}
    for lag in (1,2,3,5):
        proof = {}
        for team,x in teams.items():
            dual = x["pairs"]-x["assets"]
            missing = n*x["assets"]-x["obs"]
            assert missing>=0 and dual>=0
            # To avoid a cross-quote pair within lag starts, each dual code
            # requires at least lag unavailable base/start cells of its own.
            bound = max(0,dual-missing//lag)
            if bound:
                proof[team]=bound
        lower[str(lag)] = proof
    return {"obs":total["obs"],"voting":f["voting"]["obs"],
            "flagged":f["flagged"]["obs"], "base_codes":total["assets"],
            "observed_both_quotes":stable["assets"],"both_quotes_same_start":0,
            "cross_quote_base_lower_by_lag":lower,
            "persistent_voting_code_lower":continuous[0],
            "persistent_voting_usdt_lower":continuous[1],
            "persistent_usdt_ceiling":max_universal_usdt}


def contrast(old,f):
    a,b = population(old,18),population(f,20)
    assert old["by_slot"]==f["by_slot"][:18]
    assert a["base_codes"]==b["base_codes"]
    additions = {}
    windows = {}
    for team,second in f["by_team"].items():
        first = old["by_team"][team]
        assert first["assets"]==second["assets"]
        diff = second["pairs"]-first["pairs"]
        assert diff>=0
        if diff:
            additions[team]=diff
        r = second["obs"]-first["obs"]
        windows[team]=(max(0,r-second["assets"]),r//2)
    assert f["by_quote"]["USDC"]["minimum_rows"]==old["by_quote"]["USDC"]["minimum_rows"]==2
    assert all(x["minimum"] in (1,5) for p in (old,f)
               for x in p["by_quote"]["USDC"]["tiers"])
    assert sum(additions.values())==b["observed_both_quotes"]-a["observed_both_quotes"]
    assert set(additions)<=VOTES
    ranges = {group:[sum(windows[k][j] for k in members) for j in (0,1)]
              for group,members in (("voting",VOTES),("tracking",{"stable","other"}))}
    total_cap = min(s["obs"] for s in f["by_slot"][-2:])
    for kind,other in (("voting","tracking"),("tracking","voting")):
        ranges[kind][1] = min(ranges[kind][1], total_cap-ranges[other][0])
    return dict(releases=RELEASED,earlier=a,later=b,new_usdc_pairs=additions,
                new_pair_minimum=5,last_two_shared_codes_per_team=windows,
                last_two_shared_code_bounds=ranges)


def verify():
    docs=[]
    for n,(name,digest) in zip((18,20),RELEASED,strict=True):
        assert name==f"floors-{n}.json"
        raw=(Path(__file__).resolve().parents[1]/"architecture"/"handoffs"/name).read_bytes()
        assert sha256(raw).hexdigest()==digest
        docs.append(json.loads(raw.decode("utf-8-sig")))
    return contrast(*docs)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
