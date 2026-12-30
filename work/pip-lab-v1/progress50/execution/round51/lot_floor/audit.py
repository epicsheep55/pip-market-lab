"""PIP-402. Market identity checks using only frozen research definitions."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
from copy import deepcopy


def _definitions():
    lab=Path(__file__).resolve().parents[4]
    sources=(
        ("teams/dex_compare/Plan.md","3d7597c9a4a376ab1f8ac0cbd6797d6602b033b5efe3d92f1bd2bea7c5f35f5a",
         ((21,"literal chainId solana"),(21,"A reversed pair fails"),(23,"a label, never proof"))),
        ("direct_hour/Plan.md","71ecfae5211dd9a15fc39d21349eeb7c5d649aa0a43283d62540be0c053b98c2",
         ((3,"A Raydium-only target does not qualify"),)),
        ("progress50/steps/Eligibility.md","68b2ec99ca799f6d9775de40f7e8d18b9c6c9cb64deba23bf52be495f68e5963",
         ((9,"verified matching mint and pool on PumpSwap"),)),
        ("progress50/steps/market/Plan.md","ba962a63f772e9b3efbdac7007db0f5169ccd224b8ff7d5b573cb32fae3fa9de",
         ((8,"supported token program, wrapped SOL or USDC"),)),
    )
    for name,digest,clauses in sources:
        raw=(lab/name).read_bytes()
        assert sha256(raw).hexdigest()==digest
        lines=raw.decode("utf-8").splitlines()
        assert all(text in lines[line-1] for line,text in clauses)
    return len(sources)


def check(fixture,compare):
    definitions=_definitions()
    valid=fixture()
    legs=("signal","market","buy","sale")
    all_sections=legs+("risk",)
    counts=Counter()

    def verify(record,group,expected=False):
        unchanged=deepcopy(record)
        result=compare(record)
        assert record==unchanged
        assert result["fictional_match"] is expected,(group,counts[group])
        assert type(result["reasons"]) is list and bool(result["reasons"]) is not expected
        assert result["trusted"] is result["live_authority"] is False
        assert result["official_credit"]==result["verified_trades"]==0
        counts[group]+=1

    verify(deepcopy(valid),"controls",True)
    cosmetic=deepcopy(valid)
    cosmetic["signal"].update(ticker="ALTERNATE",price="42.00")
    verify(cosmetic,"controls",True)

    # Same display and other records cannot repair one absent or replaced market field.
    for field,sections,replacements in (
        ("network",legs,("other","Solana",None)),
        ("venue",legs,("raydium","pumpswap ",None)),
        ("pool",all_sections,(3,1,2.0,None)),
        ("mint",all_sections,(3,2,True,None)),
        ("quote",legs,("USDT","WSOL",None)),
        ("program",("signal","market"),("other",None)),
        ("quote_decimals",("signal","market"),(9,6.0,None)),
    ):
        for section in sections:
            p=deepcopy(valid)
            del p[section][field]
            verify(p,"absent")
            for value in replacements:
                p=deepcopy(valid)
                p[section][field]=value
                verify(p,"single_change")
        # Replacing every copy does not preserve the fixed reference.
        for value in replacements:
            p=deepcopy(valid)
            for section in sections:
                p[section][field]=value
            verify(p,"coherent_change")

    for value in ("secondary","historical","live","fictional",None):
        p=deepcopy(valid)
        p["market"]["origin"]=value
        verify(p,"secondary")
    for field in ("verified","covered"):
        for value in (False,1,None):
            p=deepcopy(valid)
            p["market"][field]=value
            verify(p,"verification")
    for fields in ({"network":"other","venue":"raydium"},
                   {"pool":1,"mint":2},{"pool":3,"mint":3},{"pool":3,"mint":4}):
        p=deepcopy(valid)
        for section in all_sections:
            for name,value in fields.items():
                if name in p[section]:
                    p[section][name]=value
        verify(p,"joint_rewrite")
    assert counts==dict(controls=2,absent=26,single_change=86,coherent_change=22,
                        secondary=5,verification=6,joint_rewrite=4)
    return dict(static_sources=definitions,tests=counts.total(),positive_controls=counts["controls"],
                rejected=counts.total()-counts["controls"],groups=dict(counts),
                official_credit=0,verified_trades=0,live_authority=False)
