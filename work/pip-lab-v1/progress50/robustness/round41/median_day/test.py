"""Synthetic coverage checks with no historical decisions or prices."""
import runpy
from fractions import Fraction as F
from pathlib import Path

lib = runpy.run_path(str(Path(__file__).with_name("module.py")))
one = lib["_one"]


def sample(status, peer_names):
    base = dict(feed="kucoin", micro="0", decision="2026-08-01T00:00Z")
    names = set(peer_names)
    terms = {}
    for name in lib["NAMES"]:
        state = status if name == "BTC" else ("ok" if name in names else "close")
        term = dict(base, symbol=name, status=state, debit="", credit="", net="", exit="")
        if state == "ok":
            net = "0.1" if name == "BTC" else ("0.2" if name == "ZEC" else "-0.1")
            term.update(debit="0.5", credit=str(F("0.5") + F(net)), net=net, exit="2026-08-02T01:00Z")
        terms[name] = term
    matched = status == "ok" and bool(names)
    peer = sum((F(terms[k]["net"]) for k in names), F(0)) / len(names) if matched else None
    return dict(base, terms=terms, status=status, symbol="BTC", missing="0", unresolved="0",
                close=str(sum(t["status"] == "close" for t in terms.values())), open=str(int(status == "open")),
                known_ok=str(len(names) + (status == "ok")), peers=str(len(names)),
                peer_symbols=" ".join(sorted(names)),
                category=("matched" if matched else "sole" if status == "ok" else "refused"),
                picked=F("0.1") if matched else None, peer=peer, diff=F("0.1") - peer if matched else None)


matched = sample("ok", ["ZEC", "ETH"])
assert one(matched)[0]["peer_orders"] == 2 and matched["peer"] == F("0.05")
assert one(sample("ok", []))[0]["sole"] == 1
assert one(sample("close", []))[0]["none"] == 1
for status in ("close", "open"):
    result = one(sample(status, ["ZEC"]))[0]
    assert result["refused_" + status] == result["failed_with_peers"] == 1
    assert result["peer_orders"] == result["matched"] == 0 and result["all_eligible_peers"] == 1

for bad in [dict(matched, missing="1"), dict(matched, unresolved="1"), dict(matched, peer=F(0)),
            dict(matched, terms={k: v for k, v in matched["terms"].items() if k != "BTC"}),
            dict(matched, terms={k: v for k, v in matched["terms"].items() if k != "ZEC"}),
            dict(matched, peer_symbols="BTC ETH"), dict(sample("open", ["ZEC"]), picked=F(1))]:
    try:
        one(bad)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid coverage accepted")
for w in lib["START"]:
    for p in lib["PHASES"]:
        assert lib["_clock"](w, p) == 1
print("5 eligible/refusal cases, 7 corrupted inputs and 8 clock checks passed")
