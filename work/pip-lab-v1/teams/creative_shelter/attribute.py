"""Post-score identities only. Read frozen released CSVs. Never recalculate forecasts."""
from collections import defaultdict
from freeze import HERE, check, digest, read, seal
from study import records, output


def run():
    results = read(HERE/"Results.json")["sealed"]
    sources = [("Accounts.csv","accounts"),("Ledger.csv","ledger")]
    for file,key in sources:
        check(digest(HERE/file)==results[key]["sha256"],"Unreleased ledger")
    key = lambda r: (r["source"],r["cost"],r["arm"])
    targets = {key(r):r for r in records(HERE/"Accounts.csv") if r["variant"]=="full"}
    paths = defaultdict(list)
    for r in records(HERE/"Ledger.csv"):
        if r["variant"]=="full":
            paths[key(r)].append(r)
    summary,changed = [],[]
    for (src,cost,arm),current in paths.items():
        if arm=="none":
            continue
        reference = "brake" if arm=="early_brake" else "none"
        obj,base = targets[src,cost,arm],targets[src,cost,reference]
        context = dict(source=src,cost=cost,arm=arm,reference=reference)
        differences = []
        for row,comp in zip(current,paths[src,cost,reference],strict=True):
            for name in ("symbol","entry","exit","slot","status"):
                check(row[name]==comp[name] and row["status"]=="sale","Different schedule")
            diff = int(row["net"])-int(comp["net"])
            if row["stake"]==comp["stake"]:
                check(diff==0,"Equal tickets must return the same net")
                continue
            differences.append(dict(**context,slot=row["slot"],symbol=row["symbol"],
              entry=row["entry"],exit=row["exit"],original_stake=comp["stake"],new_stake=row["stake"],
              original_net=comp["net"],new_net=row["net"],effect=diff))
        changed.extend(differences)
        ups = [r for r in differences if r["effect"]>0]
        downs = [r for r in differences if r["effect"]<0]
        best = max(ups,key=lambda r:r["effect"],default={})
        worst = min(downs,key=lambda r:r["effect"],default={})
        benefit = sum(r["effect"] for r in ups)
        costlier = sum(r["effect"] for r in downs)
        delta = int(obj["total"])-int(base["total"])
        less_spent = int(base["paid"])-int(obj["paid"])
        less_back = int(base["received"])-int(obj["received"])
        check(delta==less_spent-less_back==benefit+costlier, "Attribution")
        summary.append(dict(**context,changed=len(differences),better=len(ups),worse=len(downs),
                  saved=benefit,forgone=-costlier,delta=delta,less_spent=less_spent,less_back=less_back,
                  best_slot=best.get("slot"),best_effect=best.get("effect"),worst_slot=worst.get("slot"),
                  worst_effect=worst.get("effect")))
    seal(HERE/"Attribution.json", dict(scope=digest(HERE/"Attribution.md"),code=digest(HERE/"attribute.py"),
        inputs=digest(HERE/"Results.json"),summary=output("Effects.csv",summary),
        changed=output("Changed.csv",changed)))
    print("Reconciled",len(summary),"comparisons with",len(changed),"changed tickets.")


if __name__=="__main__":
    run()
