"""Boundary tests and independently summed slot identities for the PIP-171 lead."""
from fractions import Fraction
from study import (HERE, COSTS, START, EARLY, LATE, SMALL, NORMAL, Lot, ticket,
                   reserve, target, amount, run, replay, validate, check, digest, seal)


def tests():
    seen = []
    def expect(label, ok):
        check(ok,label)
        seen.append(label)
    for name,(rate,fee) in COSTS.items():
        for principal in (SMALL,NORMAL):
            edge = 10*(principal+2*fee)
            expect(name+str(principal)+" exact",
                ticket(edge,principal,fee,True)==principal and
                ticket(edge-1,principal,fee,True)==0)
            expect(name+str(principal)+" cents",ticket(edge-1,principal,fee,False)==
                   (0 if principal==SMALL else principal-10000))
            p,r,g = amount(principal,Fraction(17,20),name)
            expect(name+str(principal)+" friction",g==principal*85//100 and p==principal+fee and
                   r+fee==principal*85*(10000-rate)**2//10**10)
    for b in [EARLY,LATE]:
        expect(str(b)+" carry", [reserve(b+i,b) for i in range(-1,5)]==[0,0,0,1,1,2])
    expect("zero peak",target(START,EARLY,True)==NORMAL)
    expect("equality",target(EARLY+50,EARLY+101,True)==SMALL and target(EARLY+51,EARLY+101,True)==NORMAL)
    expect("brake independent",target(START,LATE,False)==NORMAL and target(START,LATE,True)==SMALL)
    def lot(i,ratio):
        return Lot("EXAMPLE",str(i),str(i),Fraction(ratio),NORMAL,0,0,"test")
    def reject(label,examples):
        try:
            validate(examples,"standard")
        except ValueError as error:
            expect(label,label in str(error))
        else:
            raise ValueError("Accepted invalid record "+label)
    reject("Missing price",[lot(1,0)])
    reject("Settlement disagreement",[lot(1,1)])
    reject("Overlapping",[Lot("EXAMPLE","2","1",Fraction(1),NORMAL,0,0,"test")])
    dummy = dict(hold_total=None)
    cases = [lot(1,"1.5"),lot(2,"0.5"),lot(3,"1.10"),lot(4,"1.7")]
    account,events = replay("btc","standard","fixture","early_brake",cases,dummy,0)
    expect("loss and partial recovery never contribute",
           events[0]["core"]==events[1]["core"]==events[2]["core"]>0)
    expect("only previously settled",events[1]["stake"]==NORMAL and events[2]["stake"]==SMALL)
    expect("missing comparator",account["vs_hold"] is None)
    truncated = replay("btc","standard","fixture","early_brake",cases[:3],dummy,0)[1]
    expect("prefix stability",truncated==events[:3])
    crashes = [lot(i,f"1/1000") for i in range(1,9)] + [lot(9,"999")]
    halted,rows = replay("majors","stress","fixture","none",crashes,dummy,0)
    expect("no free restart",halted["halted"]==1 and rows[-1]["status"]=="halt" and
           rows[-1]["total"]==rows[-2]["total"] and rows[-1]["received"] is None)
    return seen


def audit():
    seen = tests()
    accounts,ledger = run()
    key = ("source","cost","variant","arm")
    def index(r):
        return tuple(r[k] for k in key)
    grouped = {index(r):[] for r in accounts}
    for row in ledger:
        grouped[index(row)].append(row)
    for account in accounts:
        rows = grouped[index(account)]
        settled = [START]
        for row in rows:
            check(row["before"]==settled[-1],"Continuity")
            check(row["prior_growth"]+row["prior_core"]==row["before"],"Opening allocation")
            check(row["total"]==row["core"]+row["growth"],"Closing allocation")
            check(row["core"]==row["prior_core"]+row["transfer"],"Locked totals")
            settled.append(settled[-1]+(row["net"] or 0))
            check(settled[-1]==row["total"],"Cash identity")
        check(max(max(settled[:i+1])-v for i,v in enumerate(settled))==account["draw"],"Drawdown")
        check(max(settled)==account["peak"] and min(settled)==account["minimum"],"Extrema")
        if account["first_lock"]:
            start = next(r["slot"] for r in rows if r["transfer"]>0)
            later = settled[start:]
            check(min(later)==account["after_min"] and later[-1]-later[0]==account["after_net"],"Post-lock")
            check(max(max(later[:i+1])-v for i,v in enumerate(later))==account["after_draw"],"Post draw")
    seal(HERE/"Checks.json",dict(results=digest(HERE/"Results.json"),tested=seen,
            settled_paths=len(accounts),slots=len(ledger)))
    print(len(seen),"boundary and failure tests passed.")


if __name__=="__main__":
    audit()
