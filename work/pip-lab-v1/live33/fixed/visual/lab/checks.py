"""Assertions shared between the offline browser run and its receipt verifier."""
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
precision=run_path(str(HERE/"precision/verify.py"))
WIDTHS=[320,360,370,371,380,381,385,386,390,412,428,429,540,541,570,571,700,701,740,741,768,880,881,890,891,900,901,1000,1001,1024,1280,1440]
FOCUS=[390,1280]
LABELS=[["Market checks","1 of 4 · 25%"],["Qualifying paper sales","0 of 100"]]
BARS=[[1,4,"Market checks, one of four"],[0,100,"Qualifying simulated sales, zero of 100"]]
SOURCES={"Lab.html":"358e3571ad3036b3d074b5ab7ebdae4c82633d09305d1ede43253d3ffdc55632",
         "Coverage.html":"c2b7f65f0f0521f17285ad36e5d8e45a5882d15e4f348f16eb36565a96b75865",
         "NativeTest.html":"ec9a451b366ff2afbc6e3639b8f853f51f7ea6345c6a5d0ec1941c977c58ccc1"}
RADIOS=["Order","Build","0.3¢","2¢","None","One","Two","Unsure"]
GROUPS=["Price method","Estimated fee each way","Setup deposits held"]


def check_row(row):
    key=[row[k] for k in ("method","fee","held")]
    assert row["text"]==precision["expected"](*key),key
    assert row["live"] and not row["issues"] and row["counters"]==BARS,(key,row["issues"])
    assert row["color"]==("rgb(114, 235, 194)" if key[1]=="ceiling" else "rgb(255, 193, 131)"),key
    if key[2]=="unknown":
        assert row["pixels"] is row["shares"] is None and row["length"]==0 and row["ruler"] is False
    else:
        assert row["ruler"] is True and row["length"]>0
        assert abs(sum(row["shares"])-100)<.001 and abs(sum(row["pixels"])-row["length"])<.1
        for pixels,share in zip(row["pixels"],row["shares"],strict=True):
            assert abs(pixels-row["length"]*share/100)<.1,(key,pixels,share)


def check_rows(rows):
    assert precision["check_rows"](rows)
    for row in rows:
        check_row(row)


def check_ax(a):
    assert a["bars"]==BARS and a["groups"]==GROUPS
    assert [x[0] for x in a["radios"]]==RADIOS and all(x[1] for x in a["radios"])
    assert [x[0] for x in a["radios"] if x[2]]==["Order","0.3¢","None"]
    assert a["status"]==[["polite",True]]
    assert len(a["links"])==5 and all(a["links"])
    assert a["regions"]==["Interactive resale example","Research results"]


def check_geometry(row,w,links):
    assert row["width"]==row["page"]==w and not row["issues"] and row["links"]==links,(w,row)
    if row["bars"]:
        assert row["bars"]==BARS and row["labels"]==LABELS
