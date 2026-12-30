"""PIP-440 review of historical selection and exit methods, without price or fill data."""
from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from hashlib import sha256
import json
from pathlib import Path
import sys

assert sys.version_info[:2] == (3, 12) and __debug__
assert sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated
here = Path(__file__).resolve().parent
lab = here.parents[2]
P = "progress50/"
I = P + "ideas/"
pins = {}


def read(name, ref):
    f = lab / name
    assert f.resolve() == f and f.is_relative_to(lab)
    b = f.read_bytes()
    assert sha256(b).hexdigest() == ref, name
    pins[name] = ref
    return b


def records(name, ref):
    return list(csv.DictReader(read(name, ref).decode("ascii").splitlines(), strict=True))


plan = read("relay128/ideas/Plan.md", "2f119085be8247023607919b927adcd4301deb439901a97d8360056c38d910a6").decode()
assert "H = 72 hours if and only if the count is seven" in plan
assert "Otherwise H = 24" in plan and "never extend or revise" in plan
read("relay128/Brief.md", "c061ed2aee4fdee69ab64a9e16c2e91c02fb6ac78d4b50078335b8160d458c50")
read(P+"ops/Seventeenth.md", "cc632020e22d5f3ea8944052bc80b613de329753e6f2178e3aedefff349f5e0d")
read(P+"lookup/README.md", "250e4b7465714a0ee4f2e23484359bf3a285fcab6463879af2863b3ecf373c8b")
r61 = I+"round61/"
release = json.loads(read(r61+"Release.json", "779a2af2ceed7eef37c44be7d9f17c4bb33300df67cf98b111b47eb2bc15c074"))["files"]
past = json.loads(read(r61+"steady/Check.json", release["steady/Check.json"]))
assert len(past["prior_methods"]) == 80
assert past["protocol"] == "PIP-433" and past["sale"] == 49
read(r61+"steady/check.py", release["steady/check.py"])
assert "48 hours after entry" in read(r61+"Plan.md", release["Plan.md"]).decode()
prior_inputs = json.loads(read(r61+"Freeze.json", release["Freeze.json"]))["inputs"]
for name, ref in past["prior_methods"].items():
    read(name, ref)


def prior(name):
    return read(name, past["prior_methods"][name])


lookup = json.loads(prior(P+"lookup/Catalog.json"))
counts = {k:sum(len(row[k]) for row in lookup["registry"]) for k in ("daily", "continuation", "new")}
assert counts == past["lookup"] == lookup["accounts"] == {"daily":244,"continuation":40,"new":0}
assert len(lookup["registry"]) == 98
assert "another 24h" in prior(P+"continuation/Plan.md").decode()
assert "Maximum eight extensions" in prior("teams/net_hold/Plan.md").decode()
assert "D+18" in prior(I+"round43/Plan.md").decode()
assert set(past["earlier_holds"]) == {12,24,48,96}

# Only directly matching nomination digests can be exact duplicates.
source = I+"round47/"
original = json.loads(prior(source+"Release.json"))["files"]
sig = original["breadth/Choices.csv"]
same = sorted(int(n) for n,key in past["nomination_sha256"].items() if key == sig)
assert same == [47,51,59]
assert prior_inputs[source+"breadth/Choices.csv"] == prior_inputs[source+"critic/Choices.csv"] == sig
common = {"47":[1,24], "51":[2,24], "59":[1,72], "61":[1,48]}
for n,(delay,hours) in common.items():
    text = read(I+f"round{n}/Plan.md",pins[I+f"round{n}/Plan.md"]).decode()
    assert "D+"+str(delay+hours) in text
for file in ("Choices.csv","Ranks.csv"):
    assert original["breadth/"+file] == original["critic/"+file]
    assert prior_inputs[source+"breadth/"+file] == original["breadth/"+file]
choices = records(source+"breadth/Choices.csv", sig)
ranks = records(source+"breadth/Ranks.csv", original["breadth/Ranks.csv"])
assert len(choices) == 1948 and len(ranks) == 3896
start = datetime(2025,8,1,tzinfo=UTC)
reset = datetime(2026,8,1,tzinfo=UTC)
end = datetime(2026,12,1,tzinfo=UTC)
hour = timedelta(hours=1)
feeds = ("kucoin", "binance")
coins = ("BNB","BTC","ETH","SOL","TAO","XRP","ZEC")
by_date = {(r["feed"],r["decision"]):r for r in ranks}
assert len(by_date) == 3896 and start+len(choices)*6*hour == end


def duration(symbol,rising):
    if not symbol:
        return None
    assert symbol in coins and 4<=rising<=7
    return 72 if rising == 7 else 24


assert [duration("BTC",n) for n in range(4,8)] == [24,24,24,72]
assert all(duration("",n) is None for n in range(8))
windows = {"full":{}, "restart":{}}
for feed in feeds:
    events = []
    for i,row in enumerate(choices):
        dt = start + i*6*hour
        decision = dt.strftime("%Y-%m-%dT%H:%MZ")
        assert row["decision"] == decision
        r = by_date[feed,decision]
        values = {s:int(r[s]) for s in coins}
        maximum = max(values.values())
        leaders = [s for s in coins if values[s]==maximum]
        rising = int(r["rising"])
        assert 0<=rising<=7 and int(r["maximum"]) == maximum and int(r["ties"]) == len(leaders)
        expected = leaders[0] if rising>=4 and maximum>0 and len(leaders)==1 else ""
        assert expected == row[feed] == r["winner"]
        events.append((dt, expected, rising, duration(expected,rising)))
    for w,left in (("full",start),("restart",reset)):
        selected = [item for item in events if item[0]>=left and item[1]]
        splits = Counter(t[3] for t in selected)
        eligible = Counter(h for dt,s,r,h in selected if dt+(1+h)*hour<end)
        assert len(selected) == past["time_only"][w][feed]["nominations"]
        assert set(splits) == set(eligible) == {24,72}, "Stop for constant duration"
        differences = {n:sum((1,h)!=(lag,old) for dt,s,r,h in selected) for n,(lag,old) in common.items()}
        assert min(differences.values())>0, "Stop for identical scheduled entries and exits"
        windows[w][feed] = dict(nominations=len(selected), hours=dict(splits),
            within_horizon=dict(eligible), by_rising=dict(Counter(t[2] for t in selected)),
            too_late=len(selected)-sum(eligible.values()), planned_differences=differences)

report = dict(protocol="PIP-440", prior_methods=pins, earlier_holds=past["earlier_holds"],
              lookup=counts,schedules=98, nomination_sha256=sig, same_choice_entry_delay_and_hold=common,
              time_only=windows, ranked_rows=len(by_date), constant=False,
              scope="Timing and nominations before occupancy or affordability. No pricing or outcomes.")
blob = (json.dumps(report,indent=2,sort_keys=True)+"\n").encode()
assert sys.argv[1:] in ([], ["save"])
if sys.argv[1:]:
    with (here/"Check.json").open("xb") as out:
        out.write(blob)
assert (here/"Check.json").read_bytes() == blob
print(sha256(blob).hexdigest(),len(pins),windows)
