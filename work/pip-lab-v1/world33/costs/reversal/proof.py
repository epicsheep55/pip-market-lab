"""Pure synthetic ILS comparison. No data reader or real settlement assumptions."""

from fractions import Fraction as F


def _witness(buy_scale=1, sell_scale=1, reuse=False):
    # Work in agorot until conversion. A scale of 100 simulates a wrong label.
    buy = 2 * 700 * buy_scale
    sell = 2 * 750 * sell_scale
    debit = buy + F(buy, 100) + 7
    recovery = sell - F(2 * sell, 100) - 21
    # Each USD buys 350 or 420 agorot on its fictional effective date.
    rates = {"2026-11-02": 350, "2026-11-05": 420}
    cost = debit / rates["2026-11-02"]
    returned = recovery / rates["2026-11-02" if reuse else "2026-11-05"]
    return debit, recovery, cost, returned


def check(compare) -> int:
    """Compare the caller against exact agorot witnesses. Return scenario count."""
    debit, recovery, cost, returned = _witness()
    assert (debit, recovery) == (1421, 1449)
    assert (cost, returned) == (F("4.06"), F("3.45"))
    assert (recovery - debit) / debit == F(4, 203)
    assert (returned - cost) / cost == -F(61, 406)
    _, _, wrong_cost, wrong_back = _witness(100, 100)
    assert wrong_cost == F("404.02") and wrong_cost != 100 * cost
    assert wrong_back == F("349.95") and wrong_back - wrong_cost == -F("54.07")
    assert _witness(reuse=True)[3] - cost == F(".08") > 0 > returned - cost

    def scenario(*, rates=None, unit="agorot", prices=("700", "750"), charges=True, fx=False):
        entry = dict(date="2026-11-02", price=prices[0])
        exit_leg = dict(date="2026-11-05", price=prices[1])
        if rates is None:
            rates = [dict(date=entry["date"], ils_per_eur="3.5", usd_per_eur="1"),
                     dict(date=exit_leg["date"], ils_per_eur="4.2", usd_per_eur="1")]
        buy = dict(fixed_local="0.07", pct_local="1", fixed_usd="0", pct_fx="0")
        sell = dict(fixed_local="0.21", pct_local="2", fixed_usd="0", pct_fx="0")
        if fx:
            buy.update(fixed_usd="0.12", pct_fx="1")
            sell.update(fixed_usd="0.04", pct_fx="2")
        return compare(rates, entry, exit_leg, 2, unit, buy, sell if charges else None)

    def verify(row, debit_usd, recovery_usd):
        assert row["status"] == "modeled"
        expected = dict(debit_local=debit / 100, recovery_local=recovery / 100,
                        net_local=F(".28"), gross_delta_local=F(1),
                        debit_usd=debit_usd, recovery_usd=recovery_usd,
                        gross_delta_usd=-F(3, 7), net_usd=recovery_usd - debit_usd,
                        costs_usd=-F(3, 7) + debit_usd - recovery_usd)
        for key, amount in expected.items():
            assert type(row[key]) is F and row[key] == amount, key
        assert row["price_effect_usd"] + row["fx_effect_usd"] == -F(3, 7)

    verify(scenario(), cost, returned)
    verify(scenario(unit="ILS", prices=("7", "7.50")), cost, returned)
    scaled = [dict(date="2026-11-05", ils_per_eur="5.04", usd_per_eur="1.20"),
              dict(date="2026-11-02", ils_per_eur="3.85", usd_per_eur="1.10")]
    verify(scenario(rates=scaled), cost, returned)
    # The FX percentage applies to the converted subtotal. Fixed USD comes last.
    verify(scenario(fx=True), F("4.2206"), F("3.341"))

    # The API cannot identify a syntactically valid but false source label.
    mislabeled = scenario(unit="ILS")
    assert (mislabeled["debit_usd"], mislabeled["recovery_usd"]) == (wrong_cost, wrong_back)
    # Replay of the first rate under the second date fabricates a gain.
    substituted = scenario(rates=[
        dict(date=d, ils_per_eur="3.5", usd_per_eur="1") for d in ("2026-11-02", "2026-11-05")
    ])
    assert substituted["net_usd"] == F(".08")
    # A correctly labeled nearby date must never substitute for an absent one.
    stale = [dict(scaled[0], date="2026-11-04"), scaled[1]]
    for held in (scenario(rates=stale), scenario(charges=False)):
        assert held["status"] == "hold" and held.get("net_usd") is None
    return 8
