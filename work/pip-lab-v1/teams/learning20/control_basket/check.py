"""Cross-check sealed summaries, enumerate rank completions, test own study on fixtures."""
import contextlib, copy, hashlib, io, itertools, json, runpy, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
def check(x):
    if not x:
        raise ValueError("cross-check failed")
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def by_summary(group,rows,result):
    standard = [r for r in rows if r["group"]==group and r["scenario"]=="standard"]
    def order(phase):
        return sorted([r for r in standard if r["phase"]==phase and r["net"] is not None],
                      key=lambda r:(-r["net"],r["id"]))
    before,after = order("validation"),order("later")
    order1,order2 = [[r["id"] for r in period] for period in [before,after]]
    leader = order1[0]
    check(len(before)==12 and before[0]["end"]+"-01T00:00:00Z"==result["chosen_at_utc"])
    check(result["selected_id"]==leader)
    check(all(r["start"]==before[0]["end"] for r in after))
    missing = sorted(set(order1)-set(order2))
    check(missing==result["missing_later_ids"])
    position = order2.index(leader)+1
    check([position,position+len(missing)]==result["later_rank_bounds"])
    for phase,case,key in (("validation","standard","validation"),("later","standard","later"),
                            ("later","stress","later_stress")):
        match,=[r for r in rows if (r["group"],r["phase"],r["scenario"],r["id"])==(group,phase,case,leader)]
        check(all(result[key][f]==match[f] for f in ("net","hold_sol","without_best")))
        check(result[key]["sales"]==match["n"])
    # Count inversions by index in the original ordering. Known nets are all distinct.
    check(all(len(set(r["net"] for r in period))==len(period) for period in (before,after)))
    index = {i:k for k,i in enumerate(order1)}
    def preserved(order):
        return sum(index[i]<index[j] for i,j in itertools.combinations(order,2))
    pairs = result["pair_orders"]
    known = len(order2)*(len(order2)-1)//2
    check(pairs["preserved"]==preserved(order2) and pairs["reversed"]==known-preserved(order2))
    check(pairs["unknown"]==66-known and pairs["tied"]==0)
    if not missing:
        check(result["hindsight_only"]["advantage_over_locked"]==after[0]["net"]-after[position-1]["net"])
    else:
        check(result["hindsight_only"] is None)
    low,high,count = 66,0,0
    rank_min,rank_max = 12,0
    for slots in itertools.permutations(range(12),len(missing)):
        fill = dict(zip(slots,missing))
        it=iter(order2)
        complete = [fill[x] if x in fill else next(it) for x in range(12)]
        n = preserved(complete)
        low,high,count = min(n,low),max(n,high),count+1
        pos=complete.index(leader)+1
        rank_min,rank_max=min(rank_min,pos),max(rank_max,pos)
    check([rank_min,rank_max]==result["later_rank_bounds"])
    check(pairs["strict_preservation_bounds"][0]<=low<=high<=pairs["strict_preservation_bounds"][1])
    check(count==({"majors":1,"solana":95040}[group]))
    return dict(validation_order=order1,later_known_order=order2,strict_rank_completions=count,
                possible_preserved_strict_order_range=[low,high],rank_range=[rank_min,rank_max])

def fixtures(study):
    earlier={i:i for i in range(1,13)}
    choose,rank = study["choose"],study["rank_range"]
    checks = {"tie_uses_lower_id":choose(earlier|{4:12})==4,
              "incomplete_earlier":choose(earlier|{1:None}) is None,
              "missing_row_earlier":choose({k:v for k,v in earlier.items() if k!=2}) is None,
              "missing_leader":rank(earlier|{12:None},12)==[None,None],
              "missing_rival":rank(earlier|{1:None},12)==[1,2],
              "reverse_all":study["pair_orders"](earlier,{k:-v for k,v in earlier.items()})["reversed"]==66}
    paths={(p,c,i):dict(net=i,hold_sol=0,sales=101,without_best=i-1,missing_exit=False)
           for p in ("validation","later") for c in ("standard","stress") for i in earlier}
    def decision(history):
        return study["analyze"](history,list(range(1,13)),["2025-01","2025-08","2026-02","2026-08"])
    first=decision(paths)
    reversed_paths=copy.deepcopy(paths)
    for key,row in reversed_paths.items():
        if key[0]=="later": row["net"]=-row["net"]
    checks["future_changes_score_only"]=(first["selected_id"]==decision(reversed_paths)["selected_id"]==12
             and first["joint_claim"]=="passed" and decision(reversed_paths)["joint_claim"]=="rejected")
    for key,row in reversed_paths.items():
        if key[0]=="later":
            row.update(net=None,without_best=None,missing_exit=True)
    removed=decision(reversed_paths)
    checks["future_removed"]=(removed["selected_id"]==12 and removed["joint_claim"]=="unknown")
    # Tamper with a real copy in memory, never the source ledger.
    arm=json.loads((LAB/"run01/arm-01.json").read_bytes())["books"]["majors"]
    book,=[b for b in arm["outcomes"] if b["phase"]=="validation" and b["scenario"]=="standard"]
    meta=json.loads((LAB/"inputs/majors.json").read_bytes())
    tape=(LAB/"inputs/majors.bin").read_bytes()
    for index,value,name in [(3,study["ts"](book["end"]),"settlement_at_later_boundary"),
                             (5,420000,"wrong_ticket"),(7,0,"wrong_net")]:
        bad=copy.deepcopy(book)
        check(bad["trades"][-1][index]!=value)
        bad["trades"][-1][index]=value
        try:
            study["check_book"](bad,1,bad["start"],bad["end"],arm["duration"],"standard",meta,tape)
        except ValueError:
            checks[name]=True
        else:
            checks[name]=False
    check(all(checks.values()))
    return checks

if __name__=="__main__":
    check(sys.version_info[:2]==(3,12))
    answer=json.loads((HERE/"Results.json").read_bytes())
    check(digest(HERE/"Bounds-plan.md")=="58d9467e044d859b99bf76f41b00379aa320c3df38c40784b356ea8ed62cf340")
    check(digest(LAB/"run01/outcomes.json")=="01ae3c4c1905c2eaf96897c562fcb1ad9a0ad4fc260c80b824b34848256e415b")
    rows=json.loads((LAB/"run01/outcomes.json").read_bytes())
    check(len(rows)==216)
    out={g:by_summary(g,rows,answer[g]) for g in ("majors","solana")}
    study=runpy.run_path(str(HERE/"study.py"))
    with contextlib.redirect_stdout(io.StringIO()) as stream:
        study["main"]()
    check(json.loads(stream.getvalue())==answer)
    out.update(fixtures=fixtures(study),study_reproduced=True,summary_crosscheck=True,
               sha256={f:digest(HERE/f) for f in ("Bounds-plan.md","Results.json","check.py")})
    print(json.dumps(out,indent=2,sort_keys=True))
