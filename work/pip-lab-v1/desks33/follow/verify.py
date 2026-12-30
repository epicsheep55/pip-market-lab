"""Offline checks. The preserved decision report never contains a test price."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
KEY = ("country","venue","symbol","instrument_id")


def local(name):
    return run_path(str(HERE/name))


def synthetic_id(index):
    partial = "BBG0TST" + f"{index:04d}"
    check = sum(sum(map(int,str(int(c,36)*(1+i%2)))) for i,c in enumerate(partial))
    return partial + str(-check%10)


def artificial(country, selected, window):
    """Invented data. The public importer must reject these marked fixtures."""
    price = [(LAB/"world33/close_pair/header.csv").read_text(encoding="ascii").strip()]
    roster = [(LAB/"world33/year_turn/roster_header.csv").read_text(encoding="ascii").strip()]
    def timestamp(offset):
        t = datetime.fromisoformat(window["available_after_utc"])+timedelta(seconds=offset)
        return t.isoformat().replace("+00:00","Z")
    day, prior = window["second"]["day"], window["first"]["day"]
    for n, row in enumerate(selected,1):
        assert row["country"]==country
        prefix = ",".join(row[k] for k in KEY)
        if country=="IL":
            unit, ccy, issue = "agorot", "ILS", row["instrument_id"]
            current, previous = str(1000+n), "1000"
        else:
            unit, ccy, issue = "major", "USD", synthetic_id(n)
            current, previous = f"20.{n:02d}", "20"
        price.append(f"{prefix},{ccy},{unit},{day},{current},{prior},{previous},synthetic,"
                     f"syntheticPair{n},{timestamp(2)},{timestamp(5)},close,unadjusted,verified_no_actions,yes")
        roster.append(f"{prefix},{row['kind']},{ccy},{day},{prior},{issue},{issue},"
                      f"active_regular,active_regular,{prior},{day},verified_no_actions,synthetic_roster,"
                      f"syntheticDirectory{n},syntheticChanges{n},{timestamp(1)},{timestamp(8)},yes")
    def encode(lines):
        return ("\n".join(lines)+"\n").encode("ascii")
    return encode(price),encode(roster),timestamp(9)


def controls(api,expected):
    report = api["follow"]()
    assert report["summary"]==dict(denominator=20,observed=0,gap=10,archive=6,risk_hold=4)
    assert report["status"]=="missing" and not report["synthetic"]
    assert all(r["pair"] is None for r in report["observations"])
    indexed = {tuple(r[k] for k in KEY):r for r in expected}
    assert len(indexed)==20
    for r in report["observations"]:
        e = indexed[tuple(r[k] for k in KEY)]
        w = report["windows"][r["country"]]
        assert all(w[k]==e[k] for k in ("first","second","expires_utc"))
        assert e["stage"]==r["stage"] and e["cutoff"]==report["decision_utc"]
    unblocked = {country:[r for r in report["observations"]
        if r["country"]==country and r["state"]=="gap"] for country in ("US","IL")}
    us, il = [artificial(c,unblocked[c],report["windows"][c]) for c in ("US","IL")]
    assert len(unblocked["US"])==7 and len(unblocked["IL"])==3
    for packet in (us,il):
        public = api["follow"](*packet)
        assert public["status"]=="rejected" and public["summary"]["observed"]==0
    combined = api["_follow_windows"](us=us,il=il,cutoff=us[2],synthetic=True)
    assert combined["summary"]==dict(denominator=20,observed=10,gap=0,archive=6,risk_hold=4)
    assert combined["synthetic"] and not combined["live_authority"] and not combined["orders"]
    for row in combined["observations"]:
        if row["stage"] in ("archive","risk_hold"):
            assert row["pair"] is None
            continue
        pair = row["pair"]
        assert pair["evidence"]=="synthetic" and not pair["independently_verified"]
        assert row["state"]=="observed" and pair["unit"]=="major"
        clock = report["windows"][row["country"]]
        at = datetime.fromisoformat(clock["available_after_utc"]) + timedelta(seconds=8)
        assert datetime.fromisoformat(pair["available_utc"])==at
        assert pair["currency"]==("ILS" if row["country"]=="IL" else "USD")
        assert pair["prior"]==("10" if row["country"]=="IL" else "20")
        assert pair["prior_asof"]==clock["first"]["day"] and pair["asof"]==clock["second"]["day"]
    # One shared cutoff would select the wrong second day in the other market.
    assert api["_follow"](il[0],il[1],us[2],synthetic=True)["status"]=="rejected"
    partial = api["_follow_windows"](us=us,il=il,cutoff=il[2],synthetic=True)
    assert partial["status"]=="partial" and partial["summary"]["observed"]==3
    assert all(o["pair"] is None for o in partial["observations"] if o["country"]=="US")
    assert api["follow_windows"](us=us,il=il,cutoff=us[2])["summary"]["observed"]==0
    # Editing a result copy must not influence the next invocation.
    combined["observations"][0]["gaps"].clear()
    combined["windows"]["IL"]["first"]["day"]="invalid"
    assert report==api["follow"]()
    return dict(fictitious=True,eligible_rows_tested=10,windows=2,
                supplier_path_refused_synthetic=True,post_cutoff_market_withheld=True,
                shared_cutoff_rejected=True,closed_rows_retained=10)


def cli():
    dry = local("inspect_local.py")["main"]
    # Read no clock-dependent prices. The monitor uses the actual UTC clock.
    inputs = ([],["--cutoff"],["--cutoff","2027-01-04T21:05:00Z"],
        [str(LAB/"world33/close_pair/header.csv"),str(LAB/"world33/year_turn/roster_header.csv")])
    for args in inputs:
        capture = StringIO()
        with redirect_stdout(capture):
            status = dry(args)
        text = capture.getvalue()
        output = json.loads(text)
        assert output["summary"]==dict(denominator=20,observed=0,gap=10,risk_hold=4,archive=6)
        assert not output["orders"] and not output["independently_verified"]
        assert status==2 if args else status in (0,2)
        assert all(arg not in text for arg in args) and "prices.csv" not in text
    return dict(no_input_gaps=10, invalid_inputs_held=3)


def check():
    people=json.loads((HERE/"Owners.json").read_bytes())
    assert [p["id"] for p in people]==["routing","barriers","critic"]
    assert all((HERE/p["file"]).is_file() for p in people)
    api = local("follow.py")
    barriers = local("barriers/check.py")
    assert api["follow"]()==json.loads((HERE/"Gaps.json").read_bytes())
    return dict(offline_only=True, measured_pairs=0, observed_external_files=0,
                subject_sha256=sha256((HERE/"follow.py").read_bytes()).hexdigest(),
                cli=cli(), inventory=barriers["check"](),
                synthetic=controls(api,barriers["expected"]()),
                independent_challenge=local("critic/check.py")["check"]())


if __name__=="__main__":
    actual=check()
    if json.loads(json.dumps(actual))!=json.loads((HERE/"Result.json").read_bytes()):
        raise ValueError("Study result changed")
    print(json.dumps(dict(denominator=20,observed=actual["measured_pairs"],orders=0,
                          test_only=actual["synthetic"])))
