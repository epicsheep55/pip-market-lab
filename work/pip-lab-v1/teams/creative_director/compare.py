"""PIP-269. Local conditional operating models. Uses only six team directories."""
from decimal import Decimal as D, getcontext, ROUND_CEILING, ROUND_HALF_UP
from pathlib import Path
import hashlib, json, sys

getcontext().prec = 40
ROOT = Path(__file__).resolve().parent
NAMES = ("license", "earnin", "tenders", "recovery", "market")
WAGE = D(40)
TARGET = D(4000)
ZERO = D(0)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(name):
    model = ROOT / name / "Model.json"
    data = json.loads(model.read_text(encoding="utf-8-sig"), parse_int=D, parse_float=D)
    assert data["frequency"] in ("monthly", "once")
    for k, value in data.items():
        if k not in ("label", "frequency"):
            assert value >= 0, (name, k)
    assert data["fee_rate"] < 1 and data["churn_rate"] <= 1
    assert data["lag_months"] == int(data["lag_months"])
    return data


def shown(n, digits=2):
    return float(D(n).quantize(D(10) ** (-digits), rounding=ROUND_HALF_UP))


def scale(m):
    replace = m["churn_rate"] if m["frequency"] == "monthly" else D(1)
    service = m["variable_cash"] + m["fulfillment_hours"] * WAGE
    acquisition = (m["cac_cash"] + m["cac_hours"] * WAGE) * replace
    contribution = m["price"] * (1 - m["fee_rate"]) - service - acquisition
    burden = m["fixed_cash"] + m["fixed_hours"] * WAGE + (m["setup_cash"] + m["setup_hours"] * WAGE) / 12
    out = dict(replacement=shown(replace, 4), unit_contribution=shown(contribution, 4),
               monthly_burden_including_setup=shown(burden), stated_cap=int(m["cap_active"]),
               max_economic_surplus_at_cap=shown(m["cap_active"] * contribution - burden),
               required_active=None)
    if contribution <= 0:
        return out
    n = int(((TARGET + burden) / contribution).to_integral_value(rounding=ROUND_CEILING))
    hours = m["fixed_hours"] + n * (m["fulfillment_hours"] + replace * m["cac_hours"])
    at_target = contribution * n - burden
    assert at_target >= TARGET and at_target - contribution < TARGET
    out.update(required_active=n, required_new_monthly=shown(n * replace, 4),
               hours_at_target=shown(hours), target_in_cap=n <= m["cap_active"],
               replacement_in_plan=n * replace <= m["new_per_month"], hours_in_limit=hours <= 80,
               after_costs_at_threshold=shown(at_target), one_fewer=shown(at_target - contribution),
               half_price=shown(at_target - n * m["price"] * (1 - m["fee_rate"]) / 2),
               gross_at_threshold=shown(n * m["price"]),
               minimum_price_at_cap=shown(((TARGET + burden) / m["cap_active"] + service + acquisition) / (1 - m["fee_rate"]), 4))
    return out


def path(m, mode):
    assert mode in ("base", "stress", "zero")
    stress = mode == "stress"
    lag = int(m["lag_months"]) + int(stress)
    price = m["price"] * (D("0.8") if stress else 1)
    starts = m["new_per_month"] * dict(base=D(1), stress=D("0.5"), zero=ZERO)[mode]
    churn = min(1, m["churn_rate"] * (2 if stress else 1)) if m["frequency"] == "monthly" else D(1)
    acq = D("1.5") if stress else D(1)
    active = ZERO
    cash, net = -m["setup_cash"], -m["setup_cash"] - WAGE * m["setup_hours"]
    pref_cash = end_cash = -cash
    pref_net = end_net = -net
    rows, accrued, results, hours_used = [], [], [], []
    for month in range(1, 17):
        retained = active * (1 - churn)
        new = min(starts, m["cap_active"] - retained)
        active = new + retained
        assert 0 <= active <= m["cap_active"] and 0 <= new <= starts
        accrued.append(active * price)
        gross = ZERO if month <= lag else accrued[month - lag - 1]
        fees = gross * m["fee_rate"]
        cost = m["fixed_cash"] + m["variable_cash"] * active + m["cac_cash"] * new * acq
        hours = m["fixed_hours"] + m["fulfillment_hours"] * active + m["cac_hours"] * new * acq
        pref_cash = max(pref_cash, cost - cash)
        pref_net = max(pref_net, cost + hours * WAGE - net)
        delta = gross - fees - cost
        result = delta - WAGE * hours
        cash += delta
        net += result
        end_cash = max(end_cash, -cash)
        end_net = max(end_net, -net)
        results.append(result)
        hours_used.append(hours)
        rows.append(dict(month=month, active=shown(active, 5), new=shown(new, 5),
                         expected_earned=shown(accrued[-1]), gross_received=shown(gross), fees=shown(fees),
                         other_cash_cost=shown(cost), hours=shown(hours, 4), cash_after_costs=shown(delta),
                         economic_net=shown(result), cumulative_cash=shown(cash), cumulative_net=shown(net)))
        if month == 12:
            net12, cash12 = net, cash
            gross12 = sum(accrued[:max(0, 12 - lag)], ZERO)
    uncollected = sum(accrued[max(0, 16 - lag):], ZERO) * (1 - m["fee_rate"])
    assert abs(net - cash + WAGE * (sum(hours_used) + m["setup_hours"])) < D("1e-23")
    assert abs(net - net12 - sum(results[12:])) < D("1e-23")
    return dict(launch_cost=shown(m["setup_cash"]), launch_hours=shown(m["setup_hours"]),
                year1_gross_received=shown(gross12), year1_cash=shown(cash12),
                year1_hours=shown(sum(hours_used[:12]) + m["setup_hours"]),
                year1_net=shown(net12), year1_avg=shown(net12 / 12), year1_target=net12 >= TARGET * 12,
                year1_hit_months=sum(x >= TARGET for x in results[:12]),
                year1_loss_months=sum(x < 0 for x in results[:12]), year1_worst=shown(min(results[:12])),
                last4_avg=shown((net - net12) / 4), net16=shown(net), cash16=shown(cash), target16=net >= TARGET * 16,
                first_hit=next((i for i, x in enumerate(results, 1) if x >= TARGET), None),
                hit_months=sum(x >= TARGET for x in results), loss_months=sum(x < 0 for x in results),
                worst=shown(min(results)), peak_hours=shown(max(hours_used)), months_over_80h=sum(h > 80 for h in hours_used),
                uncollected_after_fees=shown(uncollected), max_end_cash_gap=shown(end_cash), max_end_paid_gap=shown(end_net),
                prefund_cash=shown(pref_cash), prefund_including_time=shown(pref_net), cash_fits_8=pref_cash <= 8,
                fully_costed_fits_8=pref_net <= 8, months=rows)


def build():
    assert sys.version_info[:2] == (3, 12)
    out = {"scope":"Conditional business models only. No paid demand, investor gains or tax estimates.",
           "wage":40, "monthly_goal":4000, "duration_months":16, "setup_month":0, "cases":{},
           "sha256":{p.name:digest(p) for p in [ROOT / "Plan.md", ROOT / "Challenge.md", Path(__file__)]}}
    for name in NAMES:
        data = load(name)
        out["sha256"][name + "/Model.json"] = digest(ROOT / name / "Model.json")
        trial = dict(scale=scale(data), **{mode:path(data, mode) for mode in ("base", "stress", "zero")})
        out["cases"][name] = trial
    return out


if __name__ == "__main__":
    output = build()
    payload = json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    file = ROOT / "Cashflows.json"
    if file.exists():
        assert file.read_text(encoding="utf-8") == payload, "New version needs a new receipt"
    else:
        file.write_text(payload, encoding="utf-8")
    for name, c in output["cases"].items():
        print(name, c["scale"])
        print({k:v for k,v in c["base"].items() if k!="months"})
        print("stress", c["stress"]["year1_net"], c["stress"]["last4_avg"], "no demand", c["zero"]["year1_net"])
