"""Offline fee illustration using the recorded public schedule. No order or network access."""
from decimal import Decimal as D, ROUND_CEILING
from hashlib import sha256
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent


def verify():
    raw = (HERE / "Sources.json").read_bytes()
    assert sha256(raw).hexdigest() == "d71fe2b5690a03cdee6fffb5361825e825fd29aeaa4a8923178a8ee7340dd687"
    assert sha256((HERE.parent / "Plan.md").read_bytes()).hexdigest() == "812302579a67f4308df5c3b632fea1545d479f11bb3a35909535ec93bd7abf15"
    sources = json.loads(raw)["first_reads"]
    assert len(sources) == 6 and all(len(bytes.fromhex(s["sha256"])) == 32 for s in sources.values())
    assert sources["entry"]["minimum_opening_buy_usd"] == "1.00"
    assert sources["entry"]["documented_minimum_sale_usd"] is None
    assert sources["country"]["israel_live_eligibility"] is None
    assert not sources["paper"]["regulatory_charges"] and not sources["paper"]["dividends"]
    rule = sources["schedule"]
    cat = D(rule["page_3_cat_per_nms_share_usd"])
    sec = D(rule["page_3_sec_per_sale_usd"])
    assert D(rule["page_3_taf_per_share_usd"]) == 0

    def cents(x):
        return x.quantize(D(".01"), rounding=ROUND_CEILING)

    # Two synthetic $3 entries in one account and two $3 exits on a later date.
    units, sales = (D(".01"), D(".02")), (D(3), D(3))
    first = cents(sum(units)*cat)
    last = cents(sum(units)*cat) + cents(sum(sales)*sec)
    per_ticket = 2*sum(cents(q*cat) for q in units) + sum(cents(v*sec) for v in sales)
    assert (first, last, first+last, per_ticket) == tuple(map(D, (".01", ".02", ".03", ".06")))
    return dict(research_only=True, orders=0, opening_usd=str(first), closing_usd=str(last),
                daily_account_usd=str(first+last), alternative_per_ticket_usd=str(per_ticket),
                assumed_sale_cutoff_usd="1.00", documented_sale_floor_usd=None)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
