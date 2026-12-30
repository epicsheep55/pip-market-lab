"""Intersect original row IDs in the sealed anonymous review projection."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROWS = HERE.parents[4] / "progress50" / "steps" / "amounts" / "Rows.json"
PIN = "ec8aaa1600c010c3cf888a6855e4b3c50193b5e047fc221514ddf50736ad599d"
MARKET = ("dex", "confirmed", "source", "same_mint", "same_pool", "covered")


def calculate():
    raw = ROWS.read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise AssertionError("Changed review projection")
    rows = json.loads(raw, parse_float=Decimal)
    ids = set(range(len(rows)))
    seen = set()
    for i, row in enumerate(rows):
        if (type(row["i"]) is not int or row["i"] != i
                or {"trigger", "chart", "votes", "ballots"} & row.keys()
                or any(type(row[k]) is not int for k in ("asset", "pool", "cycle", "principal"))
                or row["asset"] == row["pool"] or (row["cycle"], row["asset"]) in seen):
            raise AssertionError("Invalid review identity or changed schema")
        seen.add((row["cycle"], row["asset"]))
        if any(type(row[k]) is not bool for k in MARKET + ("rug", "macro", "migration", "veto", "quote")):
            raise AssertionError("Incomplete projection")
        if row["veto"] == (row["rug"] and row["macro"]):
            raise AssertionError("Inconsistent veto")
        if row["quote"]:
            if type(row["amount"]) is not int or row["amount"] != row["principal"]:
                raise AssertionError("Quoted size mismatch")
        elif row["amount"] is not None:
            raise AssertionError("Unbound quote")

    def yes(k):
        return {i for i in ids if rows[i][k] is True}

    fresh = {i for i in ids if rows[i]["migration_at"] is not None
             and 0 <= rows[i]["at"] - rows[i]["migration_at"] <= 90}
    verified = fresh.intersection(*(yes(k) for k in MARKET))
    pair = yes("rug") & yes("macro")
    risk_pass = pair - yes("veto")
    joint = verified & yes("migration") & risk_pass

    def summary(group):
        markets = {(rows[i]["asset"], rows[i]["pool"]) for i in group}
        return dict(reviews=len(group), markets=len(markets), repeats=len(group) - len(markets),
                    quoted=len(group & yes("quote")), verified_at_review=len(group & verified),
                    migration_yes=len(group & yes("migration")), rug_yes=len(group & yes("rug")),
                    macro_yes=len(group & yes("macro")), both_risk_yes=len(group & pair),
                    veto=len(group & yes("veto")), neither_veto=len(group & risk_pass),
                    verified_three_yes_no_veto=len(group & joint),
                    trigger_unknown=len(group), trigger_yes_bounds=[0, len(group)],
                    joint_with_trigger_bounds=[0, len(group & joint)])

    counts = summary(ids)
    if not (len(rows) == 151 and counts["markets"] == 25 and counts["macro_yes"] == 0
            and counts["veto"] == len(rows) and counts["verified_at_review"] == 135):
        raise AssertionError("Unreconciled public evidence")
    groups = {str(p): summary({i for i in ids if rows[i]["principal"] == p})
              for p in sorted({r["principal"] for r in rows})}
    return dict(source_sha256=PIN, archive_only=True, all=counts, by_principal_raw=groups,
                requested_balanced_sizes_without_rows=sorted({400000, 600000, 800000}
                                                            - {r["principal"] for r in rows}))


def verify():
    result = calculate()
    if result != json.loads((HERE / "Upper.json").read_bytes()):
        raise AssertionError("Archived totals changed")
    return result


if __name__ == "__main__":
    print(verify()["all"])
