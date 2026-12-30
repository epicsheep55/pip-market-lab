"""Replay show(), not a transport, with fabricated records separated in time."""
from pathlib import Path
from runpy import run_path
from contextlib import redirect_stdout
from io import StringIO
import json

HERE=Path(__file__).resolve().parent

def check():
    load=run_path(str(HERE.parent/"news.py"))
    mod=load["load"](HERE.parent/"First.txt",load["ORIGINAL"])
    second=10**9
    receipt=mod["count_ns"]("2026-12-30T17:00:00Z")
    reported=receipt+2*second
    printed=[]
    for age in (89*second,90*second,90*second+1,-1):
        q=dict(ax="V",bx="V",z="C",t=mod["stamp"](receipt-age),ap=101,bp=100,bs=1,c=["R"])
        q["as"]=1
        quotes=mod["parse_quotes"]({"quotes":{"AAPL":q}},receipt)
        news=mod["parse_news"]({"news":[]},reported)
        ts=StringIO()
        with redirect_stdout(ts):
            mod["show"](dict(quotes=quotes,news=news))
        item=[line.split() for line in ts.getvalue().splitlines() if line.startswith("AAPL ")][0]
        printed.append(dict(age_at_body_ns=age,age_at_news_ns=age+2*second,
                            displayed_age_s=item[3],status=" ".join(item[4:])))
    if [x["status"] for x in printed] != ["recent IEX","recent IEX","old","future"]:
        raise AssertionError("display status")
    if [x["displayed_age_s"] for x in printed]!=["89.00","90.00","90.00","-0.00"]:
        raise AssertionError("display ages")
    return dict(controls=printed,expired_before_news_still_recent=2,network_calls=0)

if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
