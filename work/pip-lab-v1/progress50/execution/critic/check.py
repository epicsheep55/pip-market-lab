"""Offline evidence audit. Synthetic proceeds and costs in millionths of $1."""
import json
from pathlib import Path

study = Path(__file__).resolve().parents[3] / "runs/brief29"
def read(file):
    return json.loads((study / file).read_text(encoding="utf-8"))

costs = read("margin/Summary.json")["costs"]
public = read("AfterRestart.json")["fee_per_side_in_millionths"]["3100"]
counts = read("resale/Coverage.json")["counts"]
within = counts["within"]
assert costs["0"]["sales"] == 266 and costs["0"]["cash"] == "8.069510273074"
assert public["meet_chart_and_cost"] == 12 == within["count"] + counts["outside"]["count"]
assert within["count"] == 7 and within["periods"]["15-30"] == dict(absent=1, larger=1, later_quote=5)
assert within["count"] == 7 and within["periods"]["45-55"] == dict(absent=2, later_quote=5)

# Same invented token, quantity and time. Quotes already include spread.
buy, resale = 500000, 502000
spot_fees = (buy + resale) // 1000
route_fees = 2 * 3100
assert resale - buy - spot_fees == 998
assert resale - buy - route_fees == -4200

def hypothetical_net(fee_key, fees):
    return resale - buy - fees if fee_key == ("B", "swap") else None

assert hypothetical_net(("A", "swap"), spot_fees) is None
assert hypothetical_net(("B", "spot"), spot_fees) is None
assert hypothetical_net(("B", "swap"), route_fees) == -4200
print("9/9 checks: 4 archived, 2 fee calculations, 3 venue/product controls")
