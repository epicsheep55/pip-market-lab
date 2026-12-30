"""Independent one-field probes for an artificial, already checked market."""
from dataclasses import replace
from decimal import Decimal
import time


def binding_changes(c,p,now,tick_ns):
    """Each item alters just one candidate attribute or proof leaf."""
    for field,value in (
        ("source","mock"),("mint",c.pair),("pair",c.mint),("quote_mint",c.mint),
        ("dex_id","other"),("observed_at",now-91),("price",c.price*1.00001),
        ("mint_check",""),("mint_decimals",True),("contract_safe",False),
        ("audit_at",now-601),("migration_at",now-91),("migration_at",now+1),
        ("migration_source","unverified"),("migration_mint",c.pair),
        ("migration_pool",c.mint),("migration_verified",None),("migration_verified",False),
    ):
        assert value != getattr(c,field) or type(value) is not type(getattr(c,field))
        yield field,replace(c,**{field:value}),p
    for field,value in (
        ("cycle",p.cycle+1),("slot",0),("block",p.slot+97),
        ("observation",p.observation[:-1]),("raw_usdc",float(p.raw_usdc)),
        ("raw_usdc",Decimal("1.0050000000000000001")),
        ("raw_usdc",Decimal(".9949999999999999999")),
        ("raw_usdc",Decimal("NaN")),
    ):
        yield field,c,replace(p,**{field:value})
    for label,ttl in (("mint_clock",30),("price_clock",60)):
        original = getattr(p,label)
        # The safety checker reads a fresh clock. The first trial's +1 ns
        # forecast could already be in the past at that point.
        for field,value in (("age",ttl+1),("age",True),("wall",now+60),
                            ("tick_ns",tick_ns+60*10**9),("tick_ns",tick_ns-(ttl+1)*10**9)):
            clock = replace(original,**{field:value})
            yield label+"."+field,c,replace(p,**{label:clock})


def sale_changes(c,now):
    for field,value in (("sale_at",None),("sale_at",now-121),("flow_at",None),
                        ("flow_at",now+1),("sale_at",c.flow_at+1),
                        ("seller_wallets",0),("seller_wallets",True)):
        yield field,replace(c,**{field:value})


def macro_changes(c,now):
    for field,value in (("btc_change_pct",-6),("sol_change_pct",-10),
                        ("volatility_pct",20),("macro_at",now-601),
                        ("macro_at",now+1),("macro_at",None)):
        yield field,replace(c,**{field:value})


async def check(build,book):
    from agents.common import Context, fresh, number
    from agents.market import ENTRY_READY, entry_signal
    from agents.proof import quote_problem, recent_sale
    from agents.risk import macro_chief
    from core.models import Plan
    from data.reference_rate import reference_usdc
    from data.route_preview import eligible, priced
    from data.select_preview import reference_options
    from public_safety import _eligibility

    now,tick = time.time(),time.monotonic_ns()
    c,p = build(now,tick,position=1)
    plan = Plan(.5,.1)
    def options(token,proof,position=1,guard=True):
        return reference_options(book.copy(),token,plan.amount,mode="live",watching=True,
                                 disarmed=lambda:guard,cycle=position,proof=proof,
                                 clock=lambda:(now,tick),reference_usdc=reference_usdc,
                                 eligible=eligible,priced=priced)
    def market(token):
        return (fresh(token.macro_at,now,600) and number(token.btc_change_pct,-100,1000)
                and number(token.sol_change_pct,-100,1000)
                and number(token.volatility_pct,0,1000)
                and token.btc_change_pct>-6 and token.sol_change_pct>-10
                and token.volatility_pct<20)
    async def vote(token):
        return await macro_chief(Context(token,plan,now,10,10,0,reference_only=True))

    assert _eligibility(c,p,1)=="ready" and recent_sale(c,now)
    assert entry_signal(c)[0]==ENTRY_READY and market(c)
    assert c.quote_full is False and c.entry_quote_raw is None and c.return_quote_raw is None
    assert p.cycle == 1
    rate = reference_usdc(c,p,cycle=1,now=now,tick_ns=tick)
    assert rate is not None
    preview = options(c,p)
    assert preview and preview["preview"] is True and preview["usdc"]==rate
    assert preview["reference_guard"](c,rate) is True
    assert preview["reference_guard"](replace(c),rate) is False
    assert preview["reference_guard"](c,True) is False
    issue = quote_problem(c,plan,now)
    result = await vote(c)
    assert issue and result["vote"]=="NO" and result["reason"]==issue

    safety_cases = rate_holds = preview_holds = 0
    preview_outside_safety = []
    for field,candidate,proof in binding_changes(c,p,now,tick):
        assert _eligibility(candidate,proof,1)!="ready",field
        safety_cases += 1
        rate_holds += int(reference_usdc(candidate,proof,cycle=1,now=now,tick_ns=tick) is None)
        if options(candidate,proof) is None:
            preview_holds += 1
        else:
            preview_outside_safety.append(field)
    assert (safety_cases,rate_holds,preview_holds) == (36,27,35)
    assert preview_outside_safety == ["audit_at"]
    for field,candidate in sale_changes(c,now):
        assert not recent_sale(candidate,now),field
        assert _eligibility(candidate,p,1)=="ready",field
        assert options(candidate,p) is not None,field
    chart_cases = [replace(c,closes=()),replace(c,change_5m=-.01),replace(c,closes=(c.price,)*3)]
    for changed in chart_cases:
        assert entry_signal(changed)[0]!=ENTRY_READY
        assert _eligibility(changed,p,1)=="ready"
    for field,changed in macro_changes(c,now):
        assert not market(changed),field
        no = await vote(changed)
        assert no["vote"]=="NO" and no["reason"]!=issue,field
        assert _eligibility(changed,p,1)=="ready",field
    assert options(c,None) is None and options(c,p,position=2) is None
    assert options(c,p,guard=1) is None and options(c,p,guard=False) is None
    return dict(binding_cases=safety_cases,rate_holds=rate_holds,preview_holds=preview_holds,
                stale_audit_requires_upstream_safety=True,
                sale_only_holds=7,chart_holds=len(chart_cases),macro_market_holds=6,
                selection_only_holds=4,control_prequote_market=True,control_macro="NO",
                macro_reason_matches_quote_problem=True,approval_granted=False,
                limit="Artificial pre-route evidence only. A requested preview is not a completed quote.")
