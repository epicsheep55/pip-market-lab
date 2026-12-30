"""PIP-402. Static provenance of PIP-388, without pricing or replay."""
import csv
import io
import json
from hashlib import sha256
from pathlib import Path

LAB = Path(__file__).resolve().parents[4]
RUN = "progress50/ideas/round47/"


def pinned(rel, digest):
    data = (LAB / rel).read_bytes()
    assert sha256(data).hexdigest() == digest
    return data


def check():
    release = json.loads(pinned(RUN + "Release.json",
        "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"))
    def archive(name):
        return pinned(RUN + name, release["files"][name])
    frozen = json.loads(archive("Freeze.json"))
    plan = archive("Plan.md").decode("utf8")
    assert "six-hour UTC review" in plan and "Minimum principal 42¢" in plan and "62¢" in plan
    assert frozen["hours_per_interval"] == 1 and frozen["lookback"] == 168
    assert frozen["feeds"] == ["kucoin", "binance"]
    assert release["historical"] and not release["accepted_for_live_use"]
    assert release["new_market_evidence"] == release["new_quote_pairs"] == 0
    assert release["overlapping"] and (release["original_days"], release["restart_days"]) == (487, 122)
    transfer = json.loads(pinned("progress50/transfer/Receipt.json", frozen["inputs"]["transfer/Receipt.json"]))
    rulebook = json.loads(pinned("teams/quantity_hold/Rules.json", frozen["rules"]))
    ruleplan = pinned("teams/quantity_hold/Plan.md",
        "64d5e5042c73fe323eb961c568b81098ea50d4a29a6af5ae90ba9085b7e8eb6a").decode()
    assert "kucoin_rules.json" in ruleplan and "USDT equals one dollar by assumption" in ruleplan

    market = json.loads(pinned("venue_public/Manifest.json",
        "da449729bfeef5bb1034803abc99d4a430e14d4cd274070e8d202f8c4d60879e"))
    method = pinned("venue_public/Plan.md",
        "70b19de9599b604a1545f94c5962b6402a5fa94241a33cdfbff4e056871516fd").decode()
    assert "kucoin.com" in method and "public spot API" in method and "against USDT" in method
    assert market["files"] == {k+".csv": v for k, v in transfer["sources"].items()}
    assert len(market["files"]) == 7 and set(rulebook) == set(transfer["sources"])
    for file, digest in market["files"].items():
        bars = pinned("venue_public/" + file, digest).splitlines()
        assert bars[0] == b"epoch,open,high,low,close,volume,turnover"
        assert int(bars[2].split(b",")[0]) - int(bars[1].split(b",")[0]) == 3600

    orig = json.loads(pinned("inputs/majors.json",
        "1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32"))
    later = json.loads(pinned("later_archive/Manifest.json",
        "d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6"))
    x = transfer["extra_archive"]
    assert (orig["end"] - orig["start"]) == 3600 * orig["hours"]
    assert orig["symbols"] == x["symbols"] and set(orig["symbols"]) == {k+"USDT" for k in rulebook}
    assert later["complete"] and len(later["sources"]) == x["checked_later_pairs"] == 28
    assert all("data.binance.vision/data/spot/monthly/klines/" in r["archive"] and "/1h/" in r["archive"]
               and r["symbol"] in orig["symbols"] and r["sha256"] == x["zip"][r["file"]]
               for r in later["sources"])
    receipts = list(csv.DictReader(io.StringIO(archive("Sales.csv").decode())))
    assert len(receipts) == release["verified"]["Sales"] == 678
    assert not {"pool", "mint", "program", "minimum_raw", "received_ms", "requested_ms"}.intersection(receipts[0])
    by_feed = {f: sum(r["feed"] == f for r in receipts) for f in frozen["feeds"]}
    assert by_feed == {"kucoin": 342, "binance": 336}
    return dict(
        sources=[
            dict(venue="KuCoin", instrument="spot", quote="USDT", bar_minutes=60, modeled_sales=342,
                 limitation="Hourly volume and turnover do not establish depth or fills at the modeled size."),
            dict(venue="Binance", instrument="spot", quote="USDT", bar_minutes=60, modeled_sales=336,
                 limitation="The replay reused KuCoin sizing rules. The bars do not verify Binance lot eligibility.")],
        review_hours=6, full_start_utc="2025-08-01", overlapping_restart_utc="2026-08-01",
        end_exclusive_utc="2026-12-01", quote_parity_assumed=True, new_quote_pairs=0,
        missing="No matching on-chain asset and pool proof, timed exact-size buy or sale of the same minimum units.",
        verified_trades=0, live_authority=False)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
