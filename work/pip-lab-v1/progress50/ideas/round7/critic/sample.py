"""Independent pre-score sample from public spot ZIPs only. Run with Python 3.12 -B."""
import ast
from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from hashlib import sha256
from io import BytesIO, StringIO
from itertools import groupby, islice
import json
import math
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]
WORK = BASE.parents[1]
ARCH = WORK / "pip-leap/architecture"
MACRO = WORK / "pip-eight-evidence/macro-archive"
TICKERS = "BNB BTC ETH SOL TAO XRP ZEC".split()
START = datetime(2024, 7, 8, tzinfo=UTC)
H = timedelta(hours=1)
RULES = "breadth dip downside expansion recovery residual retest steady".split()


def pinned(path, digest):
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == digest, path.name
    return raw


def selectors():
    freeze = json.loads(pinned(BASE/"Freeze.json",
        "31a48aefb172039aa6f77c2d473c9c885425346024171987ef25bfe3192399d2"))
    functions = {}
    for name in RULES:
        key = "ideas/"+name
        code = pinned(BASE/key/"rule.py", freeze["rules"][key])
        tree = ast.parse(code)
        function, = tree.body
        assert function.name == "choose" and ast.unparse(function.args) == "history, original"
        assert not any(isinstance(n, ast.Name) and n.id == "original" for n in ast.walk(tree))
        safe = {"max":max,"min":min,"sorted":sorted,"sum":sum,"len":len,"range":range}
        scope = {"__builtins__":safe}
        exec(compile(tree, key, "exec"), scope)
        functions[key] = scope["choose"]
    return functions


def prior(base, decision, index, verified):
    wanted = [decision - offset*H for offset in range(168,0,-1)]
    result = []
    symbol = base+"USDT"
    for month, group in groupby(wanted, key=lambda t:t.strftime("%Y-%m")):
        stamps = list(group)
        item = index[symbol, month]
        name = f"{symbol}-1h-{month}.zip"
        assert item["file"] == name and item["url"] == (
            f"https://data.binance.vision/data/spot/monthly/klines/{symbol}/1h/{name}")
        path = (MACRO if base == "BTC" else ARCH/"archive") / name
        packed = pinned(path, item["sha256"])
        assert path.with_suffix(".zip.CHECKSUM").read_text(encoding="ascii").split() == [item["sha256"],name]
        verified.add(name)
        scale = 1000 if stamps[0].year == 2024 else 1000000
        first = (stamps[0].day-1)*24 + stamps[0].hour
        with ZipFile(BytesIO(packed)) as z:
            member = name[:-4] + ".csv"
            assert z.namelist() == [member]
            with z.open(member) as source:
                take = islice(source, first, first+len(stamps))
                for expected, line in zip(stamps, take, strict=True):
                    row = line.rstrip(b"\r\n").split(b",")
                    assert len(row) == 12 and int(row[0]) == int(expected.timestamp())*scale
                    assert int(row[6]) == int((expected+H).timestamp())*scale-1
                    assert int(row[6]) < int(decision.timestamp())*scale
                    o,h,l,c,v,q = [float(row[k]) for k in (1,2,3,4,5,7)]
                    assert all(math.isfinite(x) and x>0 for x in (o,h,l,c,v,q))
                    assert l<=min(o,c)<=max(o,c)<=h and int(row[8])>0 and .999*l*v<=q<=1.001*h*v
                    assert 0<=float(row[9])<=v and 0<=float(row[10])<=q
                    result.append(c)
    assert len(result) == 168 and wanted[0] == decision-168*H and wanted[-1] == decision-H
    return tuple(result)


def sample():
    methods = selectors()
    manifest = json.loads(pinned(ARCH/"manifest.json",
        "761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078"))
    index = {(v["symbol"],v["month"]):v for v in manifest["sources"]}
    assert len(index) == len(manifest["sources"]) == 175
    verified, counts, rows = set(), Counter(), []
    for step in range(0,1501,100):
        decision = START + 6*step*H
        assert decision.hour == 0 and decision < datetime(2025,7,25,tzinfo=UTC)
        history = {s:prior(s,decision,index,verified) for s in TICKERS}
        for label, choose in methods.items():
            winner = choose(history.copy(), None)
            assert winner is None or winner in TICKERS
            rows.append((label,decision.strftime("%Y-%m-%dT%H:%MZ"),winner or ""))
            counts[label] += int(winner is not None)
    assert len(rows) == len({(k,t) for k,t,_ in rows}) == 128
    buf = StringIO(newline="")
    writer = csv.writer(buf,lineterminator="\n")
    writer.writerow(("rule","decision_utc","symbol"))
    writer.writerows(sorted(rows))
    content = buf.getvalue().encode("ascii")
    dest = HERE/"Sample.csv"
    if not dest.exists():
        with dest.open("xb") as out:
            out.write(content)
    assert dest.read_bytes() == content
    print("Decisions",rows[0][1],rows[-1][1],"verified ZIPs",len(verified))
    print("128 rows,",sum(counts.values()),"picks,",128-sum(counts.values()),"blanks")
    print(dict(counts),sha256(content).hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without optimization")
    sample()
