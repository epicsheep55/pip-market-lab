"""17:34 UTC snapshot. Preserve array order and expose only instrument metadata."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[4]
TYPES = {"Common Stock":"common", "Class A Common Stock":"common", "Ordinary Shares":"ordinary",
         "Class A Ordinary Shares":"ordinary", "American Depositary Shares":"ADS",
         "Warrant":"warrant", "Warrants":"warrant", "Rights":"right", "Contingent Value Rights":"contingent_right"}


def require(ok):
    if not ok:
        raise ValueError("snapshot or symbol mismatch")


def check():
    packet = (LAB/"pulse33/operator/paper/AppMovers.json").read_bytes()
    raw = (LAB/"world33/dataset/first/inputs/nasdaq.txt").read_bytes()
    require(sha256(packet).hexdigest() == "31d8a9d24bd351d5cc6d6b9ea41fba62fdf2a271b0b54bc381a51fe5f31b7747")
    require(sha256(raw).hexdigest() == "8a5f9fe98c6ec5f78ca99d127f34d9df4041474c6ab9c6704ad9129d9c315948")
    data, lines = json.loads(packet), raw.decode().splitlines()
    require(data["asof_utc"] == "2026-12-30T17:34:00.124086438Z" and data["market"] == "stocks"
            and data["mode"] == "paper data" and data["requested_per_side"] == 50
            and data["research_only"] is True and data["orders"] == 0)
    require(lines[0].split("|") == ["Symbol","Security Name","Market Category","Test Issue",
                                    "Financial Status","Round Lot Size","ETF","NextShares"])
    directory = {}
    for n, line in enumerate(lines[1:-1], 2):
        s, name, _, test, status, _, etf, nxt = line.split("|")
        if test == etf == nxt == "N":
            directory.setdefault(s, []).append((n, name.rsplit(" - ", 1)[-1], status))
    seen = set()
    out = {"asof_utc":data["asof_utc"]}
    for side, length, expected in (("gainers",24,"DFLI CYCU NWGL JLHL INTZ"),("losers",10,"LXEH WXM LNKS JEM FFAI")):
        rows = []
        for position, item in enumerate(data[side], 1):
            require(set(item) == {"symbol","price","percent_change"})
            s = item["symbol"]
            require(type(s) is str and s not in seen)
            seen.add(s)
            if s in directory:
                (line, description, flag), = directory[s]
                kind = TYPES[description]
            else:
                require(s in {"FLYX.WS","CLBR.WS","NE.WS"})
                line, kind, flag = None, "unmatched", None
            rows.append(dict(position=position,symbol=s,line=line,kind=kind,status=flag))
        five = [r["symbol"] for r in rows if r["kind"] in ("common","ordinary","ADS")][:5]
        require(len(rows) == length and five == expected.split())
        out[side] = dict(first_five=five, rows=rows)
    both = out["gainers"]["rows"] + out["losers"]["rows"]
    out["counts"] = dict(Counter(r["kind"] for r in both))
    out["status_D"] = [r["symbol"] for r in both if r["status"] == "D"]
    require(out["counts"] == dict(common=4,ordinary=5,ADS=2,warrant=16,right=3,contingent_right=1,unmatched=3))
    require(out["status_D"] == "DFLI DFLIW SLXNW KITTW INTZ GTERW FFAI".split())
    require([(r["symbol"],r["line"],r["kind"]) for r in both if r["symbol"] in ("INTZ","NWCLW","ZOOZW")]
            == [("INTZ",2591,"common"),("NWCLW",3545,"warrant"),("ZOOZW",5559,"warrant")])
    return out


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
