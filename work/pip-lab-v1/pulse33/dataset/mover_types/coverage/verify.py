"""Preserve supplied order and exact Nasdaq names. No venue aliasing or prices."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
INPUT = HERE.parents[3]/"world33/dataset/first/inputs"
PIN = "8a5f9fe98c6ec5f78ca99d127f34d9df4041474c6ab9c6704ad9129d9c315948"
SIDES = {
    "gainers": "DFLIW DFLI FLYX.WS BIVIW CYCU OGGWZ ECXWW DMAAR SLXNW TVACW FLDDW VWAVW JLHL EMISR COCHW KITTW GENVR TNONW RDACR FLL NWGL CLBR.WS ONMDW SMX".split(),
    "losers": "LXEH WXM GTERW DAVEW LNKS BGLWW JEM FFAI CDT NE.WS".split(),
}
TYPE = {"Common Stock":"common", "Class A Common Stock":"common", "Ordinary Shares":"ordinary",
        "Class A Ordinary Shares":"ordinary", "American Depositary Shares":"ADS",
        "Contingent Value Rights":"contingent_right", "Rights":"right",
        "Warrant":"warrant", "Warrants":"warrant"}


def require(ok):
    if not ok:
        raise ValueError("Nasdaq identity or rank mismatch")


def reconstruct():
    raw = (INPUT/"nasdaq.txt").read_bytes()
    receipt = json.loads((INPUT/"nasdaq.receipt.json").read_bytes())
    require(sha256(raw).hexdigest() == receipt["sha256"] == PIN and receipt["bytes"] == len(raw)
            and receipt["http"] == 200 and receipt["retrieved_utc"] == "2026-12-30T15:33:12.021Z")
    lines = raw.decode("utf-8").splitlines()
    require(lines[0] == "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares"
            and lines[-1] == "File Creation Time: 1230202610:01|||||||")
    wanted = set(SIDES["gainers"]+SIDES["losers"])
    require(len(wanted) == 34)
    matches = {}
    for i, line in enumerate(lines[1:-1], 2):
        symbol, name, category, test, flag, lot, etf, nextshares = line.split("|")
        if symbol not in wanted and symbol != "GEN":
            continue
        require(symbol not in matches and test == etf == nextshares == "N" and flag in ("N", "D"))
        matches[symbol] = dict(symbol=symbol, line=i, raw=line, status=flag, kind=TYPE[name.rsplit(" - ",1)[-1]])
    require(wanted-matches.keys() == {"FLYX.WS", "CLBR.WS", "NE.WS"})
    require(matches["GENVR"]["line"] == 2071 and matches["GENVR"]["kind"] == "contingent_right"
            and matches["GEN"]["line"] == 2068 and matches["GEN"]["kind"] == "common"
            and matches["FLL"]["line"] == 1872 and matches["FLL"]["kind"] == "common")
    result = dict(sha256=PIN, retrieved_utc=receipt["retrieved_utc"], source_url=receipt["url"],
                  header=lines[0], trailer=lines[-1], control_only=matches["GEN"])
    for side, symbols in SIDES.items():
        result[side] = [dict(position=i, **matches.get(s, dict(symbol=s, line=None, raw=None,
                               status=None, kind="unmatched"))) for i,s in enumerate(symbols,1)]
    return result


def check():
    result = reconstruct()
    require(result == json.loads((HERE/"Rows.json").read_bytes()))
    totals = Counter()
    flags = Counter()
    summary = {}
    for side in SIDES:
        rows = result[side]
        by_kind = Counter(r["kind"] for r in rows)
        totals.update(by_kind)
        flags.update(r["kind"] for r in rows if r["status"] == "D")
        subset = lambda kinds: [r["symbol"] for r in rows if r["kind"] in kinds][:5]
        summary[side] = dict(supplied=len(rows), counts=dict(by_kind),
                            status_D=[r["symbol"] for r in rows if r["status"] == "D"],
                            including_ADS=subset({"ordinary","common","ADS"}),
                            common_ordinary=subset({"ordinary","common"}))
    require(totals == {"common":5, "ordinary":5, "ADS":2, "warrant":15, "right":3,
                       "contingent_right":1, "unmatched":3} and flags == {"common":3,"warrant":4})
    for side, with_ads, direct, flagged in (
        ("gainers", "DFLI CYCU JLHL FLL NWGL", "DFLI CYCU JLHL FLL SMX", "DFLIW DFLI SLXNW KITTW FLL"),
        ("losers", "LXEH WXM LNKS JEM FFAI", "WXM LNKS JEM FFAI CDT", "GTERW FFAI")):
        require(summary[side]["including_ADS"] == with_ads.split()
                and summary[side]["common_ordinary"] == direct.split()
                and summary[side]["status_D"] == flagged.split())
    return dict(supplied=totals.total(), matched=totals.total()-totals["unmatched"], counts=dict(totals),
                status_D=flags.total(), status_D_by_kind=dict(flags), **summary)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
