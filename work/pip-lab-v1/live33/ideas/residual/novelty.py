"""PIP-464 prior-work audit. Read plans, catalog metadata and CSV header lines only."""
from pathlib import Path
from hashlib import sha256
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DOCS = (
    "progress50/transfer/Plan.md", "progress50/source/Plan.md",
    "progress50/robustness/round27/Scope.md", "progress50/robustness/round61/Scope.md",
    "progress50/lookup/README.md", "progress50/lookup/Catalog.json",
    "progress50/preflight/Catalogue.json", "relay128/operator/Shared.json",
    "relay128/ideas/Plan.md", "relay33/ideas/Review.md", "relay33/evidence50/Review.md",
    "relay33/dataset/Review.md",
)
CSV = ("progress50/transfer/Accounts.csv", "progress50/source/Accounts.csv",
       "progress50/evidence/round21/Attribution.csv", "progress50/robustness/round61/Accounts.csv",
       "relay128/ideas/breadth/Schedule.csv", "relay128/ideas/Accounts.csv",
       "relay33/ideas/residual/Bridge.csv")


def audit():
    docs = {n: (ROOT/n).read_bytes() for n in DOCS}
    headers = {}
    for name in CSV:
        with (ROOT/name).open("rb") as f:
            headers[name] = f.readline().decode("ascii").strip().split(",")
    assert headers[CSV[1]][:5] == ["window","signal","execution","mode","micro"]
    assert set(("kk","kb","bk","bb")) <= set(headers[CSV[2]])
    assert headers[CSV[3]][:4] == ["window","signal","execution","micro"]
    assert headers[CSV[4]] == ["feed","decision","symbol","rising","hours"]
    assert headers[CSV[5]][:3] == ["window","feed","micro"]
    assert headers[CSV[6]][:3] == ["window","micro","group"]
    assert b"nine methods" in docs[DOCS[1]] and b"renewal" in docs[DOCS[1]]
    assert b"D+73" in docs[DOCS[3]] and b"PIP-426" in docs[DOCS[3]]
    assert b"72 hours" in docs[DOCS[8]] and b"24" in docs[DOCS[8]]
    lookup = json.loads(docs[DOCS[5]])
    prior = json.loads(docs[DOCS[6]])["summary"]
    assert len(lookup["registry"]) == sum(row["schedules"] for row in prior.values()) == 98
    assert lookup["accounts"] == {"continuation":40, "daily":244, "new":0}
    shared = json.loads(docs[DOCS[7]])
    assert {"fixed_sales","hold_changes","nominations"} <= shared.keys()
    return {
        "study":"PIP-464", "new_prices_computed":0, "fresh_sales":0,
        "key":"window,signal feed,execution feed,micro with the PIP-440 schedule and economic rules fixed",
        "reuse":{"KK":4,"BB":4}, "unmatched_in_checked_records":{"KB":4,"BK":4},
        "scope":"First letter supplies nomination and scheduled hours. Second supplies every price including D-1 close eligibility.",
        "prior":{
            "transfer":"Earlier original and two filters on separate histories.",
            "source and rounds 21/27":"Four source combinations using nine-method plurality with daily or renewal exits.",
            "PIP-430":"Same nominations and four combinations, but PIP-426 fixes 72 hours for every purchase.",
            "PIP-440":"Conditional hours, same-feed accounts only. Reproduce these before evaluating either cross.",
            "PIP-448/452/456":"Attribution and schedule comparisons on original feeds. No new execution-source account.",
        },
        "lookup":{"schedules":len(lookup["registry"]),"accounts":lookup["accounts"],
                  "limit":"Daily and continuation entries cannot identify this conditional cross."},
        "hold":"No equivalent cross located in the checked sources. Block on missing inputs, mismatched diagonal or equivalent prior record.",
        "documents_sha256":{n:sha256(b).hexdigest() for n,b in docs.items()},
        "header_keys":{n:cols[:5] for n,cols in headers.items()},
    }


def verify():
    assert __debug__ and json.loads((HERE/"Novelty.json").read_bytes()) == audit()
    print("PIP-464 reuse audit verified. Eight diagonal accounts, eight unmatched cells.")


if __name__ == "__main__":
    verify()
