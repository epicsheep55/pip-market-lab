"""Challenge the independent exit routine with constructed prices and exact known cash amounts."""
from decimal import Decimal as D, ROUND_FLOOR
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE/"calculator"))
from extend import Bar, follow

RULE = dict(tick=D(".01"), minimum=D(".001"), maximum=D(10), step=D(".001"),
            quote_min=D(".1"), min_funds=D(".1"), quote_max=D(10))
ENTRY = 1
S = ENTRY + 24
QTY = D(".05")


def bar(opening="10", low="9.80", close="10"):
    values = tuple(map(D,(opening,low,close)))
    assert 0 < values[1] <= min(values[0],values[2])
    return Bar(*values)


class Prices:
    def __init__(self, data, end):
        self.records = data
        self.requested = []
        self.end = end

    def __getitem__(self, hour):
        assert ENTRY <= hour < self.end, "read outside position or exclusive horizon"
        self.requested.append(hour)
        return self.records.get(hour,bar())


def probe(name, changes, expected, reason, reference, *, fixed=".0002", buy="10", end=130,
          renewals=0, missing=None):
    tape = Prices(changes,end)
    cost, price = D(fixed), D(buy)
    debit = price * QTY + price * QTY / 1000 + cost
    result = follow(tape, RULE, ENTRY, end, QTY, price, debit, cost)
    assert result["exit"] == expected and result["reason"] == reason, (name,result)
    if reason == "unresolved":
        assert result["missing"] == missing and result["credit"] is None, (name,result)
        assert max(tape.requested,default=ENTRY-1) <= missing, (name,tape.requested)
    else:
        assert max(tape.requested) <= expected, name
        adjusted = (D(reference)*D(".999")).quantize(D(".01"),rounding=ROUND_FLOOR)
        gross = QTY*adjusted
        assert result["sell"] == adjusted and result["credit"] == gross - gross/1000 - cost, name
    attempts = result["attempts"]
    assert sum(a["extended"] for a in attempts) == renewals, (name,attempts)
    for i,a in enumerate(attempts):
        assert a["scheduled"] == S + 24*i and a["quote_hour"] == S - 2 + 24*i, name
    print(name, reason, expected, renewals)
    return attempts


def run():
    rise = bar(close="10.05")
    dip = bar(low="9.20",close="9.40")
    touch = bar(low="8.50")
    jump_down = bar("7.90","7.80","7.95")
    good = {S-2:rise}
    a = probe("lagged_quote", {**good,S-1:dip}, S+24,"time","10",renewals=1)
    assert a[0]["estimate"] == D(".5007985") and a[0]["hurdle"] == D(".5007")
    probe("ignore_unavailable_late_gain", {S-2:dip,S-1:rise},S,"time","10")
    probe("touch_at_entry", {ENTRY:touch,**good},ENTRY,"stop","8.50")
    probe("touch_at_quote", {S-2:bar(low="8.50",close="10.05")},S-2,"stop","8.50")
    a = probe("touch_overrides_renewal", {**good,S-1:touch},S-1,"stop","8.50")
    assert a[0]["approved"] and a[0]["overridden"] and not a[0]["extended"]
    probe("gap_override", {**good,S-1:jump_down},S-1,"stop","7.90")
    probe("ordinary_open_first", {S:touch},S,"time","10")
    probe("renewed_low_first", {**good,S:touch},S,"stop","8.50",renewals=1)
    probe("renewed_open_gap", {**good,S:jump_down},S,"stop","7.90",renewals=1)
    probe("same_net_as_purchase", {S-2:bar(close="10.03")},S,"time","10",buy="9.99",fixed="0")
    probe("small_fee_crosses",good,S+24,"time","10",renewals=1)
    probe("larger_fee_blocks",good,S,"time","10",fixed=".00031")
    probe("highest_fee_blocks",good,S,"time","10",fixed=".0031")
    probe("tied_record", {**good,S+22:rise},S+24,"time","10",renewals=1)
    probe("same_sell_tick", {**good,S+22:bar(close="10.05001")},S+24,"time","10",renewals=1)
    probe("above_debit_below_record", {S-2:bar(close="10.30"),S+22:rise},
          S+24,"time","10",renewals=1)
    a = probe("two_new_records", {**good,S+22:bar(close="10.20"),S+46:rise},
              S+48,"time","10",renewals=2)
    assert a[0]["estimate"] == a[1]["hurdle"] and a[1]["estimate"] == a[2]["hurdle"]
    probe("second_renewal_stop", {**good,S+22:bar(close="10.20"),S+24:touch},
          S+24,"stop","8.50",renewals=2)
    probe("stop_stays_fixed", {S-2:bar(close="11.50"),S:bar(low="8.51")},
          S+24,"time","10",renewals=1)
    probe("beyond_end",good,S,"time","10",end=S+23)
    probe("end_exclusive",good,S,"time","10",end=S+24)
    probe("just_inside_end",good,S+24,"time","10",end=S+25,renewals=1)
    probe("missing_quote", {S-2:None},None,"unresolved",None,missing=S-2)
    probe("missing_last_hour", {**good,S-1:None},None,"unresolved",None,missing=S-1)
    probe("missing_exit", {S:None},None,"unresolved",None,missing=S)
    probe("missing_during_extension", {**good,S+7:None},None,"unresolved",None,
          missing=S+7,renewals=1)
    probe("invalid_gap_sale", {S-1:bar("1",".95","1")},None,"unresolved",None,missing=S-1)
    probe("initial_day_does_not_fit",{},None,"unresolved",None,end=S,missing=S)
    probe("invalid_intermediate_sale", {S-2:bar(close="250")},None,"unresolved",None,missing=S-2)
    probe("scheduled_open_needs_no_low", {S:Bar(D(10),None,None)},S,"time","10")
    probe("renewed_open_needs_low", {**good,S:Bar(D(10),None,None)},None,"unresolved",
          None,missing=S,renewals=1)
    probe("rejection_at_second_end", {**good,S+22:bar(close="10.60")},S+24,"time",
          "10",end=S+48,renewals=1)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    run()
