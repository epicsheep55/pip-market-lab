"""Compare only the independent saved aggregates and the operator's aggregate counts."""
from pathlib import Path
import json
import sys

assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
HERE=Path(__file__).resolve().parent
saved=json.loads((HERE/"Result.json").read_bytes())
counts=json.loads((HERE.parents[1]/"steps/impact/Counts.json").read_bytes())
assert saved["rows_sha256"]==counts["rows"] and saved["coverage"]["ok"]
assert not saved["approval_granted"] and counts["permission"] is False
assert saved["forward_trades"]==counts["forward_trades"]==0
assert counts["public_only"] is True and counts["disarmed_checks"]==2
for name in ("all","guard","guard50"):
    r=saved[name]
    group=r["within_group"]
    check=dict(reviews=r["rows"],pools=r["pools"],pool_sizes=r["pool_sizes"],
        quote=r["quote_reasons"],reason=r["macro_reasons"],size=r["sizes"],impact=r["impact_kind"],
        bands=r["band"],base=r["pool_base"],sides=r["side"],exit_skipped=r["exit_skipped"],
        compound=r["category"]["mixed_route_impact"],repeats=group["later"]["rows"],
        changed=group["changed_later_rows"],later_macro=group["later"]["macro_yes"],
        later_usable=group["later"]["usable"],usable=r["usable"])
    assert check==counts[name], name
    assert group["first"]["rows"]+group["later"]["rows"]==r["rows"]
    assert sum(c["count"] for c in r["classified"])==r["rows"]
    assert group["first"]==r["first_before_filter"]
    assert r["category"]["above_buy"]==r["exit_skipped"]==group["later"]["category"]["above_buy"]
    assert all(c["side"]=="sale" for c in r["classified"] if c["kind"]=="above" and c["route_also"])
    print(name,len(check),"aggregate fields match")
