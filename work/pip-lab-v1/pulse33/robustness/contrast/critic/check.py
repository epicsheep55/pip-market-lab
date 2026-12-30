"""Offline, metadata only. No account calls, producer code, or article contents."""
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


PAPER = Path(__file__).resolve().parents[3] / "operator/paper"
REFERENCES = frozenset("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
REVIEW = frozenset(("SPY","TEVA","VNQ"))
DAY = 86_400_000_000_000


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def pin(name, digest):
    b = (PAPER/name).read_bytes()
    require(hashlib.sha256(b).hexdigest()==digest,name)
    return b


def ns(t):
    m = re.fullmatch(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?(?:Z|\+00:00)",
                     t if isinstance(t,str) else "")
    require(m,"ambiguous time")
    diff = datetime.fromisoformat(m[1])-datetime(1970,1,1)
    return diff.days*DAY + diff.seconds*10**9 + int((m[2] or "").ljust(9,"0"))


OPEN = ns("2026-12-30T14:30:00Z")
CLOSE = ns("2026-12-30T21:00:00Z")


def accepted(page, read, quote):
    require(page.get("more") is False and type(page.get("news")) is list
            and len(page["news"])<=50, "incomplete page")
    require(read<=quote, "news after decision")
    revisions = defaultdict(dict)
    repeats = 0
    for r in page["news"]:
        require(set(r)=={"created_at","id","source","symbols","updated_at"},"unexpected fields")
        k = r["id"]
        require(type(k) is int and k>0 and r["source"] in {"fiscal.ai","benzinga"}, "bad ID or feed")
        require(isinstance(r["symbols"],list) and r["symbols"] and all(
            isinstance(s,str) and s for s in r["symbols"]), "missing symbol")
        source, tags = r["source"], frozenset(r["symbols"])
        created, updated = ns(r["created_at"]),ns(r["updated_at"])
        require(created<=updated<=read,"bad news chronology")
        prior = revisions[k]
        require(all(v[:2]==(source,created) for v in prior.values()),"conflicting origin")
        if updated in prior:
            require(prior[updated][2]==tags,"conflicting tags")
            repeats+=1
        prior[updated] = source,created,tags
    chosen = {k:versions[max(versions)] for k,versions in revisions.items()}
    return {k:v for k,v in chosen.items() if quote-DAY<=v[1]<=quote},repeats


def summarize(articles,groups):
    results = {}
    for label,pool in groups.items():
        memberships = {k:(tags & pool) for k,(_,_,tags) in articles.items() if tags & pool}
        sessions = {k for k in memberships if OPEN<=articles[k][1]<CLOSE}
        before = {k for k in memberships if articles[k][1]<OPEN}
        require(before.isdisjoint(sessions) and before|sessions==memberships.keys(),"unclassified time")
        def counts(ids):
            hits = Counter(s for k in ids for s in memberships[k])
            return [len(ids),len(hits)],set(hits)
        total,every = counts(memberships)
        pre,past = counts(before)
        now,recent = counts(sessions)
        results[label] = dict(n=len(pool),day=total,pre=pre,session=now,
            both=sorted(past & recent),session_only=sorted(recent-past),no_tag=len(pool-every))
    return results


def synthetic():
    read,quote = ns("2026-12-30T17:40:08.600000000Z"),ns("2026-12-30T17:40:08.900000000Z")
    def entry(k,t):
        return dict(created_at=t,updated_at=t,id=k,source="fiscal.ai",symbols=["AAPL"])
    early = entry(1,"2026-12-29T17:40:08.900000000Z")
    stale = entry(2,"2026-12-29T17:40:08.899999999Z")
    first = entry(3,"2026-12-30T14:30:00Z")
    before = entry(4,"2026-12-30T14:29:59.999999999Z")
    revision = dict(first,updated_at="2026-12-30T16:00:00Z",symbols=["AAPL","MSFT"])
    chosen,repeats = accepted(dict(more=False,news=[revision,first,early,stale,before,first]),read,quote)
    require(set(chosen)=={1,3,4} and repeats==1,"age boundary or revision")
    x = summarize(chosen,{"regular":REFERENCES})["regular"]
    require(x["pre"]==[2,1] and x["session"]==[1,2] and x["session_only"]==["MSFT"],
            "overlap counted as new coverage")
    bad = [dict(more=False,news=[first,dict(first,**{key:value})]) for key,value in (
        ("id",True),("id",0),("symbols",["MSFT"]),("updated_at","2026-12-30T17:40:08.600000001Z"),
        ("created_at","2026-12-30T14:29:10Z"),("source","other"),("updated_at","2026-12-30T14:30:00"))]
    bad.append(dict(more=True,news=[first]))
    for page in bad:
        try:
            accepted(page,read,quote)
        except ValueError:
            continue
        raise AssertionError("unsupported record retained")
    return len(bad)


def run():
    pin("Plan.md","ad68631e7887c19c9c651d893413e4e6b73db933dd08d9285bb8b5daa1fd2030")
    sha="fcaacf3e055751c2ca488679c81712ff2efd3b5f918fe8ef55683346ddc89ebc"
    pin("contrast/Plan.md",sha)
    report=json.loads(pin("contrast/Observed.json",
        "4d72ccbb037f244e431b2eb25215912d02d0c325a2619b05e6c8e0024b87b865"))
    require(report["plan"]==sha and report["research_only"] is True and report["orders"]==0,
            "capture metadata")
    groups=[{x["symbol"] for x in report["movers"][side]} for side in ("gainers","losers")]
    movers=groups[0]|groups[1]
    require(list(map(len,groups))==[5,5] and len(movers)==10 and len(REFERENCES)==18
            and len(report["symbols"])==len(movers|REFERENCES|REVIEW)==31
            and set(report["symbols"])==movers|REFERENCES|REVIEW,"roster overlap or gap")
    start,checked,read,request,quote = map(ns,(report[k] for k in
         ("started","checked","news_seen","quote_requested","quote_seen")))
    require(ns("2026-12-30T17:40:00Z")<=start<=checked<=read<=request<=quote<ns("2026-12-30T17:45:00Z"),
            "capture outside observation")
    require(OPEN<=quote<CLOSE and ns(report["since"])<=quote-DAY,"request coverage")
    news,repeats = accepted(report["news_page"],read,quote)
    earlier,_ = accepted(report["news_page"],read,read)
    summary=summarize(news,dict(movers=movers,regular=REFERENCES,review=REVIEW))
    tag_counts=Counter(s for _,_,tags in news.values() for s in tags)
    midnight=ns("2026-12-30T00:00:00Z")
    intervals={"previous_utc_date":(quote-DAY,midnight),"overnight_utc":(midnight,OPEN),
               "open_to_receipt":(OPEN,quote+1)}
    parts={}
    for label,(left,right) in intervals.items():
        tags=[group for source,t,group in news.values() if left<=t<right]
        parts[label]=[len(tags),len(set().union(*tags))]
    require(sum(a for a,b in parts.values())==len(news),"time partition error")
    return dict(groups=summary,unique_ids=len(news),exact_repeats=repeats,
                source_ids=dict(Counter(v[0] for v in news.values())),
                multiple_tags=sum(len(v[2])>1 for v in news.values()),
                repeated_names={s:n for s,n in tag_counts.items() if n>1},
                unmatched_tags=len(tag_counts.keys()-set(report["symbols"])),
                read_to_quote_ns=quote-read,cutoff_changed_ids=len(earlier.keys()^news.keys()),
                utc_parts=parts,invalid_fixtures=synthetic())


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
