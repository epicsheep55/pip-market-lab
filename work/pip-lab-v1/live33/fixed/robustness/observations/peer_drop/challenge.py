"""One bound creator, conflicting fill amounts. No provider access or inspection state."""
from dataclasses import replace
from pathlib import Path
from runpy import run_path


FX = run_path(str(Path(__file__).with_name("test.py")))
from agents.risk import rug_issues
from agents.proof import recent_sale
from data.evidence import _tape
from public_observations import _with_sales, _ready


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    fill, creator, now = FX["fill"], FX["CREATOR"], FX["NOW"]
    c = replace(FX["BASE"], mint_disabled=True, freeze_disabled=True, lp_locked_pct=100.,
                liquidity_usd=30000, age_minutes=24., largest_pct=5., top10_pct=30.,
                dev_rugs=None, seller_wallets=None, flow_at=None, sale_at=None)
    assert _ready(c, now)
    sales = [fill(i) for i in range(5)]
    a, b, equivalent = (fill(8, signer=creator, usd=usd) for usd in ("250", "251", "250.00"))
    other_signer = fill(7, signer=FX["OTHER"], tx=8, usd="250")
    output = {}
    for name, events in (("single", [a]), ("equivalent", [a, equivalent]),
                         ("conflict", [a, b]), ("reversed", [b, a]),
                         ("signer_conflict", [a, other_signer])):
        rows = sales + events
        raw, _ = _tape(rows, c.mint, c.creator, set(), now, {}, pool=c.pair, quote=c.quote_mint)
        baseline = replace(c, **{k: raw.get(k) for k in ("seller_wallets", "sale_at", "flow_at", "dev_dumps")})
        actual = _with_sales(c, rows, now)

        def summary(candidate):
            return dict(sellers=candidate.seller_wallets, dev_dumps=candidate.dev_dumps,
                        usable_sale=recent_sale(candidate, now),
                        issues=rug_issues(candidate, now))

        before, after = summary(baseline), summary(actual)
        assert before["sellers"] == 5 and before["usable_sale"]
        if name in ("single", "equivalent"):
            assert before["dev_dumps"] == 1 and before["issues"] == ["deployer risk observed"]
            assert after == before
        else:
            assert before["dev_dumps"] is None and not before["issues"]
            # A disputed observation cannot supply either an independent sale
            # or a new deployer warning. An existing warning must survive.
            assert actual == c and after["usable_sale"] is False
            prior = replace(c, dev_dumps=3, seller_wallets=5, sale_at=now, flow_at=now)
            assert _with_sales(prior, rows, now) == replace(c, dev_dumps=3)
        output[name] = dict(original=before, adapter=after,
                            blocked=bool(after["issues"]) or not after["usable_sale"])
    assert output["conflict"] == output["reversed"]
    assert all(item["blocked"] for item in output.values())
    return output


if __name__ == "__main__":
    import json
    print(json.dumps(run(), sort_keys=True))
