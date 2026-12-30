"""PIP-350. Reproduce only frozen hypothetical sensitivities from saved research."""
import json
from decimal import Decimal, localcontext
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
from math import ceil, floor
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1]/"steps/size"
ARCHIVE = HERE.parents[2]/"entry_clock/boundary3/scratch"
MODULES = {
    "impulse": "resize", "reversal": "limits", "churn": "rates",
    "efficiency": "marks", "range_room": "deposits", "distance": "attribution",
    "breadth": "cash", "separation": "sale", "critic": "challenge",
}
INPUTS = {
    "Plan.md": "faf1c4cc04ee4deb3edaaa773d55e289e812f462ad518991b91b43253c3ce59a",
    "Interface.md": "bbb0f426aa8a8de096f76dee5e46ed1de64c13afed665b3ee8d074fc823975e5",
    "../../steps/size/Plan.md": "680c037af84ac735fa26e5872b076d3c77689a08606dceb7f35cba44a0a1b01f",
    "../../steps/size/Prices.json": "090a484274353561c70b916adba18ff50b231799bf64192b62eecb54b90edb92",
    "../../steps/size/Attempt.json": "e638295843660b8405cb85a26d8433544194ed484e5ab8f20dbb9e408d035468",
    "../../steps/size/Rents.json": "7e3286dc3befc3d50ba23d53208fc5f84af7fc596f76626dd186a1819c0bce6f",
    "../../steps/size/Conditional.json": "65bd219328552fdcf74684fc7dbf9e5f3994576a5df34920ac2034443c0a8f91",
    "../../steps/size/Agreement.json": "a20043670282d5b865e52ab9a2fc87ab1ae8cece22a09c1252c3b043c8d92b9d",
    "../round32/Result.json": "a3d67b0bb23df3412d8d8e5723b58b06ecae162be339aa504ca52189b382b5ad",
    "../round27/Returns.json": "e1b4f122cbfd97e7f831825aa64e9dc4850c92c8b36560bf6521f617a55eab92",
    "../../../fee_model/README.md": "c079a063e150006ff191b55bf8b3804796795472e050a7668793f4003d7109d5",
}
KEYS = ("capital_cents", "tier_bps", "size", "bridge")
Q = F(1, 1_000_000)


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def fraction(x):
    if type(x) is not F:
        raise TypeError(type(x))
    return x.numerator if x.denominator == 1 else str(x)


def encode(x):
    return (json.dumps(x, indent=2, sort_keys=True, default=fraction) + "\n").encode("ascii")


def receipt(name, content, save):
    path = HERE/name
    blob = encode(content)
    if save:
        with path.open("xb") as f:
            f.write(blob)
    assert blob == path.read_bytes(), name
    return digest(path)


def read(p):
    return json.loads(p.read_bytes())


def sources():
    assert {k: digest(HERE/k) for k in INPUTS} == INPUTS
    a, b = read(STUDY/"Conditional.json"), read(HERE/"../round32/Result.json")
    agreement = read(STUDY/"Agreement.json")
    assert agreement["primary"] == INPUTS["../../steps/size/Conditional.json"]
    assert agreement["independent"] == INPUTS["../round32/Result.json"]
    assert agreement["cases"] == 24 and agreement["values"] == 144
    assert not any(agreement[k] for k in ("price_pairs", "trade_approval", "verified_trades"))
    static = {k: digest(ARCHIVE/k) for k in b["static_source_hashes"]}
    assert static == b["static_source_hashes"] and set(static.values()) == set(a["source"])
    assert a["inputs"][:4] == [INPUTS["../../steps/size/"+n] for n in
                               ("Plan.md", "Prices.json", "Attempt.json", "Rents.json")]
    assert all((HERE/owner/(name+".py")).is_file() for owner, name in MODULES.items())
    scripts = ["verify.py"] + [owner+"/"+name+".py" for owner, name in MODULES.items()]
    return {"inputs": INPUTS, "archived_formulas": static, "scripts": {n: digest(HERE/n) for n in scripts}}


def cases():
    prices = read(STUDY/"Prices.json")
    rents = {r["size"]: r["lamports"] for r in read(STUDY/"Rents.json")["records"]}
    sol, usdc = (F(prices[k]["price"]) for k in ("sol", "usdc"))
    def index(data):
        rows = data["rows"]
        table = {tuple(row[k] for k in KEYS): row for row in rows}
        assert len(rows) == len(table) == 24
        return table
    a = index(read(STUDY/"Conditional.json"))
    b = index(read(HERE/"../round32/Result.json"))
    for key in product((800, 828), (500, 750, 1000), (165, 170), (0, 1)):
        cap, tier, size, bridge = key
        row = a[key]
        assert all(row[k] == val for k, val in b[key].items())
        rent = rents[size] + bridge*rents[165]
        assert rent == row["rent_lamports"]
        for entry in (50_000, 21_000):
            c = dict(zip(KEYS, key))
            c.update(principal=row["principal"], sol=sol, usdc=usdc, rent=rent,
                     both=rents[size]+rents[165], destination=rents[size],
                     entry=entry, exit=50_000, cap=row["cap_cents"]*10_000,
                     floor=ceil(F(cap, 20))*10_000, target=row["plan_cents"]*10_000)
            yield c, row


def fixed(c):
    """Invert the strict opening test on the saved lot, with no sizing credit."""
    p, u, sol = c["principal"], c["usdc"], c["sol"]
    e, x, r = c["entry"], c["exit"], c["rent"]
    credit, debit = p*min(u, F(1)), p*max(u, F(1))
    def margin(s):
        return credit*F(97,100) - x*s/1000 - F(17,20)*(debit + (r+e)*s/1000)
    limit = 1000*(97*credit-85*debit)/(100*x+85*(r+e))
    assert 0 < margin(limit-Q) and margin(limit) == 0 and margin(limit+Q) < 0
    last_tick = ceil(limit/Q)-1
    assert margin(last_tick*Q) > 0 >= margin((last_tick+1)*Q)
    return dict(margin=margin(sol), sol_stop=limit, fixed_last_tick=last_tick)


def assemble(c, mods):
    result = fixed(c)
    for owner, module in mods.items():
        if owner == "critic":
            continue
        fields = module["evaluate"](dict(c))
        if owner == "impulse":
            fields["resized_principal"] = fields.pop("principal")
        assert not set(result).intersection(fields), (owner, fields.keys())
        result.update(fields)
    return result


def validate(c, r, old):
    u, sol, q = c["usdc"], c["sol"], c["principal"]
    unit, low, high = sol/1000, min(u,F(1)), max(u,F(1))
    assert r["margin"] == r["slack_bps"]*q*low/10_000
    assert (r["lower"] < u < r["upper"]) == (r["margin"] > 0)
    assert (sol < r["sol_stop"]) == (r["margin"] > 0) == r["at9700"]
    assert (c["entry"] <= r["max_entry"]) == (c["rent"] <= r["max_open"]) == r["at9700"]
    assert r["headroom"] == r["max_both"]-c["rent"]
    assert r["at9700"] == (r["headroom"] >= 0)
    assert r["at9700"] >= r["at9650"] >= r["at9600"]
    assert sol <= r["keep_size"] <= r["paid_cap"] and r["keep_size"] <= r["broad_min"]
    assert r["locked"] == unit*c["rent"] and r["expense"] == unit*(c["entry"]+c["exit"])
    assert r["recover"] > r["economic"] > r["need95"]
    assert r["recover_low_sale"] < r["recover"]
    assert q*high + r["expense"] + r["locked"] <= r["recover"]*low
    assert r["margin"] + r["bridge_relief"] == r["no_bridge_margin"]
    assert r["margin"] + F(17,20)*r["locked"] == r["no_setup_margin"]
    assert r["margin"] + unit*(F(17,20)*c["entry"]+c["exit"]) == r["no_fee_margin"]
    assert r["at9700"] == (r["required"] is not None)
    if r["at9700"]:
        assert max(r["strict"],r["need95"]) == r["required"] < r["recover"]
        r["cash_gap"] = r["recover"]-r["required"]
    else:
        r["cash_gap"] = None
    if c["entry"] == 50_000:
        assert old["possible"] == r["at9700"] and old["principal"] == q
        assert all(old[key] == r[key] for key in ("recover","required","need95"))
        assert F(old["margin"])*1_000_000 == r["margin"]
    # The earlier limit on a rising SOL price may be the size rule rather than risk.
    r["first_limit"] = "opening" if r["sol_stop"] <= r["keep_size"] else "size"
    r["keep_tick"] = floor(r["keep_size"]/Q)
    assert r["keep_tick"]*Q <= r["keep_size"] < (r["keep_tick"]+1)*Q
    next_grid = (r["last_tick"]+1)*Q
    r["fixed_mark_and_cap_at_next"] = next_grid < r["sol_stop"] and next_grid <= r["paid_cap"]
    r["resize_reversal"] = r["fixed_mark_and_cap_at_next"] and r["reason"] == "opening"
    # Off-par cannot improve the strict mark on a fixed lot. Check the exact par optimum.
    assert r["par_margin"] >= r["margin"] and r["any_band"] == r["par_possible"]


def summarize(rows):
    totals = []
    for fee in (50_000,21_000):
        sample = [r for r in rows if r["entry"] == fee]
        assert len(sample) == 24
        counts = {k: sum(r[k] for r in sample) for k in
                  ("at9700", "at9650", "at9600", "par_possible", "all_band", "any_band",
                   "fixed_mark_and_cap_at_next", "resize_reversal")}
        for k in ("no_fee_margin","no_setup_margin","no_bridge_margin"):
            counts[k.removesuffix("_margin")] = sum(r[k]>0 for r in sample)
        counts.update(entry=fee, cases=len(sample),
                      size_first=sum(r["first_limit"]=="size" for r in sample),
                      broad_limited=sum(r["reason"]=="reserve" for r in sample),
                      binding={k:sum(r["binding"]==k for r in sample)
                               for k in ("95","stop","tie","impossible")})
        assert sum(counts["binding"].values()) == len(sample)
        totals.append(counts)
    return totals


def calculate(frozen):
    mods = {k:run_path(str(HERE/k/(v+".py"))) for k,v in MODULES.items()}
    tests = {k:m["tests"]() for k,m in mods.items()}
    assert all(type(n) is int and n>0 for n in tests.values())
    ledger = mods["breadth"]["control"](read(HERE/"../round27/Returns.json"))
    assert type(ledger) is int and ledger > 0
    rows, n_challenges = [], 0
    for c, old in cases():
        r = assemble(c, mods)
        validate(c, r, old)
        for t in (r["last_tick"],r["last_tick"]+1):
            raw = mods["impulse"]["at"](dict(c),t)
            if t == r["last_tick"]:
                assert raw == r["resized_principal"]
            else:
                r["next_principal"] = raw
                assert (raw is None) == (r["reason"]=="reserve")
            assert raw == mods["critic"]["_size"](dict(c),t*Q)
            if raw is not None:
                fresh = fixed(dict(c,sol=t*Q,principal=raw))
                assert (fresh["margin"] > 0) == (t==r["last_tick"])
                if t > r["last_tick"]:
                    assert not r["resize_reversal"] or raw < c["principal"]
        n = mods["critic"]["challenge"](dict(c),dict(r))
        assert type(n) is int and n > 0
        n_challenges += n
        row = {k:c[k] for k in (*KEYS,"entry","principal","rent")}
        if c["entry"] == 21_000:
            prev = rows[-1]
            assert all(prev[k] == c[k] for k in (*KEYS,"principal","rent"))
            assert r["margin"] - prev["margin"] == r["fee_relief"]
            assert r["sol_stop"] > prev["sol_stop"] and r["last_tick"] >= prev["last_tick"]
            assert r["recover"] == prev["recover_low_sale"]
        if c["bridge"]:
            assert r["no_bridge_margin"] == rows[-2]["margin"]
        rows.append(dict(**row,**r))
    assert len(rows) == 48
    return dict(frozen=frozen, hypothetical=True, trade_approval=False, actual_fees=False,
                price_pairs=0, verified_trades=0, sol=c["sol"], usdc=c["usdc"], exit_lamports=c["exit"],
                checks=tests, ledger_controls=ledger, independent_checks=n_challenges,
                summary=summarize(rows), rows=rows)


def table(report, fingerprint):
    """A paired display. Exact fractions in Results.json decide every comparison."""
    def approx(x, places):
        with localcontext() as ctx:
            ctx.prec = 64
            return format(Decimal(x.numerator)/Decimal(x.denominator), f".{places}f")
    def pair(a,b,name,places=None):
        def render(n):
            if n is None:
                return "—"
            return str(n) if places is None else approx(n,places)
        return render(a[name])+" / "+render(b[name])
    lines = [
        "# Opening and cash thresholds at the 24 saved sizes", "",
        "Each pair lists the **50,000 / 21,000** lamport entry assumptions. Both retain 50,000 for sale. "
        "Bridge refers to a separate 165-byte account. A new target account is assumed throughout. "
        "These are repeated arithmetic comparisons using one recorded conversion, with no price pair or trade.", "",
        "## How far can the mark or SOL price move?", "",
        "The mark column gives the signed room below 97% in basis points of the principal valued for resale. "
        "A deterioration must be strictly smaller than that number. Zero or negative room rules the case out. "
        "The fixed SOL cutoff excludes equality. The size ceiling includes equality and shows the highest "
        "rate that can still accommodate at least the saved quantity. Neither includes a fresh token price. "
        "Both columns use rounded dollars per SOL and exact comparisons are in [Results.json](Results.json).", "",
        "The last column recomputes the quantity for each SOL rate on a grid of one millionth of a dollar. "
        "It gives the last fitting grid point. The letter after it identifies why the next point fails. "
        "M means the mark, R means the initial reserve. Changed quantities would need new quotes.", "",
        "| Capital | Tier | Bytes | Bridge | Mark room, bp | Fixed SOL cutoff | Size ceiling | Last SOL with fresh sizing |",
        "|---|---:|---:|---|---:|---:|---:|---:|",
    ]
    sales = [
        "", "## How much gross sale would be needed?", "",
        "These are integer micro-USDC at the recorded rates. Required combines the 95% comparison and the strict "
        "opening stop at the best permitted mark. A dash means no resale could rescue that mark. Trading costs "
        "include principal and both charges. Cash recovery also covers unreturned deposits. No refund is assumed.", "",
        "| Capital | Tier | Bytes | Bridge | Principal | Required | Cover trading costs | Restore cash |",
        "|---|---:|---:|---|---:|---:|---:|---:|",
    ]
    for a,b in zip(report["rows"][::2],report["rows"][1::2]):
        assert a["entry"] == 50000 and b["entry"] == 21000 and a["keep_size"] == b["keep_size"]
        first = "| $" + approx(F(a["capital_cents"],100),2) + " | " + {500:"5%",750:"7.5%",1000:"10%"}[a["tier_bps"]]
        first += " | "+str(a["size"])+" | "+("new" if a["bridge"] else "existing")+" | "
        ticks = [approx(F(r["last_tick"],1_000_000),6)+(" R" if r["reason"]=="reserve" else " M") for r in (a,b)]
        lines.append(first+" | ".join([pair(a,b,"slack_bps",2),pair(a,b,"sol_stop",6),
                                      approx(a["keep_size"],6)," / ".join(ticks)])+" |")
        sales.append(first+" | ".join([str(a["principal"]),pair(a,b,"required"),pair(a,b,"economic"),
                                      pair(a,b,"recover")])+" |")
    return ("\n".join(lines+sales+["",f"Results SHA-256 `{fingerprint}`",""])).encode("utf-8")


if __name__ == "__main__":
    if not (__debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
            and sys.version_info[:2] == (3,12) and sys.argv[1:] in ([], ["freeze"], ["save"])):
        raise SystemExit("Use Python 3.12 -B -I -S verify.py [freeze|save]")
    src = sources()
    frozen = receipt("Frozen.json",src,sys.argv[1:] == ["freeze"])
    if sys.argv[1:] == ["freeze"]:
        print("frozen",frozen)
    else:
        report = calculate(frozen)
        assert sources() == src
        fingerprint = receipt("Results.json",report,sys.argv[1:] == ["save"])
        display = table(report, fingerprint)
        destination = HERE/"Boundaries.md"
        if sys.argv[1:] == ["save"]:
            with destination.open("xb") as f:
                f.write(display)
        assert display == destination.read_bytes()
        print("results", fingerprint)
        print(report["summary"],report["checks"],report["ledger_controls"],report["independent_checks"])
