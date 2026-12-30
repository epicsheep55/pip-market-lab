"""Disjoint accuracy display and downloadable rows, calculated from the saved price tests."""
from forecast_check import checked,utc,ROOT,OPEN,END,fail_unless
from records import load

def sets():
    yield checked("initial")
    for k in ("fixed","fixed-3","fixed-2","fixed-1"):
        if (ROOT/("score-"+k+".json")).is_file():
            yield checked(k)
            return

def panel():
    return [{k:v for k,v in z.items()if k not in ("reviews","inputs")}for z in sets()]
def pct(x):return "—"if x is None else f"{100*x:.1f}%"
def num(x):return "—"if x is None else f"{x:.4f}"

def brief(z):
    c=z["cash"]
    p=z["green"]
    n=z["subsets"]["green_50"]
    if not c["n"]:return "No first purchase in this comparison had a complete outcome."
    phase="earlier"if z["stage"]=="initial"else"later"
    last=(f"Of the {n['priced']} priced cases with a better-than-even chance of a favorable price move, "
         f"{n['wins']} were positive after costs.")if n['priced']else"There were no priced cases with a favorable forecast above 50%."
    return (f"In the {phase} price comparison, {p['hits']} of {p['n']} one-hour observations had a favorable price outcome. "
        f"The $8 shared-account model left more spendable cash in {c['hits']} of {c['n']} matched cases. "+last)

def notes(stats):
    lines=["# Was Time Machine more accurate?","",
       "Each case is one token and one hour. The favorable-price forecast and the chance of a gain after costs answer different questions. "
       "These are price exercises on four preselected pools. Eligibility to trade and actual routes remain unverified.",
       "", "## Outcomes",""]
    for z in stats:
        lines.extend([brief(z),""])
    lines+=["The cash comparison starts each case separately with the shared wrapped SOL setup paid from the same $8. "
           "It keeps both deposits tied up, pays the extra setup allowance and places the shared account outside the individual token stop. "
           "A real loss could be greater. The scorecard uses a fixed $62 SOL assumption and historical price ratios. The price exercise uses the calculator’s own 20% target and 15% stop. It ignores costs. "
           "Missing outcomes are excluded from all three scores for each question.","",
           "## Forecast accuracy","",
           "| Sample | Question | Matched | Mean estimate | Observed | Time Machine error | Earlier frequency error | Fixed error |",
           "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for z in stats:
        phase="Earlier"if z["stage"]=="initial"else"Later"
        for k,title in (("green","Favorable price"),("cash","Positive after costs")):
            r=z[k]
            lines.append(f"| {phase} | {title} | {r['n']} | {pct(r['expected'])} | {pct(r['realized'])} | "
                       f"{num(r['calculator'])} | {num(r['history'])} | {num(r['fixed'])} |")
    lines+=["","The [Brier score](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.brier_score_loss.html) "
         "averages squared probability errors. Smaller values are better on the same cases. Earlier frequency uses only prior non-overlapping observations. "
         "For the price test the fixed forecast is 50%. For the cash test it is zero positive returns. Infrequent gains can make that forecast difficult to beat. "
         "An accurate probability is still insufficient to show a positive average dollar return.","",
         "## Coverage",""]
    for z in stats:
        lines.append(f"- {utc(z['start'])} to {utc(z['end'])} UTC. {z['potential']} possible cases, {z['gaps']} with insufficient inputs for the initial forecast, "
           f"{z['green']['missing']} further missing price outcomes and {z['cash']['missing']} missing cash outcomes out of {z['count']} forecasts. "
           f"Complete four-pool input set {'available'if z['complete']else'unavailable'}.")
    if len(stats)==1:lines.extend(["",f"The separate later scorecard runs from {utc(OPEN)} to {utc(END)}. No completed comparison for that interval is in this snapshot."])
    lines+=["","Do not add results across these cases or treat them as independent trades. The earlier sample influenced development. "
       "The later scorecard excludes the first, already underway hour of the other hourly comparison. Only the most recent scored stage is shown.",
       "","[Source rows](Forecast-check.csv) · [Study rules](Protocol.md) · [Price verdicts](Hourly-verdicts.txt)"]
    return "\n".join(lines)

def files(d,table,encode):
    fail_unless(panel()==d["scores"],"hourly score input changed")
    pools=list(sets())
    rows=[dict(period=z["stage"],utc=utc(x["stamp"]),**{k:v for k,v in x.items()if k not in("mint","stamp")})
           for z in pools for x in z["reviews"]]
    return {"Forecast-check.csv":table(rows),"Forecast-check.md":encode(notes(panel()))},pools
