"""Hypothetical account arithmetic only. No prices or score inputs."""
from decimal import Decimal as D, localcontext
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def solve():
    ref = json.loads((ROOT / "independent/Match.json").read_bytes())
    prior = ref["single_stock_gain_percent_with_flat_fund_and_no_cost"]
    rows = []
    with localcontext() as ctx:
        ctx.prec = 54
        principal, month = D(40000), D(4000)
        rate = (1 + 12*month/principal) ** (D(1)/12) - 1
        if abs((1+rate)**12*principal - 88000) > D("1e-41"):
            raise ValueError("annual arithmetic")
        for k in (1, 2):
            stocks = principal * k / 10
            fund = principal - stocks
            annualized = rate * principal / stocks
            if D(prior[str(k)]["constant_compounded_percent"]) != D(f"{annualized*100:.6f}"):
                raise ValueError("independent smooth test")
            if D(prior[str(k)]["single_month_percent"]) != month / stocks * 100:
                raise ValueError("independent monthly test")
            for change in (-5, 0, 2):
                gain = fund * change / 100
                hurdle = (month-gain) / stocks
                if gain + hurdle*stocks != month:
                    raise ValueError("example")
                rows.append(dict(direct_slots=k,fund_percent=change,
                                 direct_mean_required_percent=f"{100*hurdle:.2f}",
                                 fund_gain_usd=f"{gain:.2f}",direct_gain_usd=f"{month-gain:.2f}"))
        return {"initial_usd": "40000", "target_month_usd": "4000", "costs": "excluded",
                "examples":rows, "constant_growth_percent":f"{rate*100:.6f}",
                "constant_if_flat_fund_two_direct_percent":f"{rate*500:.6f}"}


if __name__ == "__main__":
    b = (json.dumps(solve(), sort_keys=True, indent=2) + "\n").encode()
    path = ROOT / "Hurdles.json"
    if not path.exists():
        with path.open("xb") as f:
            f.write(b)
    if b != path.read_bytes():
        raise ValueError("arithmetic changed")
    print(b.decode())
