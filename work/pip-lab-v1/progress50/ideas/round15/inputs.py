"""Source fingerprints and previously reconciled control balances only."""
import csv
from decimal import Decimal as D
from hashlib import file_digest
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAB = ROOT.parent
SYMBOLS = "BNB BTC ETH SOL TAO XRP ZEC".split()
SPANS = {"early": ("2024-07-08", "2025-07-25"),
         "later": ("2025-08-01", "2026-12-28"),
         "recent": ("2026-08-01", "2026-12-28")}
CHARGES = [0, 200]


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def check():
    assert digest(HERE/"Plan.md") == (HERE/"Plan.sha256").read_text().split()[0] == (
        "f0fa96894fdf85215121527105d9cb5d49ac87e4e36a1644a2aadd929c1cd73a")
    assert digest(ROOT/"timing/Plan.md") == "0ce438f681e54773ee463ee53d1380b43d130ebe432663a5c1f446155995cf8a"
    assert digest(ROOT/"support/Agreement.json") == "07fc271a7cb69cca139d0708e3142a7118cb29b339383243c449adc6fd9f48d5"
    verified = load(ROOT/"support/Agreement.json")
    assert verified["aligned"] and verified["ledger"] == digest(ROOT/"support/Receipt.json")
    assert load(ROOT/"support/Receipt.json")["files"]["Accounts.csv"] == digest(ROOT/"support/Accounts.csv")
    assert digest(ROOT/"support/Setup-v2.json") == "ddf284a842d5b3b61a11a5e33dc965d281811c99de79346f97a698abd4704b71"
    setup = load(ROOT/"support/Setup-v2.json")
    for name in ("support/prepare_v2.py", "transfer/history.py", "transfer/Receipt.json", "Freeze.json"):
        assert digest(ROOT/name) == setup[name]
    assert load(ROOT/"transfer/Receipt.json")["extra_archive"]["missing_bars"] == 0
    assert load(ROOT/"Freeze.json")["sources"]["teams/quantity_hold/Rules.json"] == digest(
        LAB/"teams/quantity_hold/Rules.json")
    assert digest(LAB/"teams/quantity_hold/Source.json") == "cbfd7b2870420b40fc079eb16d04e8252143f7e4c1f3a9230b67d4a543796f1e"
    source = load(LAB/"teams/quantity_hold/Source.json")
    assert source["manifest"] == digest(LAB/"venue_public/Manifest.json")
    assert all(source["missing"][s] == 0 and
               digest(LAB/"venue_public"/(s+".csv")) == source["sha256"][s] for s in SYMBOLS)
    files = ["progress50/" + name for name in (
        "ideas/round15/Plan.md", "timing/Plan.md", "Plan.md", "score.py", "Freeze.json",
        "support/Setup-v2.json", "support/prepare_v2.py", "transfer/history.py", "transfer/Receipt.json",
        "support/Accounts.csv", "support/Receipt.json", "support/Agreement.json")]
    files += ["teams/quantity_hold/Source.json", "teams/quantity_hold/Rules.json",
              "teams/quantity_hold/replay.py", "teams/net_hold/data.py", "teams/net_hold/record.py",
              "venue_public/Manifest.json"] + ["venue_public/"+s+".csv" for s in SYMBOLS]
    return {name: digest(LAB/name) for name in files}


def controls():
    assert check() == load(HERE/"Inputs.json")
    found = {}
    with (ROOT/"support/Accounts.csv").open(encoding="ascii", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["strategy"] != "plurality" or int(row["micro"]) not in CHARGES:
                continue
            pair = row["period"], int(row["micro"])
            assert pair not in found and row["missing"] == row["unresolved"] == "0"
            found[pair] = (D(row["passive"]), D(row["cash"]))
    assert set(found) == {(p, c) for p in SPANS for c in CHARGES}
    return found


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    pins = check()
    if sys.argv[1:] == ["--record"]:
        with (HERE/"Inputs.json").open("x", encoding="ascii") as output:
            json.dump(pins, output, indent=2, sort_keys=True)
            output.write("\n")
    print(len(pins), "sources verified", len(controls()), "pairs of controls")
