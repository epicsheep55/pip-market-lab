"""Year-end publication tests. Mutate only dates and clocks on caller-supplied fictional bytes."""
from collections import Counter
from datetime import datetime, timedelta

TICK = timedelta(microseconds=1)
# Each record gives the regular close and immediate prior local session date.
DEC = {"US": ("2026-12-31T21:00:00Z","2026-12-30"),
       "IL": ("2026-12-31T15:30:00Z","2026-12-30")}
FRI = {**DEC, "IL": ("2027-01-01T11:50:00Z","2026-12-31")}
MID = {**FRI, "IL": ("2027-01-04T15:30:00Z","2027-01-01")}
MON = {**MID, "US": ("2027-01-04T21:00:00Z","2026-12-31")}


def move(stamp, microseconds):
    changed = datetime.fromisoformat(stamp) + microseconds*TICK
    return changed.isoformat().replace("+00:00","Z")


def read(blob):
    header, *lines = blob.decode("ascii").splitlines()
    records = [dict(zip(header.split(","),line.split(","),strict=True)) for line in lines]
    if {row["country"] for row in records} != {"US","IL"}:
        raise AssertionError("timing fixture needs both markets")
    return header,records


def render(table, schedule, market, edit):
    header, records = table
    lines = [header]
    for original in records:
        row = original.copy()
        close, prior = schedule[row["country"]]
        row.update(asof=close[:10],prior_asof=prior,published_utc=close,retrieved_utc=move(close,1))
        if row["country"] == market:
            row.update(edit)
        if "action_from" in row:
            row.update(action_from=row["prior_asof"],action_through=row["asof"])
            if row["country"] == market:
                for field in ("action_from","action_through"):
                    if field in edit:
                        row[field] = edit[field]
        lines.append(",".join(row[k] for k in header.split(",")))
    return ("\n".join(lines)+"\n").encode("ascii")


def check(checker, prices, roster, cutoff):
    tables = [read(prices),read(roster)]
    groups = Counter()
    positives = 0

    def trial(group, label, valid, schedule=MON, at=cutoff, market=None, which="both", **edits):
        nonlocal positives
        values = [render(t, schedule, market, edits if which in ("both",name) else {})
                  for name,t in zip(("price","roster"),tables,strict=True)]
        result = checker(*values,at)
        groups[group] += 1
        positives += int(valid)
        if (result.get("status") != ("ok" if valid else "rejected") or
            type(result.get("rows")) is not list or
            len(result["rows"]) != (len(tables[0][1]) if valid else 0)):
            raise AssertionError((group,label,result.get("status")))
        if valid:
            if result["latest"] != {country:pair[0][:10] for country,pair in schedule.items()}:
                raise AssertionError((group,label,"wrong latest session"))
            for blob, prefix in zip(values,("","roster_"),strict=True):
                evidence = {(r["country"],r["symbol"]):r for r in read(blob)[1]}
                for row in result["rows"]:
                    item = evidence.pop((row["country"],row["symbol"]))
                    for field in ("published_utc","retrieved_utc"):
                        if row[prefix+field] != item[field]:
                            raise AssertionError((group,label,"receipt changed",field))
                    if (row["asof"],row["prior_asof"]) != (item["asof"],item["prior_asof"]):
                        raise AssertionError((group,label,"date changed"))
                if evidence:
                    raise AssertionError((group,label,"missing accepted row"))

    # At each scheduled boundary yesterday's rows are stale while today's receipt
    # cannot yet be strictly later than the close. The gap is one microsecond here.
    trial("range","last instant before admitted year",False,DEC,"2026-12-31T23:59:59.999999Z")
    trial("range","carry on New Year",True,DEC,"2027-01-01T00:00:00Z")
    trial("range","outside",False,MON,"2028-01-01T00:00:00Z")
    for prior, current, market in ((DEC,FRI,"IL"),(FRI,MID,"IL"),(MID,MON,"US")):
        end = current[market][0]
        trial("cut","prior immediately before "+end,True,prior,move(end,-1))
        trial("cut","prior at "+end,False,prior,end)
        trial("cut","new at "+end,False,current,end)
        trial("cut","new just after "+end,True,current,move(end,1))
    for stamp in ("2027-01-01T21:00:00Z","2027-01-02T21:00:00Z","2027-01-03T21:00:00Z",
                  "2027-01-04T02:00:00Z","2027-01-04T14:30:00Z"):
        trial("carry",stamp,True,FRI,stamp)

    trial("baseline","both exact publications",True)
    for market in ("US","IL"):
        end, prior = MON[market]
        for which in ("price","roster"):
            def event(title, valid, **edits):
                trial("timestamps", market+" "+which+" "+title,valid,
                      market=market,which=which,**edits)
            event("premature",False,published_utc=move(end,-1))
            event("receipt at close",False,retrieved_utc=end)
            event("reversed",False,published_utc=move(end,2))
            event("receipt beyond cutoff",False,retrieved_utc=move(cutoff,1))
            event("publication beyond cutoff",False,published_utc=move(cutoff,1),retrieved_utc=move(cutoff,1))
            event("equal after close",True,published_utc=move(end,1))
            event("both equal cutoff",True,published_utc=cutoff,retrieved_utc=cutoff)
            event("missing publication",False,published_utc="")
            event("missing receipt",False,retrieved_utc="")
            event("naive",False,published_utc=end[:-1])
            event("overprecision",False,retrieved_utc=end[:-1]+".0000001Z")
            event("prior only wrong on one file",False,prior_asof="2026-12-30")
            event("wrong year on one file",False,asof="2026-01-04")
            trial("december",market+" "+which+" premature",False,DEC,"2027-01-01T00:00:00Z",
                  market,which,published_utc=move(DEC[market][0],-1))
            trial("december",market+" "+which+" receipt at close",False,DEC,"2027-01-01T00:00:00Z",
                  market,which,retrieved_utc=DEC[market][0])
            trial("december",market+" "+which+" delayed arrival",True,DEC,"2027-01-01T00:00:00Z",
                  market,which,published_utc="2027-01-01T00:00:00Z",retrieved_utc="2027-01-01T00:00:00Z")
        for wrong in ("2026-12-30","2027-01-02","2027-01-03","2027-01-04","2027-01-05",
                      "2027-01-01" if market=="US" else "2026-12-31"):
            if wrong == prior:
                raise AssertionError("negative fixture is adjacent")
            trial("adjacency",market+" "+wrong,False,market=market,prior_asof=wrong)
        trial("action_window",market+" missing prior",False,market=market,which="roster",action_from="2027-01-04")
        trial("action_window",market+" missing current",False,market=market,which="roster",action_through=prior)
    trial("adjacency","year typo",False,market="US",asof="2026-01-01")
    trial("adjacency","New Year US",False,market="US",asof="2027-01-01")
    trial("adjacency","no prior within range",False,DEC,"2027-01-01T00:00:00Z","US",
          asof="2026-12-30",prior_asof="2026-12-29")
    return dict(cases=sum(groups.values()),groups=dict(groups),valid=positives,
                rejected=sum(groups.values())-positives)
