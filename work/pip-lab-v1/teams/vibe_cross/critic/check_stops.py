"""Post-score audit of the three stop assumptions, not a price adjustment."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
import csv
import io
import json
from pathlib import Path
import sys
import zipfile

HERE=Path(__file__).resolve().parent
ARCHIVES=HERE.parents[3]/"pip-eight-evidence"/"macro-archive"
PIN="cfdcccd13948e039c8e85678ed0a9eb60092cf749181c4a95f9e5b7c04ad064b"


def raw(path,pin):
    data=path.read_bytes()
    assert sha256(data).hexdigest()==pin
    return data


def main():
    assert sys.version_info[:2]==(3,12) and __debug__
    receipt=json.loads(raw(HERE/"Independent.json",PIN))
    content={file:raw(HERE/file,pin) for file,pin in receipt["files"].items()}
    pins=json.loads(content["Sources.json"])
    prices={r["date"]: Decimal(r["open"])
            for r in csv.DictReader(content["Prices.csv"].decode("ascii").splitlines())}
    trips=list(csv.DictReader(content["Trades.csv"].decode("ascii").splitlines()))
    seen={}
    for leg in trips:
        if leg["rule"]!="sma" or leg["reason"]!="stop":
            continue
        day=leg["exit_date"]
        if day in seen:
            assert leg["entry_date"]==seen[day]["entry"]
            continue
        name=f"BTCUSDT-1h-{day[:7]}"
        body=raw(ARCHIVES/(name+".zip"),pins[name]["zip"])
        with zipfile.ZipFile(io.BytesIO(body)) as zipped:
            rows=list(csv.reader(zipped.read(name+".csv").decode("ascii").splitlines()))
        i=24*(date.fromisoformat(day).day-1)
        threshold=Decimal("0.85")*prices[leg["entry_date"]]
        hours=rows[i:i+24]
        assert len(hours)==24 and Decimal(hours[0][1])==prices[day]
        first=next(h for h,row in enumerate(hours) if Decimal(row[3])<=threshold)
        o,hi,lo=map(Decimal,hours[first][1:4])
        seen[day]=dict(entry=leg["entry_date"],first_hour_utc=first,
                       stop=str(threshold),opening=str(o),high=str(hi),low=str(lo),
                       first_hour_opened_below=o<threshold,spanned=lo<=threshold<=hi)
    assert len(seen)==sum(1 for r in trips if r["case"]=="standard" and r["reason"]=="stop")
    data={"scope":"post-score hourly ranges only, no changed fills","parent":PIN,
          "checker":sha256(Path(__file__).read_bytes()).hexdigest(), "stops":seen}
    path=HERE/"Stops.json"
    blob=(json.dumps(data,sort_keys=True,indent=2)+"\n").encode()
    if sys.argv[1:]==["--save"]:
        with path.open("xb") as f:
            f.write(blob)
    assert path.read_bytes()==blob
    print(sha256(blob).hexdigest())


if __name__=="__main__":
    main()
