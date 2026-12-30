"""Report the registered, retrospective pattern comparisons separately from live evidence."""
from pattern_check import (ROOT,PORTIONS,STAGES,ALL,load,utc,summary,stats,credit,registered,
      common,origins,scorecard,fail_unless,db)
from statistics import mean
from publish_findings import dollars,md_table

def read():
    data=[]
    for name in STAGES:
        path=ROOT/("pattern-"+name+".json")
        if not path.is_file():continue
        row=load(path)
        fail_unless(row["name"]==name and row["design"]==registered()and row["inputs"]==origins(name),
            "Pattern design or hourly source mismatch")
        series=row["clock"]
        fail_unless(stats(series["rows"])==series["overall"]and series["summary"]==summary(series),
                    "Companion price labels")
        if name=="initial":
            fail_unless(row["reviews"]["summary"]==summary(row["reviews"]),"Initial price labels")
        else:fail_unless((series["start"],series["end"])==PORTIONS[name],"Testing period")
        data.append(row)
    fail_unless(data and data[0]["name"]=="initial","Expected earlier record")
    return data

def release_check():
    p,cal=common()
    returns={credit(r,cal["sol"]) for r in p.values()}
    fail_unless(len(returns)==1,"Single market convention")
    offset=returns.pop()
    raw=scorecard("initial")["reviews"]
    predictions=[r["expected_net"]for r in raw if r["expected_net"]is not None]
    actual=[r["net"]for r in raw if r["net"]is not None]
    return dict(n=len(predictions),credit=offset,matched=len(actual),best=max(predictions),
        conditional_best=max(predictions)+offset,without=mean(actual),with_credit=mean(actual)+offset,
        wins=sum(x>0 for x in actual),released_wins=sum(x+offset>0 for x in actual))

def panel(data=None):
    group=data or read()
    votes=group[0]["reviews"]
    accepted=[r for r in votes["votes"]if r["selected"]]
    chosen=[r for r in votes["costs"]if r["fit"]]
    first=min((r for r in votes["costs"]if r["minutes"]==60 and r["method"]=="shared"),key=lambda r:r["utc"])
    fail_unless(first["cycle"]==2080 and first["net"]is not None and first["fit"]and first["yes"]==11
       and abs(first["total"]-.72055315)<1e-10 and abs(first["net"]+.07777815)<1e-10 and first["allowed"]is False,
       "First observed example")
    known=[r for r in chosen if r["net"]is not None]
    under=[r for r in votes["costs"]if r["method"]=="original"]
    fail_unless(all(r["status"]=="stop margin" for r in under),"Initial margin")
    same=[v for v in votes["runs"]if v["h"]==60]
    fail_unless(len(same)==2 and same[0]["starts"]==same[1]["starts"] and same[0]["past"]==40,"Overlapping estimates")
    later=[q for z in group[1:]for q in z["clock"]["rows"]]
    stats0=stats(later)
    return dict(earlier=group[0]["clock"]["overall"],later=stats0,late_parts=[x["name"]for x in group[1:]],
       late_markets=all(x["complete"]for x in group[1:]),
       quantity=sum(z["clock"]["summary"]["paths"]for z in group)+votes["summary"]["paths"],
       price_paths=group[0]["clock"]["summary"]["paths"],voted_paths=votes["summary"]["paths"],
       selection=len(accepted),unique=len({(r["mint"],r["cutoff"])for r in accepted}),
       top=max(v["yes"]for v in accepted),initial=first["net"],returned=first["released"],worse=first["stress_released"],
       first_cycle=first["cycle"],first_coin=first["token"],first_stamp=first["utc"],release=release_check(),
       original=sum(x["method"]=="original"and x["minutes"]==15 for x in chosen),
       allowed=sum(r.get("allowed",False)for r in chosen),picked_positive=sum((r["net"]or 0)>0 for r in chosen),
       priced=len(known),fitted=len(chosen),after_return=sum(x["released"]>0 for x in known),
       stressed_return=sum(x["stress_released"]>0 for x in known),gaps=sum(r["net"]is None for r in chosen))

def brief(p):
    earlier=p["earlier"]
    later=p["later"]
    messages=[
       f"The [same-pattern test](Pattern-check.md) used a modest rise or dip, sustained volume and stable ownership. "
       f"On the earlier sample, {p['selection']} reviews passed all three readings and the vote, reaching as high as {p['top']}/12. "
       f"These were only {p['unique']} five-minute windows on SOLC, 40 minutes apart. All seven failed the original $8 stop-margin check. "
       f"With shared setup, {p['picked_positive']} of {p['priced']} priced exits gained spendable cash. Another {p['gaps']} outcomes were missing. "
       f"The forecast filter accepted {p['allowed']} of the {p['fitted']} overlapping tests at 15 and 60 minutes.",
       f"The first qualifying vote, review {p['first_cycle']}, was 11/12. The one-hour model left {dollars(abs(p['initial']),5)} less available. Crediting both account closures after fees changed this to {dollars(round(p['returned'],8),6)}. "
       f"With another 1% off the sale, it was {dollars(p['worse'],5)}. This is an assumed refund on a single move. "
       "The prior forecast would have rejected the trade.",
       f"Time Machine used seed 19 and 10,000 paths per qualifying comparison. It drew each five-minute step from the corresponding step after a similar past setup. "
       f"Across {earlier['priced']} earlier hourly comparisons with matching outcomes, the average dollar forecast error was {dollars(earlier['mae'],4)}, compared with {dollars(earlier['previous'],4)} without matching. "
       "These hourly examples use prices alone and a fresh $8 with shared setup each time."
    ]
    if later["total"]:
        messages.append(f"Across {later['total']} later scheduled checks there were {later['signals']} matching price setups. "
           f"{later['priced']} had both comparable forecasts and an outcome. The stricter rule selected {later['eligible']} for further review. "
           f"{later['winners']} of {later['priced_eligible']} selections with a complete price path gained after costs."if later["eligible"]else
           f"Of {later['total']} later scheduled checks, {later['signals']} showed the pattern and {later['priced']} had both comparable forecasts and an outcome. No price setup passed the after-cost forecast rule.")
    return messages

def notes(panel0,data):
    h=data[0]["reviews"]
    z=panel0
    c=z["release"]
    a=["# Does matching similar price patterns help?",*brief(z),"## Historical vote check",
        "A small advance or dip replaces X. Volume over the preceding 20 minutes replaces Telegram. Three safety readings and a holder concentration check replace Dev Check. A known issuer concern blocks a signal. This proxy cannot rule out a developer with a bad history. The other nine votes and both vetoes stay intact.",
        md_table(["Test","Reviews","10+ and vetoes","All conditions","Fits $8","Fits shared","Forecast allows"],[
          [arm,len(base),sum(v["quorum"]for v in base),sum(v["selected"]for v in base),
           sum(v["fit"]and v["method"]=="original"for v in entries),
           sum(v["fit"]and v["method"]=="shared"for v in entries),sum(v.get("allowed",False)for v in entries)]
          for arm in ALL for base in [[v for v in h["votes"]if v["arm"]==arm]]
          for entries in [[v for v in h["costs"]if v["arm"]==arm and v["minutes"]==60]]]),
        "The last three columns use the one-hour comparison. The next table shows each first purchase at both endpoints with shared setup. It includes reviews that the prior after-cost test rejects. Results overlap. They cannot be added. Prices are scaled estimates. Missing prices remain blank.",
        md_table(["Review","Coin","Votes","Min","Earlier matches","Missing","Simulated mean","Earlier mean","Spendable","If returned","Return and 1% less"],[
            [v["cycle"],v["token"],v["yes"],v["minutes"],v["past"],v["lost"],
               *[dollars(v.get(k),5)for k in ("conditional_mean","prior_mean","net","released","stress_released")]]
             for v in h["costs"]if v["method"]=="shared"]),
        f"{z['after_return']} outcomes became positive with both deposits returned. All came from the same SOLC signal. Only {z['stressed_return']} remained positive with another 1% removed from sale proceeds. The only 12/12 example, review 2165, lacked a complete one-hour price path. The two one-hour scenarios overlap.",
        "### Where the one-cent example comes from",
        "Review 2080 used a $0.62 purchase and a $0.603301 immediate reverse minimum. Including setup and entry expenses, it required $0.72055315. The replay estimates $0.645875 in sale proceeds. Subtracting the entry and the $0.003100 sale allowance gives −$0.07777815. Assuming the deposits came back after two more network allowances adds $0.08815315. The result would be $0.010375.",
        "The model scaled the original reverse minimum using a price observed about 33 seconds before the decision and a candle ending about 59 minutes 41 seconds afterward. No sale quote confirmed that return. The simulated mean was −$0.14674 and the mean on intact matching paths was −$0.13051. These estimates were calculated later using earlier price data.",
        "## Forecast comparison",
        "Each row compares two forecasts of the same first purchase at the shared $8 setup. Rates, fees and observations match. Mean absolute error measures the average size of the miss in dollars. Smaller is better on the same cases. A setup needs at least 20 earlier complete matches. The decision also requires no missing selected paths and positive means on both earlier paths and resamples after cutting sales by 1%.",
        md_table(["Period","Test","Signals","Estimated","With gaps","Scored","Pattern error","Earlier method error","Mean outcome","Wins","Pass"],
          [[name,arm,v["signals"],v["estimated"],v["missed"],v["priced"],dollars(v["mae"],4),dollars(v["previous"],4),dollars(v["realized"],4),v["priced_wins"],v["eligible"]]
           for name,group in (("Earlier",data[:1]),("Later",data[1:]))if group
           for arm in ("both",*ALL)for v in [stats([r for x in group for r in x["clock"]["rows"]if arm=="both"or r["arm"]==arm])]]),
        "With gaps counts estimated cases missing one or more previous matching outcomes. Error, mean outcome and wins use only scored cases. Pass counts signals that qualified before any later prices were examined. This test cannot establish a route or verify a trade.",
        "## What if both deposits came back?",
        f"The unfiltered earlier model produced {c['n']} after-cost forecasts. Its best mean estimate was {dollars(c['best'],5)}. Under the assumption that the trader recovered both deposits and paid for both closures, each independent first purchase received {dollars(c['credit'],6)} back. The best expected result was still {dollars(c['conditional_best'],5)}.",
        f"Across {c['matched']} priced cases, the average simulated change was {dollars(c['without'],5)} before any return and {dollars(c['with_credit'],5)} with the credit. The number of positive outcomes grew from {c['wins']} to {c['released_wins']}. This is a diagnostic on the same earlier hourly sample, without the pattern filter. It does not change the purchase decision.",
        "The credit uses $62 per SOL for hourly forecasts and the archived SOL estimate for the vote examples. The two new accounts are assumed empty at closure. Actual recovery is conditional. The separate cost for the shared account can increase losses beyond the token stop. [Closing token accounts](https://solana.com/docs/tokens/basics/close-account)",
        "## Coverage",
        f"Seed 19 across {z['quantity']:,} paths. The 15- and 60-minute price tests of the earlier votes account for {z['voted_paths']:,} paths. The rest are hourly diagnostics. Patterns and earlier prices overlap. A path is not a trade.",
        md_table(["Start UTC","End UTC","Market hours","Both readings","Replays","All markets"],
               [[utc(g["start"]),utc(g["end"]),len(g["rows"]),g["summary"]["conditions"],g["summary"]["paths"],
                   "Yes"if x["complete"]else"No"]for x in data for g in [x["clock"]]]),
        "The two one-hour simulations on the earlier votes reuse the same 40 prior matches and seed. Their 10,000 draws repeat. Totals count calculated paths, including repeats. The hourly method uses a cost calibration from eleven earlier $0.82 quotes. Some came later than the historical price hours. Treat the earlier sample as retrospective.",
        "Only completed comparisons are shown. The separate test period covers 21:00 on 24 December through 14:00 on 25 December UTC. Results are reported in three disjoint intervals. A missing interval has no result.",
        "[Votes](Pattern-votes.csv) · [Earlier costs](Pattern-costs.csv) · [Hourly comparisons](Pattern-hours.csv) · [Original verdicts](Pattern-verdicts.txt) · [Design](Protocol.md)"]
    return "\n\n".join(a)

def verdicts(data):
    sim=db.component("sim")
    lines=["Time Machine • similar prior chart setups • UTC • seed 19", "",
        "Price index 100, stop 85, target 120. One R is 15 points. The calculator ignores fees.",
        "Earlier chart patterns use only closed five-minute bars. They do not establish past approvals.",
        "Each slot draws from its corresponding slot in earlier matching periods, with window zero.",
        "The history reports complete matching paths. Discarded gaps cannot count as favorable.",
        "Historical and calendar comparisons can refer to the same underlying market.",""]
    for page in data:
        for cohort,label in (("reviews","Earlier votes"),("clock","Hourly prices")):
            if cohort not in page:continue
            for v in page[cohort]["runs"]:
                r=v["run"]
                lines.append(f"{label} · {v['token']} · {utc(v['at'])} · {v['h']} minutes · {v['arm']} · {v['lost']} gaps")
                if not r:
                    lines.extend((f"{v['past']} comparable complete cases. Fewer than 20. No replay.",""))
                    continue
                h=v["prior"]
                fail_unless(r["verdict"]==sim.verdict(r)and r["notes"]==sim.verdict_notes(r),"calculator text")
                lines.extend((f"{r['replays']:,} paths • seed {r['seed']}",
                     f"Target first   {100*r['p_target']:.2f}%",
                     f"Stop first     {100*r['p_stop']:.2f}%",
                     f"Neither        {100*r['p_neither']:.2f}%",
                     f"Green          {100*r['p_green']:.2f}%",
                     f"Closing index  {r['median_close']:.2f} median, 5th to 95th percentile {r['p5_close']:.2f} to {r['p95_close']:.2f}",
                     f"Average R      {r['avg_R']:+.3f}",
                     f"History        {h['windows']} disjoint matches. Target first {h['target']}, stop first {h['stop']}, neither {h['neither']}.",
                     r["verdict"],*r["notes"],""))
    return "\n".join(lines)

def files(d,encode,table):
    records=read()
    panel0=panel(records)
    fail_unless(panel0==d["patterns"],"Pattern snapshot changed")
    first=records[0]["reviews"]
    rows=[dict(period=g["name"],utc=utc(r["at"]),**{k:v for k,v in r.items()if k!="at"})
          for g in records for r in g["clock"]["rows"]]
    return {"Pattern-check.md":encode(notes(panel0,records)),"Pattern-hours.csv":table(rows),
        "Pattern-votes.csv":table(first["votes"]),"Pattern-costs.csv":table(first["costs"]),
        "Pattern-verdicts.txt":encode(verdicts(records))},records
