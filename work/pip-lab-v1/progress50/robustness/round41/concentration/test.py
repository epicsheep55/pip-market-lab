import json
import runpy
from copy import deepcopy
from fractions import Fraction as F
from pathlib import Path


analyze = runpy.run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def paired(day, symbol, pick, peers, restart="0", feed="kucoin", fee="0", phase="00"):
    picked = F(pick)
    peer = sum(map(F, peers.values()), F()) / len(peers)
    terms = {k: {"net": v} for k, v in peers.items()}
    terms[symbol] = {"net": pick}
    return dict(decision=f"{day}T{phase}:00Z", feed=feed, micro=fee, phase=phase,
                symbol=symbol, picked=picked, peer=peer, diff=picked-peer, terms=terms,
                restart=restart, missing="0", unresolved="0", category="matched",
                peer_net="rounded field ignored")


rows = [
    paired("2025-08-01", "ZEC", "1/2", {"BTC": "1/10"}),
    paired("2026-08-01", "BTC", "1/4", {"ZEC": "4/5", "SOL": "-1/5"}, "1"),
    paired("2025-08-02", "BTC", "1/5", {"ZEC": "-1/5"}),
    paired("2026-08-02", "SOL", "-1/10", {"ZEC": "3/5"}, "1"),
    paired("2026-08-03", "ZEC", "1/3", {"BTC": "1/7"}, "1", "binance", "200", "18"),
]
rows.append(dict(rows[-1], decision="2026-08-04T18:00Z", symbol="TAO", picked=None,
                 peer=None, diff=None, category="refused"))
original = deepcopy(rows)
out = json.loads(json.dumps(analyze(rows)))
assert rows == original and len(out) == 64
all_coins = out["full|kucoin|0|00|all"]
other = out["full|kucoin|0|00|other"]
assert set(all_coins) == {"ZEC", "BTC", "SOL"} and set(other) == {"BTC", "SOL"}
assert all_coins["ZEC"] == dict(n=3, removed=1, picked="7/60", peer="7/30", diff="-7/60",
                                removed_picked="1/2", removed_peer="1/10", removed_diff="2/5")
assert all_coins["BTC"] == dict(n=2, removed=2, picked="1/5", peer="7/20", diff="-3/20",
                                removed_picked="9/40", removed_peer="1/20", removed_diff="7/40")
assert other["BTC"]["n"] == 1 and other["BTC"]["peer"] == "3/5"  # ZEC remains the only peer
assert other["BTC"]["diff"] == "-7/10" and other["SOL"]["diff"] == "7/40"
assert out["restart|kucoin|0|00|other"]["SOL"]["diff"] == "-1/20"
assert out["restart|binance|200|18|all"] == {
    "ZEC": dict(n=0, removed=1, picked=None, peer=None, diff=None,
                removed_picked="1/3", removed_peer="1/7", removed_diff="4/21")}
assert out["restart|binance|200|18|other"] == {}
assert out["full|kucoin|200|00|all"] == out["full|kucoin|0|06|all"] == {}
assert out == analyze(list(reversed(rows)))

faults = [dict(peer=None), dict(diff=F(0)), dict(picked=0.5), dict(phase="01"),
          dict(symbol=""), dict(restart="2"), dict(unresolved="1"), dict(missing="1"),
          dict(picked=None, peer=None, diff=None), dict(category="refused")]
for issue in faults:
    try:
        analyze([dict(rows[0], **issue)])
    except ValueError:
        continue
    raise AssertionError(issue)
try:
    analyze([rows[0], rows[0]])
except ValueError:
    pass
else:
    raise AssertionError("Duplicate observation accepted")
print("13 synthetic scenarios passed (mixed, reversed, ten invalid rows, duplicate)")
