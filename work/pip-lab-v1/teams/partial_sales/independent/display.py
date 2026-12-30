"""Read the static comparison payload and verify it against the independent reconstruction."""
from collections import Counter
from decimal import ROUND_FLOOR, ROUND_HALF_UP
import json
from columns import extended
from crossings import Formula
from market import BILL, D, HERE, ZERO, days_by_month, digest
from rebuild import KEY, rebuild

TEAM = HERE.parent
PAGE = TEAM / "Compare.html"
EXPECTED = ("original", "stress", "zero", "delay", "interruption", "gap_down",
            "flat_gap", "omit_full", "omit_partial", "reset")
MONTH_FIELDS = ("month", "closing", "paid", "released", "allocated", "gain", "external_spent", "release_day")


def advance(symbol, earnings, rule, prices):
    """Carry the remaining holding net of proportional selling costs, plus idle dollars."""
    rows = list(prices.values())
    last = [m[-1][1][symbol] for m in rows[60:]]
    first = [m[0][1][symbol] for m in rows[:61]]
    discounted = D("0.9995") / D("1.0005")
    holding = discounted * sum((budget-1)*last[0]/px for budget, px in
                               zip([40000]+[earnings]*60, first, strict=True) if budget)
    if earnings == 2000:
        assert abs(holding - discounted*Formula(symbol, prices).basis) < D("1e-30")
    goal = BILL - earnings
    supplied = 40000 + 60*earnings
    cash = pending = short = ZERO
    full = 0
    def cents(amount):
        return max(ZERO, amount + D("1e-30")).quantize(D("0.01"), rounding=ROUND_FLOOR)
    for j, mark in enumerate(last):
        full += int(pending == goal)
        short += goal - pending
        if j:
            holding *= mark / last[j-1]
        if j == len(last)-1:
            cash += holding - 1
            holding = ZERO
        else:
            quote = mark if rule == "exact" else rows[60+j][-2][1][symbol]
            room = holding * quote / mark + cash - 1 - supplied
            idle_cap = cents(min(goal, cash, room))
            offer = cents(min(goal, room-1))
            if offer > idle_cap:
                multiple = D("1.01") if rule == "prior_plus_1pct" else D(1)
                removal = min(holding, multiple*(offer-cash+1)*mark/quote)
                cash += removal - 1
                holding -= removal
        pending = cents(min(goal, cash, holding + cash - int(holding > 0) - supplied))
        cash -= pending
        assert cash >= -D("1e-30")
    return dict(full_of_54=full, all_gap=short, free_final_cash=cash)


def main():
    accounts, months, breaks = rebuild()
    extra = extended(accounts, months, breaks)
    pairs = {tuple(r[k] for k in KEY[:-1]): r for r in extra["Pairs"]}
    prices = days_by_month()
    marks = Counter()
    errors = Counter()
    def verify(section, observed, expected, tolerance=D("1e-5"), scale=1):
        if isinstance(expected, str):
            assert observed == expected
        else:
            difference = abs(D(observed)-D(expected))
            assert difference <= tolerance, (section, observed, expected)
            fmt = lambda v: (D(v)*scale).quantize(D(".01"), rounding=ROUND_HALF_UP)
            assert fmt(observed) == fmt(expected), (section, observed, expected)
            errors[section] = max(errors[section], difference)
        marks[section] += 1
    checks = json.loads((TEAM/"view"/"Display.json").read_text())
    items = {"page_sha256":PAGE,"script_sha256":TEAM/"view"/"test_view.cjs",
             "template_sha256":TEAM/"view"/"Compare.template","generator_sha256":TEAM/"view"/"render.py"}
    for k, path in items.items():
        assert digest(path) == checks[k]
    text = PAGE.read_text(encoding="utf-8")
    payload = json.loads(text.split('<script id="data" type="application/json">')[1].split('</script>')[0],
                         parse_float=D)
    wanted = {f"{s}_{a}_{name}" for s in ("QQQ", "SPY", "IEF") for a in (0,1000,2000) for name in EXPECTED}
    assert set(payload) == wanted
    for label, data in payload.items():
        fund, stream, setting = label.split("_", 2)
        money = int(stream)
        start = "2021-01" if setting == "reset" else "2017-01"
        cost = setting if setting in ("stress", "zero") else "standard"
        scenario = "base" if setting in ("original", "reset", "stress", "zero") else setting
        target = (start, fund, money, cost, scenario)
        pair = pairs[target]
        verify("pair", data["omit"][0], pair["omitted_from"])
        verify("pair", data["omit"][1], pair["omitted_to"])
        for key in ("gain_difference","fees_saved","gap_gross_difference","other_gross_difference",
                    "allocation_difference","final_cash_difference","shortfall_reduction"):
            verify("pair", data[key], pair[key])
        for p in ("full", "partial"):
            case = target + (p,)
            for key, reported in data[p].items():
                if key == "months":
                    for raw, expected in zip(reported, months[case][60:], strict=True):
                        for found, field in zip(raw, MONTH_FIELDS, strict=True):
                            verify("month", found, expected[field], D("0.000000051"))
                else:
                    verify("account", reported, accounts[case][key], D("1e-9") if key == "drawdown" else D("1e-5"),
                           100 if key == "drawdown" else 1)
        assert ("timing" in data) == (setting == "original" and fund in ("QQQ","SPY"))
        if "timing" in data:
            for rule in ("exact", "prior", "prior_plus_1pct"):
                for k, value in advance(fund, money, rule, prices).items():
                    verify("timing", data["timing"][rule][k], value, D(".005") if k == "free_final_cash" else ZERO)
    assert marks == {"pair":810,"account":3780,"month":70848,"timing":54}
    result = dict(pairs=len(payload), values_verified=marks, total=sum(marks.values()),
                  max_absolute_difference=errors, page_hash=checks["page_sha256"],
                  independent_payload_only=True, matched_to_displayed_precision=True, browser_layout_tested_by_lead=True,
                  source_hashes={f:digest(HERE/f) for f in ["display.py","../view/Display.json","../close_risk/Plan.md",
                                                           "Agreement.json","Crossings.json"]})
    output = json.dumps(result, indent=2, default=str)+"\n"
    (HERE / "Display.json").write_text(output, encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
