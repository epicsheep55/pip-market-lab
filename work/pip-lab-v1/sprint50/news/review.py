"""Read-only PIP-608 review. No observation, timed operation, configuration or output file."""
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1] / "pulse33/operator/yearend"
VERSION = "be4ea6a826e3a8d9b835102221f8563d9a63b945a1ae41d84f9d521c4ab36d4a"
PARTS = (".started", ".raw.json", ".json")


def require(value, reason):
    if not value:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def load_study():
    """Check the complete original manifest before importing the offline calculations."""
    data = (STUDY / "Frozen.json").read_bytes()
    require(digest(data) == VERSION, "different study manifest")
    for name, expected in json.loads(data)["files"].items():
        require(digest((STUDY / name).read_bytes()) == expected, "changed study input")
    return runpy.run_path(str(STUDY / "study.py"))


def budget(s):
    # Reconstruct the dated public illustration, never read the legacy configuration.
    model = s["M"]["guard"]
    return model["compare"](model["EXPECTED"], Decimal("340.06"))


def verified(s, files, slot, opening=None):
    """Verify every saved byte against the receipt and the independently checked replay."""
    encode, ns = s["encode"], s["ns"]
    decode = s["M"]["decode"]
    raw = files[slot + ".raw.json"]
    data = decode(raw)
    start = decode(files[slot + ".started"])
    seal = decode(files[slot + ".seal.json"])
    hashes = {suffix: digest(files[slot + suffix]) for suffix in PARTS}
    expected = dict(slot=slot, recorded=seal["recorded"], version=VERSION, hashes=hashes)
    require(encode(expected) == files[slot + ".seal.json"], "receipt mismatch")
    link = digest(files["opening.seal.json"]) if opening else None
    reservation = dict(slot=slot, time=start["time"], version=VERSION, opening=link)
    require(encode(reservation) == files[slot + ".started"], "reservation or link mismatch")
    require(data["slot"] == slot and encode(data) == raw, "unexpected raw record")
    begin, recorded = ns(start["time"]), ns(seal["recorded"])
    require(s["inside"](slot, begin) and begin <= ns(data["started"]) and
            ns(data["seen"]) <= recorded, "receipt chronology")
    if opening:
        require(opening["sealed_ns"] < begin and opening["locked"], "no prior locked entry")
    else:
        require(recorded < s["SLOTS"]["later"], "late opening seal")
    checked = s["derive"](data)
    proof = dict(source=data, raw_hash=digest(raw), checked=checked, start=start,
                 guard=budget(s), version=VERSION)
    require(encode(proof) == files[slot + ".json"], "saved decision differs from replay")
    return dict(source=data, checked=checked, sealed_ns=recorded,
                locked=any(h["size"] > 0 for h in checked["holdings"].values()))


def explain_pair(choice, result):
    if choice["reason"] != "paired":
        return dict(state="no pair", reason=choice["reason"])
    if result is None:
        return dict(state="opening selection only")
    a, b = choice["news"], choice["control"]
    states = {k: result["results"][k]["status"] for k in (a, b)}
    if any(v != "priced" for v in states.values()):
        return dict(state="unpriced comparison", legs=states)
    # Compare exact fractions. A positive difference can coexist with losses on both legs.
    tests = {}
    for fee in ("0", "5", "20"):
        left, right = (result["results"][k]["cases"][fee] for k in (a, b))
        diff = Fraction(*left["ratio"]) - Fraction(*right["ratio"])
        tests[fee] = dict(tagged_minus_control_pp=result["tagged_minus_control_pp"][fee],
                          tagged_ahead=diff > 0, tagged_net_usd=left["net"],
                          control_net_usd=right["net"], tagged_beats_cash=Fraction(left["net"]) > 0,
                          control_beats_cash=Fraction(right["net"]) > 0)
    return dict(state="one modeled pair", cases=tests,
                ahead_at_both_costs=all(tests[k]["tagged_ahead"] for k in ("5", "20")),
                above_cash_at_both_costs=all(tests[k]["tagged_beats_cash"] for k in ("5", "20")))


def review(s, files):
    """Accept a snapshot of public evidence only. Missing data never become zero returns."""
    require("HOLD" not in files, "study withheld")
    first_present = "opening.seal.json" in files
    second_present = "later.seal.json" in files
    attempted = any(name.startswith("later.") for name in files)
    final = "Result.json" in files
    if not first_present:
        require(not (attempted or final), "later evidence without sealed opening")
        return {"state": "unsealed opening" if files else "no sealed evidence", "pair": None}
    first = verified(s, files, "opening")
    require(not attempted or first["locked"], "later attempt without quantity")
    second = verified(s, files, "later", first) if second_present else None
    a, opening = first["source"], first["checked"]
    b, later = (second["source"], second["checked"]) if second else (None, None)
    result = None
    if final:
        result = s["outcome"](a, b)
        require(s["encode"](result) == files["Result.json"], "result differs from complete replay")
        if not first["locked"]:
            state = "no quantity to price"
        elif second:
            state = "reviewed sealed pair of readings"
        else:
            state = "reported missing later reading"
    elif second:
        state = "sealed readings awaiting result"
    elif attempted:
        state = "unsealed later reading"
    else:
        state = "opening only" if first["locked"] else "no quantity to price"
    # Read the three pure explanations only after reproducing the saved decisions.
    flow = runpy.run_path(str(HERE / "flow/flow.py"))["breakdown"]
    quotes = runpy.run_path(str(HERE / "quotes/reasons.py"))
    cash = runpy.run_path(str(HERE / "cash/projection.py"))["project"]
    prices = quotes["explain"](a, opening, b if final else None, later if final else None, result)
    if second and not final:
        prices["unscored_later_panel"] = quotes["check_panel"](b, later["panel"])
    return dict(state=state, later_attempt_present=attempted,
                later_expiry_needs_review=bool(first["locked"] and final and not second),
                opening_seal=digest(files["opening.seal.json"]),
                later_seal=digest(files["later.seal.json"]) if second else None,
                result_sha256=digest(files["Result.json"]) if final else None,
                receipts_utc=dict(news=a["news_seen"], opening=a["seen"], later=b["seen"] if b else None),
                selection=opening["selection"], news_flow=flow(a, opening),
                pair=explain_pair(opening["selection"], result),
                prices=prices,
                cash=cash(result) if final else None, eight_usd="8.00", qualifying_sales=0)


def saved():
    """Only sealed, named public evidence can be read. Do not open incomplete attempts."""
    files = {}
    for slot in ("opening", "later"):
        seal = slot + ".seal.json"
        if (STUDY / seal).exists():
            for name in [seal, *(slot + part for part in PARTS)]:
                files[name] = (STUDY / name).read_bytes()
        elif any((STUDY / (slot + part)).exists() for part in PARTS):
            files[slot + ".incomplete"] = b""
    if (STUDY / "Result.json").exists():
        files["Result.json"] = (STUDY / "Result.json").read_bytes()
    if (STUDY / "HOLD").exists():
        files["HOLD"] = b""
    return files


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__, "use Python 3.12 -B -I -S")
    require(sys.argv[1:] == ["sealed"], "use sealed to inspect existing evidence only")
    print(json.dumps(review(load_study(), saved()), sort_keys=True, indent=2, allow_nan=False))
