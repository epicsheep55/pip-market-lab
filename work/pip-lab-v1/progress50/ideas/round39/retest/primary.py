"""PIP-365. One isolated daily term per venue, charge, UTC decision and coin."""
from collections import Counter
from decimal import Decimal as D, getcontext
from hashlib import file_digest
from pathlib import Path
import json
import runpy
import sys

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
        and sys.flags.isolated and sys.flags.no_site):
    raise RuntimeError("Use Python 3.12 -B -I -S")
getcontext().prec = 50
HOME = Path(__file__).resolve().parent
TEAM = HOME.parent
ROOT = HOME.parents[2]
BASE = ROOT/"ideas/round37/retest"
PLAN = TEAM/"Plan.md"
PICKS = ROOT/"source/Picks.csv"
SCHEDULE = TEAM/"breadth/Schedule.csv"
QUANTITY = ROOT.parent/"teams/quantity_hold/Reviews.csv"
GAPS = TEAM/"recovery/Gaps.csv"
EXTRA = TEAM/"recovery/Supplement.csv"
PINS = {
    GAPS: "7fdd8dfd7eb9c03926782b710034fcf24b7029db53642bd842261247f33fb898",
    EXTRA: "7db6af6907abe2e074bb1061830d2927068f081eabfb7c95510a5c019f3270b6",
    QUANTITY: "b367e183731a973c5a9df6b39457ffbe6ce51018fa067d20e25b933a805a01c6",
    PLAN: "9ccd39e58b98f54f54b2b3ca6657a01fa7145c066d28c4e0eef1e6a1b087d809",
    PICKS: "25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    SCHEDULE: "06da3e3aac79b04e38bad2472874c2214bc613bb8ecd7317fdeb689da133e1f3",
    SCHEDULE.with_name("Receipt.json"): "69c01342a9a0027b4bd9e9915c521181073ca9b7d65d0a0c1443936cea5cb3de",
    BASE/"Freeze.json": "85bf084e5e7d311815288395a2b710ddf208674419d2444f10511b46e1f3f0b7",
    BASE/"Receipt.json": "aa6e9c377cfb4596c7b04544bf40f4f5a837538cd7a53b4427110903aef9a475",
    BASE/"New.csv": "185992c57867a471f6b37626a3a1700f3db5654cf1c1a8541369b17df71caf2c",
    ROOT/"Sales.csv": "bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925",
    ROOT/"support/Sales.csv": "e63cbe4895ad8e0232d2da4846990e5c5c8dfb70971c58eeb46972b3d4ce7b33",
    ROOT/"affordable/Sales.csv": "61e296cd969c585dbe2a8b182382cfd5a1e35352c36c77d6559177fe0021eeb0",
}
CASH, CAP = D(8), D(".62")
KEY = ["feed","micro","decision","symbol"]


def digest(path):
    assert path == path.resolve() and path.is_relative_to(ROOT.parent)
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def lock():
    pins = dict(PINS)
    assert digest(BASE/"Freeze.json") == pins[BASE/"Freeze.json"]
    for name, sha in json.loads((BASE/"Freeze.json").read_bytes()).items():
        pins[ROOT/name] = sha
    for path, sha in pins.items():
        assert digest(path) == sha, path.name
    for name in ("primary.py","test.py","Tests.log"):
        pins[HOME/name] = digest(HOME/name)
    return {(p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else "../"+p.relative_to(ROOT.parent).as_posix()):sha for p,sha in pins.items()}


def key(r):
    return r["feed"], int(r["micro"]), r["decision"], r["symbol"]


def expand(r31, calendars, schedule):
    required = {}
    late = Counter()
    for feed, grid in calendars.items():
        for d, sym in grid.items():
            if not sym:
                continue
            if d + 25*r31["H"] >= r31["END"]:
                late[feed] += 1
                continue
            pair = feed, r31["stamp"](d)
            required[pair] = (sym, str(int(d >= r31["START"]["restart"])))
    found = {}
    for row in schedule:
        assert list(row)==["feed","decision","symbol","restart"]
        pair = row["feed"], row["decision"]
        assert pair in required and pair not in found
        found[pair] = row["symbol"], row["restart"]
    assert found == required
    tasks = [(feed, m, decision, s) for feed in r31["FEEDS"] for m in r31["FEES"]
             for f, decision in required if f == feed for s in r31["NAMES"]]
    chosen = {(f,m,d,sym) for (f,d),(sym,_) in required.items() for m in r31["FEES"]}
    suffix = {(f,d) for (f,d),(_,restart) in required.items() if restart == "1"}
    assert len(set(tasks)) == len(tasks) == len(required)*len(r31["NAMES"])*len(r31["FEES"])
    assert len(chosen) == len(required)*len(r31["FEES"])
    return tasks, chosen, suffix, late


def add(cache, lot, state, rec, label):
    assert state in ("ok","open","close") and (state == "ok") == (rec is not None)
    if lot in cache:
        assert cache[lot][:2] == (state, rec), ("prior disagreement", lot)
        return False
    cache[lot] = (state, rec, label)
    return True


def load_extra(c, r31, days, wanted):
    checked = Counter()
    for r in r31["read"](BASE/"New.csv"):
        lot = key(r)
        assert D(r["cap"]) == CAP and lot[0] in r31["FEEDS"] and lot[1] in c.TERMS
        state = r["status"]
        rec = c.norm(r) if state == "ok" else None
        if rec is not None:
            sys.modules["daycache"].validate(c, rec, lot, CAP, days.rules[lot[3]])
        else:
            assert not any(r[f] for f in c.SOLD)
        assert add(days.cache, lot, state, rec, "round37")
        checked["round37"] += 1
    assert checked["round37"] == 1031 and len(days.cache) == 12666
    assert len(wanted & days.cache.keys()) == 7508
    previous = set(days.cache)
    for label, path in (("main", "Sales.csv"), ("affordable", "affordable/Sales.csv"),
                        ("support", "support/Sales.csv")):
        for r in r31["read"](ROOT/path):
            if r.get("period") == "early":
                continue
            lot = "kucoin", int(r["micro"]), r["decision"], r["symbol"]
            if lot not in wanted:
                continue
            if c.v.terms(D(r["settled"]) - D(r["net"])) != CAP:
                checked[label+"_different_cap"] += 1
                continue
            rec = c.norm(r)
            sys.modules["daycache"].validate(c, rec, lot, CAP, days.rules[lot[3]])
            added = add(days.cache, lot, "ok", rec, label)
            checked[label if added else label+"_duplicate"] += 1
    assert checked["main"] == 341 and checked["affordable"] == 38 and not checked["support"]
    for r in r31["read"](QUANTITY):
        lot = "kucoin", 0, r["decision_utc"], r["symbol"]
        if lot not in wanted or not r["case"].endswith("/10/lot") or r["stage"] not in ("close","open"):
            continue
        if D(r["cap"]) != CAP:
            continue
        added = add(days.cache, lot, r["stage"], None, "quantity_hold")
        checked["quantity_hold" if added else "quantity_hold_duplicate"] += 1
    assert checked["quantity_hold"] == 50
    expected = {}
    for row in r31["read"](EXTRA):
        lot = key(row)
        assert D(row["cap"])==CAP and lot not in expected
        expected[lot] = row["status"]
    assert expected == {lot:days.cache[lot][0] for lot in days.cache.keys()-previous}
    return checked


def term(c, days, market, lot, problems):
    assert market.feed == lot[0] and c.v.terms(CASH) == CAP == c.TICKET
    info = dict(zip(KEY, lot, strict=True))
    saved = days.cache.get(lot)
    try:
        state, rec, used = days.lookup(info, CASH, market)
    except c.Absent as err:
        assert saved is None and D(0) <= err.debit <= CAP
        state = "unresolved" if err.debit else "missing"
        problems.append(dict(**info, status=state, when=c.v.iso(err.t), cause=err.what, debit=err.debit))
        fields = dict.fromkeys(c.SOLD, "")
        if err.debit:
            fields["debit"] = err.debit
        return dict(**info, status=state, **fields, origin="new")
    assert (saved is None) == (used == "computed")
    assert saved is None or saved == (state, rec, used)
    assert state in ("ok","open","close") and (state=="ok") == (rec is not None)
    if rec is not None:
        fields = dict(zip(c.SOLD, rec, strict=True))
        assert D(".42") <= fields["units"]*fields["buy"] < fields["debit"] <= CAP
        assert fields["net"] == fields["credit"] - fields["debit"] <= fields["gross"]
    else:
        fields = dict.fromkeys(c.SOLD, "")
    return dict(**info, status=state, **fields, origin="new" if saved is None else used)


def run(prev, r31, r29, r27, parent, gap_hash):
    assert digest(TEAM/"Freeze.json")==parent and digest(GAPS)==gap_hash
    schedules = prev["schedules"](r31, r31["read"](PICKS))
    tasks, chosen, suffix, late = expand(r31, schedules, r31["read"](SCHEDULE))
    wanted = set(tasks)
    assert len(wanted)==24920 and len(chosen)==3560 and len(suffix)==417 and not late
    gaps = set()
    for r in r31["read"](GAPS):
        lot = key(r)
        assert D(r["cap"])==CAP and lot in wanted and lot not in gaps
        gaps.add(lot)
    assert len(gaps)==16983 and not (gaps & chosen)
    c, rules = prev["load_prices"](r29)
    assert c.TIMES==r31["START"] and c.U==r31["END"] and c.H==r31["H"]
    assert c.TERMS==r31["FEES"] and tuple(c.SOURCES2)==r31["FEEDS"]
    assert tuple(c.v.TICKERS)==r31["NAMES"] and list(c.SOLD)==r31["LOT_FIELDS"]
    assert c.TICKET == CAP and c.v.FLOOR == D(".42") and c.v.FEE == D(".001")
    assert c.v.STOP == D(".85") and c.DAY==24*c.H
    proof = c.data(BASE/"Receipt.json")
    assert proof["freeze"]==PINS[BASE/"Freeze.json"] and not proof["problems"]
    assert proof["new_hash"]==PINS[BASE/"New.csv"] and proof["new_keys"]==1031
    audit, shared = prev["prior"](c,r29,r27,rules)
    days = audit.days
    assert audit.origins.keys()==chosen and len(wanted & audit.previous)==6254
    supplemental = load_extra(c,r31,days,wanted)
    assert wanted - days.cache.keys() == gaps, "inventory disagreement before market loads"
    prior_hits = len(wanted)-len(gaps)
    loaded, rows, problems = [], [], []
    per_group = {}
    for feed in r31["FEEDS"]:
        book = prev["LazyBook"](feed,lambda name:prev["local_prices"](c,rules,name))
        for lot in tasks:
            if lot[0] != feed:
                continue
            item = term(c,days,book,lot,problems)
            assert (item["origin"]=="new") == (lot in gaps)
            assert key(item)==lot
            rows.append(item)
            case = feed+"|"+str(lot[1])
            group = per_group.setdefault(case,Counter())
            group["total"] += 1
            group[item["status"]] += 1
            group["restart_subset"] += int((feed,lot[2]) in suffix)
            group["new"] += int(lot in gaps)
        if book.book is not None:
            loaded.append(feed)
        del book
    assert len(rows)==len(wanted) and {key(r) for r in rows}==wanted
    fresh = [r for r in rows if r["origin"]=="new"]
    assert len(fresh)==len(days.new)==len(gaps)==days.uses["computed"]+days.uses["withheld"]
    assert {key(r) for r in fresh}==gaps and not days.uses["shared_day"]
    assert len(problems)==days.uses["withheld"] and days.uses.total()==len(wanted)
    for item, recorded in zip(fresh,days.new,strict=True):
        assert key(item)==key(recorded) and recorded["cap"]==CAP and item["status"]==recorded["status"]
        if item["status"]=="missing":
            assert not recorded["debit"] and not item["debit"]
        else:
            assert all(item[k]==recorded[k] for k in c.SOLD)
    assert sum(g["restart_subset"] for g in per_group.values())==5838
    summary = dict(parent=parent, plan=PINS[PLAN], freeze=digest(HOME/"Freeze.json"),
                   schedule=PINS[SCHEDULE], original=PINS[PICKS], gaps=gap_hash,
                   opportunities=digest(r29["LOTS"]), original_coverage=shared, matched=len(chosen),
                   cash=CASH, cap=CAP, floor=c.v.FLOOR, late=late.total(),
                   decisions=len(chosen)//2, restart_decisions=len(suffix),
                   size=len(rows), new_keys=len(fresh), reused=prior_hits,
                   archives_loaded=loaded, per_feed_fee=per_group, extra=supplemental,
                   statuses=Counter(r["status"] for r in rows), origin=Counter(r["origin"] for r in rows),
                   missing=sum(r["status"]=="missing" for r in rows),
                   unresolved=sum(r["status"]=="unresolved" for r in rows), problems=problems)
    return rows, fresh, summary


def save(name, raw):
    with (HOME/name).open("xb") as file:
        file.write(raw)
    assert (HOME/name).read_bytes()==raw
    return digest(HOME/name)


def main():
    mode,*args = sys.argv[1:]
    pins = lock()
    prev = runpy.run_path(str(BASE/"primary.py"))
    r31,r29,r27 = prev["utilities"]()
    frozen = r31["packed"](pins)
    if mode=="seal" and not args:
        print(save("Freeze.json",frozen))
        return
    assert mode=="save" and len(args)==2
    assert (HOME/"Freeze.json").read_bytes()==frozen
    assert not any((HOME/name).exists() for name in ("Terms.csv","New.csv","Receipt.json"))
    rows, fresh, receipt = run(prev,r31,r29,r27,*args)
    fields = KEY+["status"]+r31["LOT_FIELDS"]+["origin"]
    receipt["files"] = {name:save(name,r31["csv_bytes"](data,fields))
                        for name,data in (("Terms.csv",rows),("New.csv",fresh))}
    print(save("Receipt.json",r31["packed"](receipt)))
    print(receipt["files"],receipt["statuses"],receipt["new_keys"],len(receipt["problems"]))


if __name__=="__main__":
    main()
