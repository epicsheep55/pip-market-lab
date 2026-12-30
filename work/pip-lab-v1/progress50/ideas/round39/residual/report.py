"""Read only explicitly released schedule and terms files, with independent hash pins."""
import csv
from datetime import datetime, timedelta, UTC
from hashlib import file_digest
import json
from pathlib import Path
import sys

release = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(release / "residual"))
from picked import COINS, COUNTS, MEASURES, attribute, decision, display


def checked(file, digest):
    with file.open("rb") as f:
        assert file_digest(f, "sha256").hexdigest() == digest, file


def rows(file):
    with file.open(encoding="ascii", newline="") as f:
        yield from csv.DictReader(f)


def report(agreement, schedule, terms, target):
    chosen = release / "breadth/Schedule.csv"
    ledger = release / "Terms.csv"
    checked(release / "Plan.md", "9ccd39e58b98f54f54b2b3ca6657a01fa7145c066d28c4e0eef1e6a1b087d809")
    for path, digest in ((release / "Agreement.json", agreement), (chosen, schedule), (ledger, terms)):
        checked(path, digest)
    contract = json.loads((release / "Agreement.json").read_bytes())
    assert contract["files"]["Terms.csv"] == terms and contract["schedule"] == schedule
    full = datetime(2025, 8, 1, tzinfo=UTC)
    restart = datetime(2026, 8, 1, tzinfo=UTC)
    end = datetime(2026, 12, 1, tzinfo=UTC)
    feeds = ("kucoin", "binance")
    fees = ("0", "200")
    choices = {feed: {} for feed in feeds}
    for r in rows(chosen):
        feed, t, s = r["feed"], r["decision"], r["symbol"]
        d = datetime.fromisoformat(t)
        assert full <= d and d + timedelta(hours=25) < end
        assert (d - full) % timedelta(hours=6) == timedelta(0)
        assert int(r["restart"]) == int(d >= restart)
        assert s in COINS and t not in choices[feed]
        choices[feed][t] = s, d >= restart
    fields = COUNTS + MEASURES
    prefix = ["window", "feed", "micro"]
    picked = [prefix + ["picked"] + fields + ["contribution", "gap_mean_exact", "contribution_exact"]]
    comparison = [prefix + ["subset"] + fields + ["gap_mean_exact"]]
    for feed in feeds:
        for fee in fees:
            offers = {t: {} for t in choices[feed]}
            for r in rows(ledger):
                assert r["feed"] in feeds and r["micro"] in fees
                if (r["feed"], r["micro"]) != (feed, fee):
                    continue
                t, s = r["decision"], r["symbol"]
                assert t in offers and s in COINS and s not in offers[t]
                offers[t][s] = {f: r[f] for f in ("status", "debit", "credit", "net")}
            events = [(decision(s, offers[t]), recent) for t, (s, recent) in choices[feed].items()]
            for window in ("full", "restart"):
                sample = [e for e, recent in events if window == "full" or recent]
                by_name, total, omitted = attribute(sample)
                for s in COINS:
                    values = [display(by_name[s][field]) for field in fields + ["contribution"]]
                    picked.append([window, feed, fee, s, *values, by_name[s]["gap_mean"], by_name[s]["contribution"]])
                for name, data in (("all", total), ("without_zec_picks", omitted)):
                    comparison.append([window, feed, fee, name, *(display(data[f]) for f in fields), data["gap_mean"]])
    csv.writer(sys.stdout, lineterminator="\n").writerows({"picked": picked, "sensitivity": comparison}[target])


if __name__ == "__main__":
    assert len(sys.argv) == 6 and sys.argv[1] == "--release"
    report(*sys.argv[2:])
