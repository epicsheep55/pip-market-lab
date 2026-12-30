"""Private comparison of adjacent manually supplied observations. Offline only."""
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from independent import rules, ledger
import model
import run
from pages import need, Stop, digest, encode, ms

def diagnostics(obs):
    if not obs:
        return None
    screening = rules.screen(obs["rows"],obs["status"]=="complete")
    need(screening==obs["screen"],"independent_screen")
    times = [p["sync"] for p in obs["pages"] if p["sync"] is not None]
    return dict(status=obs["status"],source_ms=obs["finish"]-obs["begin"],
        attempted=obs["attempted"],pages=len(obs["pages"]),
        oldest_ms=obs["finish"]-min(times) if times else None,
        newest_ms=obs["finish"]-max(times) if times else None,
        unsynced=len(obs["pages"])-len(times),
        sync_span_ms=max(times)-min(times) if times else None,
        halt=obs["halted"],screen=screening)

def total(values):
    return tuple(sum(xs,Fraction()) for xs in zip(*values,strict=True)) if values else (Fraction(),)*3

def recap(results,pairs):
    out = {}
    complete = {k:{} for k in model.ARMS}
    for arm in model.ARMS:
        names = defaultdict(list)
        all_legs = []
        sales = omits = decisions = 0
        for (a,b),(src,dst) in pairs.items():
            data = results[a+"-"+b][arm]
            decisions += data["slots"]
            sales += data["priced"]
            omits += int(data["state"] in ("incomplete","unknown"))
            legs = []
            for leg in data["legs"]:
                if leg["status"] != "matched": continue
                i = leg["id"]
                vals = model.amounts(Fraction(dst[i]["price"]) / Fraction(src[i]["price"]))
                need(all(model.money(vals)[n]==leg[n] for n in model.COSTS),"leg_money")
                names[i].append(vals)
                legs.append(vals)
                all_legs.append(vals)
            if data["state"] in ("observed","idle"):
                complete[arm][a,b] = total(legs)
                need(all(model.money(total(legs))[n]==data[n] for n in model.COSTS),"total_money")
        actual = total(all_legs)
        top = sorted(((i,total(vals)) for i,vals in names.items()),key=lambda x:(-x[1][1],int(x[0])))
        def entry(x):
            i,v = x
            return dict(id=i,matched=len(names[i]),**model.money(v))
        positive = [x for x in top if x[1][1] > 0]
        negative = [x for x in top if x[1][1] < 0]
        less_best = tuple(a-b for a,b in zip(actual,positive[0][1])) if positive else actual
        out[arm] = dict(periods=len(pairs),fully_priced_or_idle=len(complete[arm]),
            states=dict(Counter(period[arm]["state"] for period in results.values())),
            slots=decisions,matched=sales,missing=decisions-sales,distinct_matched=len(names),
            complete_sequence=model.money(None if omits or not pairs else actual),
            matched_only=model.money(actual if sales else None),
            contributors=[entry(x) for x in positive[:3]],
            detractors=[entry(x) for x in negative[-1:-4:-1]],
            matched_without_best_id=model.money(less_best if sales else None))
    paired = {}
    for other in ("liquid","core"):
        same = sorted(complete[other].keys() & complete["broad"].keys())
        vals = [tuple(x-y for x,y in zip(complete["broad"][p],complete[other][p])) for p in same]
        paired["broad_minus_"+other] = dict(pairs=len(same),excluded=len(pairs)-len(same),
            more_after_20=sum(v[1]>0 for v in vals),more_after_50=sum(v[2]>0 for v in vals),
            difference=model.money(total(vals) if vals else None))
    return out,paired

def analyze(history,cut):
    slots,visits = history["slots"][:cut],history["visits"][:cut]
    observed = {s:diagnostics(v) for s,v in zip(slots,visits,strict=True)}
    results,pairs = {},{}
    for idx,(a,b) in enumerate(zip(slots,slots[1:])):
        x,y = visits[idx:idx+2]
        result = model.compare(x,y)
        need(result==rules.compare(x,y),"independent_prices")
        results[a+"-"+b]=result
        pairs[a,b]=tuple(model.inspect(z["rows"])[0] if z else {} for z in (x,y))
    summary,paired = recap(results,pairs)
    need(ledger.crosscheck(history,cut,summary,paired),"independent_cumulative")
    return dict(schedule=history["schedule"],head=history["head"],halt=history["halted"],
        attribution=run.HREF,reference="USD unit illustration only. No votes, executable orders or deposits.",
        slots=slots,visits=observed,pairs=results,summary=summary,paired=paired,
        cash_baseline="0.000000",independent_agreement=True)

def measure(head,final):
    h=run.history()
    need(head==h["head"],"head")
    need(ledger.validate(h),"independent_chronology")
    n=len(h["slots"])
    cut=max((i+1 for i,(s,v) in enumerate(zip(h["slots"],h["visits"]))
               if v or h["halted"] or ms()>=run.clock(s)+run.WIDTH),default=0)
    need(cut and (not final or cut==n),"pending")
    return analyze(h,cut)

def main(argv):
    run.isolated()
    need(len(argv)==2 and argv[0] in ("preview","final"),"offline_preview_or_final")
    final=argv[0]=="final"
    obj=measure(argv[1],final)
    print(run.HREF)
    if final:
        if run.full("Final.json").exists():
            need(run.raw("Final.json")==encode(obj),"changed")
        else:
            run.save("Final.json",obj)
    print(argv[0],digest(encode(obj)),"slots",len(obj["slots"]),"halt",obj["halt"],
          "independently_reconstructed",obj["independent_agreement"])
    for s,y in obj["summary"].items():
        print(s,"matched",y["matched"],"of",y["slots"],"sequence",
            y["complete_sequence"]["net20"],y["complete_sequence"]["net50"])
    print("paired_difference",encode(obj["paired"]).decode().strip())

if __name__=="__main__":
    try:
        main(sys.argv[1:])
    except (Stop,TypeError,OSError,ValueError,KeyError) as exc:
        raise SystemExit("Local check stopped. "+(str(exc) if isinstance(exc,Stop) else type(exc).__name__)) from None
