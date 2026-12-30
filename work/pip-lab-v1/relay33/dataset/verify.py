"""PIP-456. Reconcile pre-purchase nominations and the difference in 72-hour choices."""
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import runpy
import sys


TEAM = Path(__file__).resolve().parent
LAB = TEAM.parents[1]
IDEA = LAB / "relay128/ideas"
PINS = {
    "Owners.json": "b5f0e578b169ef9ffcf5c8aaaa42ca5ffaed5251f50bd9e232f41cd5adaf0086",
    "Review.md": "0e7c4922283616c83ef2ce82a1593b40892ab751c80f2fd26b16506a3938d840",
    "coverage/check.py": "6b69510494624f5584dbc78acb8cf626c0661140e2f0ac00cf639a6a58790be9",
    "critic/check.py": "3dff1190621b02ba778c42e0461cdab9ed425cded33e5bc651d26823a2505c48",
    "critic/Critique.md": "687a587cb90ad7ddb6a971257140649815d426c095f436b7308ba104f1ccdd3e",
}


def require(test, message):
    if not test:
        raise ValueError(message)


def read(path, pin):
    with path.open("rb") as stream:
        data = stream.read(1_000_000)
    require(len(data) < 1_000_000 and hashlib.sha256(data).hexdigest() == pin, str(path))
    return data.decode("utf-8")


def check():
    require(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    files = {name: read(TEAM / name, pin) for name, pin in PINS.items()}
    for name, text in files.items():
        if name.endswith(".md"):
            for link in re.findall(r"\]\(([^)]+)\)", text):
                require(((TEAM / name).parent / link).is_file(), "missing link " + link)
    owners = json.loads(files["Owners.json"])
    require([(r["id"], r["file"]) for r in owners] ==
            [("dataset","verify.py"), ("coverage","coverage/check.py"), ("critic","critic/check.py")],
            "contributor mismatch")
    receipt = json.loads(read(IDEA / "breadth/Receipt.json",
        "9b46cc82be21566f9c455097bb6218ace4f7eaef1a7f766f7dbff674dc2136c2"))
    read(IDEA / "Plan.md", receipt["plan"])
    raw = read(IDEA / "breadth/Schedule.csv", receipt["files"]["Schedule.csv"])
    require(receipt["missing"] == receipt["duplicates"] == receipt["ranking_disagreements"] == 0,
            "incomplete archived signals")
    primary, critic = (runpy.run_path(str(TEAM / s / "check.py"))["check"]()
                       for s in ("coverage", "critic"))
    require(primary["new_restart_reviews"] == critic["new_restart_nomination_keys"]
            == critic["fresh_sale_credit"] == 0, "overlap counted as new")
    # Pair by position using the original fixed feed order. The independent
    # readers additionally compare keyed rows and reconstruct membership sets.
    rows = list(csv.DictReader(io.StringIO(raw)))
    require(len(rows) == receipt["rows"] == 3896, "archive length")
    summary = {}
    for window, n, reference in (("full",1948,(41,47,16,16,284,292)),
                                 ("restart",488,(14,16,3,2,68,71))):
        a, b = primary[window], critic[window]
        require(a["reviews"] == b["utc_reviews"] == n, "window")
        fields = ("both_blank", "kucoin_only", "binance_only", "both_named_different",
                  "both_24h", "both_72h", "kucoin_24h_binance_72h", "kucoin_72h_binance_24h")
        require(list(a["partition"].values()) == [b[x] for x in fields], "partition")
        require(a["same_ticker"] == b["key_intersection"]
                and a["unequal_riser_counts"] == b["raw_riser_mismatch"]
                and a["threshold_disagreements"] == b["seven_condition_mismatch"]
                and [x["decision"] for x in a["other_threshold_disagreements"]]
                    == b["threshold_without_shared_ticker"]
                and [[x["decision"], x["kucoin"]["symbol"]] for x in a["same_ticker_splits"]]
                    == b["mismatch_keys"], "reader disagreement")
        k_only = b_only = diff_long = diff_short = 0
        for k, z in zip(rows[1948-n:1948], rows[-n:], strict=True):
            require(k["feed"] == "kucoin" and z["feed"] == "binance"
                    and k["decision"] == z["decision"], "feed order")
            k_only += k["hours"] == "72" and not z["symbol"]
            b_only += z["hours"] == "72" and not k["symbol"]
            if k["symbol"] and z["symbol"] and k["symbol"] != z["symbol"]:
                require(k["hours"] == z["hours"], "different-ticker duration disagreement")
                diff_long += k["hours"] == "72"
                diff_short += k["hours"] == "24"
        k_long, b_long = (receipt["counts"][f"{feed}|{window}"]["72"]["named"]
                          for feed in ("kucoin","binance"))
        require((k_only,b_only,diff_long,diff_short,k_long,b_long) == reference,
                "72-hour totals")
        require(k_long == k_only + diff_long + b["both_72h"] + b["kucoin_72h_binance_24h"]
                and b_long == b_only + diff_long + b["both_72h"] + b["kucoin_24h_binance_72h"],
                "unexplained 72-hour nomination")
        summary[window] = [b["duration_mismatch"], b["key_intersection"],
                           b_only-k_only, b_long-k_long]
    require(summary == {"full":[2,495,6,8],"restart":[1,110,2,3]}, "unexpected switches")
    return summary


if __name__ == "__main__":
    check()
    print("PIP-456 PASS | same-coin switches 2/495 | restart 1/110 already included | "
          "8 excess Binance long signals = 6 single-feed net + 2 switches | 0 fresh sales")
