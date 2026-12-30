"""Independent, exact audit of one sealed market-data snapshot. No producer imports."""
from collections import Counter
from datetime import date
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PAPER = LAB/"pulse33/operator/paper"
OBS = PAPER/"contrast"
NASDAQ = LAB/"world33/dataset/first/inputs/nasdaq.txt"
REGULAR = "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split()
OMIT = {"TEVA":"A","SPY":"B","VNQ":"B"}
SECOND = 10**9
PINS = {
    HERE/"Plan.md":"494a1cc6921a5f9626077f45366e4fcd3768793b60546745495bbfd32a7fccf9",
    OBS/"Plan.md":"fcaacf3e055751c2ca488679c81712ff2efd3b5f918fe8ef55683346ddc89ebc",
    PAPER/"Plan.md":"ad68631e7887c19c9c651d893413e4e6b73db933dd08d9285bb8b5daa1fd2030",
    PAPER/"AppMovers.json":"31d8a9d24bd351d5cc6d6b9ea41fba62fdf2a271b0b54bc381a51fe5f31b7747",
    OBS/"Observed.json":"4d72ccbb037f244e431b2eb25215912d02d0c325a2619b05e6c8e0024b87b865",
    NASDAQ:"8a5f9fe98c6ec5f78ca99d127f34d9df4041474c6ab9c6704ad9129d9c315948",
}


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def stamp(s):
    m = re.fullmatch(r"(\d{4}-\d\d-\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d{1,9}))?(?:Z|\+00:00)",s)
    need(m,"unconfirmed UTC")
    day,h,mn,ss,ns = m.groups()
    h,mn,ss = map(int,(h,mn,ss))
    need(0<=h<24 and 0<=mn<60 and 0<=ss<60,"bad time")
    return ((date.fromisoformat(day).toordinal()*24+h)*3600+60*mn+ss)*SECOND+int((ns or "").ljust(9,"0"))


OPEN = stamp("2026-12-30T14:30:00Z")
CLOSE = stamp("2026-12-30T21:00:00Z")
MIDNIGHT = stamp("2026-12-30T00:00:00Z")


def unique(items):
    d = dict(items)
    need(len(d)==len(items),"duplicate field")
    return d


def sources():
    data = {p:p.read_bytes() for p in PINS}
    for path,pin in PINS.items():
        need(sha256(data[path]).hexdigest()==pin,"source changed")
    def load(p):
        return json.loads(data[p],parse_float=D,object_pairs_hook=unique)
    sample = load(OBS/"Observed.json")
    initial = load(PAPER/"AppMovers.json")
    need(sample["plan"]==PINS[OBS/"Plan.md"],"plan mismatch")
    need(" ".join(REGULAR).encode() in data[PAPER/"Plan.md"],"roster")
    for source in (sample,initial):
        need(source["research_only"] is True and type(source["orders"]) is int and source["orders"]==0,"boundary")
    need(sample["currency"]=="USD" and sample["feed"]=="iex","market fields")
    listings = {}
    lines = data[NASDAQ].decode("utf-8-sig").splitlines()
    need(lines[0].startswith("Symbol|Security Name|Market Category|Test Issue|Financial Status|"),"header")
    need(lines[-1].startswith("File Creation Time: 12302026"),"listing date")
    for line in lines[1:-1]:
        symbol,name,segment,test,status,lot,etf,nextshares = line.split("|")
        need(symbol not in listings,"ambiguous security")
        if (test,etf,nextshares)==("N","N","N"):
            listings[symbol] = (name,status)
    return sample,initial,listings


def roster(sample,screen,listings):
    ranked,omissions,side = {},{},{}
    for direction in ("gainers","losers"):
        ranks,skips,picks = {},{},[]
        for i,move in enumerate(screen[direction],1):
            sym = move["symbol"]
            if sym not in listings:
                skips[sym] = "no exact match"
                continue
            name,status = listings[sym]
            kind = name.rsplit(" - ",1)[-1]
            if not any(k in kind for k in ("Common Stock","Ordinary Shares","American Depositary Shares")):
                skips[sym] = "different instrument"
                continue
            need(sym not in side and D(move["percent_change"])*(1 if direction=="gainers" else -1)>0,"move label")
            ranks[sym] = i
            picks.append(dict(move,name=name,status=status))
            side[sym] = direction
            if len(picks)==5:
                break
        need(len(picks)==5 and picks==sample["movers"][direction],"ranking mismatch")
        ranked[direction] = ranks
        omissions[direction] = skips
    need(len(set(REGULAR+list(OMIT)+list(side)))==31,"overlap")
    need(sorted(set(REGULAR+list(OMIT)+list(side)))==sample["symbols"],"request population")
    return ranked,omissions,side


def news(raw,at_news,at_quotes,universe):
    need(raw["more"] is False and len(raw["news"])<=50,"incomplete metadata page")
    articles = {}
    for item in raw["news"]:
        k = item["id"]
        need(type(k) is int and k>0 and item["source"] in {"fiscal.ai","benzinga"},"publisher or ID")
        pub,revision = map(stamp,(item["created_at"],item["updated_at"]))
        need(pub<=revision<=at_news<=at_quotes,"unavailable revision")
        tags = sorted(set(item["symbols"]))
        need(tags and set(tags)<=universe and len(tags)==len(item["symbols"]),"symbol mismatch")
        # This pinned capture has no revised IDs. Do not silently merge a conflicting one.
        record = pub,revision,tags,item["source"]
        need(k not in articles or articles[k]==record,"ambiguous revision")
        if at_quotes-86400*SECOND<=pub:
            articles[k] = record
    sections = {s:Counter() for s in universe}
    counts = Counter()
    for pub,revision,tags,provider in articles.values():
        bucket = "session" if pub>=OPEN else "earlier_today" if pub>=MIDNIGHT else "previous_utc_date"
        counts[bucket]+=1
        for s in tags:
            sections[s][bucket]+=1
    return dict(counts),sections


def test_quote(s,raw,now):
    if raw is None:
        return dict(technical=False,received=False)
    fields = ("ap","bp","as","bs","ax","bx","c","t","z")
    need(all(k in raw for k in fields),"missing quote field")
    publish = stamp(raw["t"])
    lag = now-publish
    need(raw["ax"]==raw["bx"]=="V" and raw["z"]==OMIT.get(s,"C") and raw["c"]==["R"],"venue or condition")
    need(OPEN<=publish<=now<CLOSE,"quote time")
    need(all(type(raw[k]) is int and 1<=raw[k]<=10**9 for k in ("bs","as")),"bad size")
    for k in ("bp","ap"):
        need(type(raw[k]) in {int,D} and D("0.000001")<=raw[k]<=10**7 and D(raw[k]).as_tuple().exponent>=-10,"price")
    a,b = D(raw["ap"]),D(raw["bp"])
    need(a>b,"locked or crossed")
    spread = a-b
    midpoint = (a+b)/2
    tight = 10000*spread<=25*midpoint
    timely = lag<=5*SECOND
    return dict(received=True,age_ns=lag,utc=raw["t"],bid=str(b),ask=str(a),bid_size=raw["bs"],ask_size=raw["as"],
                tape=raw["z"],venue=raw["ax"],age_pass=timely,spread_pass=tight,technical=tight and timely,
                midpoint=str(midpoint),spread_bps=f"{10000*spread/midpoint:.8f}",max_width_usd=str(midpoint/400),
                one_cent_exceeds_limit=D(".01")>midpoint/400)

def summary(rows):
    subset = list(rows.values())
    valid = [r for r in subset if r["received"]]
    def tally(f):
        return sum(f(t) for t in valid)
    actual = sorted(s for s,t in rows.items() if t["technical"] and t["group"]!="review")
    return dict(names=len(rows),received=len(valid),technical=tally(lambda r:r["technical"]),
                admitted=actual,age_only_failure=tally(lambda r:not r["age_pass"] and r["spread_pass"]),
                width_only_failure=tally(lambda r:r["age_pass"] and not r["spread_pass"]),
                both_fail=tally(lambda r:not r["spread_pass"] and not r["age_pass"]),
                age_ok=tally(lambda r:r["age_pass"]),width_ok=tally(lambda r:r["spread_pass"]),
                over_90s=tally(lambda r:r["age_ns"]>90*SECOND),
                ages_over5_to90=tally(lambda r:5*SECOND<r["age_ns"]<=90*SECOND),
                below_four=tally(lambda r:r["one_cent_exceeds_limit"]),
                status_D=sorted(s for s,t in rows.items() if t["financial"]=="D"),
                names_24h=sorted(s for s,t in rows.items() if t["tags_24h"]),
                names_session=sorted(s for s,t in rows.items() if t["tags_session"]),
                admitted_24h=[s for s in actual if rows[s]["tags_24h"]],
                admitted_session=[s for s in actual if rows[s]["tags_session"]])


def calculate():
    observed,screen,listings = sources()
    rank,exclusions,side = roster(observed,screen,listings)
    keys = "started clock checked news_seen quote_requested quote_seen".split()
    times = [stamp(observed[k]) for k in keys]
    start,clock,checked,n,q,end = times
    need(stamp("2026-12-30T17:40:00Z")<=start<=clock<=checked<=n<=q<=end<stamp("2026-12-30T17:45:00Z"),"time order")
    need(end-clock<=30*SECOND and observed["is_open"] is True and observed["inside"] is True,"clock status")
    need(0<=n-86400*SECOND-stamp(observed["since"])<SECOND,"request scope")
    since = stamp(screen["asof_utc"])
    need(OPEN<=since<start,"screen sequence")
    quotes = observed["quote_page"]["quotes"]
    universe = set(observed["symbols"])
    need(set(quotes)<=universe,"unexpected quote")
    articles,by_name = news(observed["news_page"],n,end,universe)
    records = {}
    for s in sorted(universe):
        row = test_quote(s,quotes.get(s),end)
        group = "regular" if s in REGULAR else "mover" if s in side else "review"
        records[s] = dict(group=group,side=side.get(s),financial=listings[s][1] if s not in OMIT else None,
                          tags_24h=sum(by_name[s].values()),tags_session=by_name[s]["session"],**row)
    groups = {g:summary({s:t for s,t in records.items() if t["group"]==g}) for g in ("mover","regular","review")}
    return dict(research_only=True,orders=0,source_sha256=PINS[OBS/"Observed.json"],quote_seen=observed["quote_seen"],
                clock_age_ns=end-clock,request_interval_ns=end-q,screen_to_receipt_ns=end-since,
                original_rank=rank,passed_over=exclusions,news_by_publication=articles,groups=groups,records=records)


def receipt():
    return (json.dumps(calculate(),sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")


if __name__=="__main__":
    import sys
    sys.stdout.buffer.write(receipt())

