"""Negative examples for the published twelve-scan page. All changes are in memory."""
from pathlib import Path
import re
import runpy

HERE=Path(__file__).resolve().parent
check=runpy.run_path(HERE/"final.py")["check"]

def run():
    html=(HERE.parent/"PriceChecks.html").read_text(encoding="utf8")
    assert check(html)
    slots=re.findall(r'<div data-cycle="\d+">.*?</div>',html)
    assert len(slots)==12
    changes=[
        (slots[0],""),(slots[0],slots[0]*2),(slots[2]+slots[3],slots[3]+slots[2]),
        (slots[4],slots[4].replace("No pair","Pass")),
        (slots[5],slots[5].replace("Partial","Skipped")),
        (slots[6],slots[6].replace("neutral","pass")),
        (slots[11],slots[11]+"<div>17750 Pass</div>"),
        ("372 votes","373 votes"),("03:11:53.310","03:11:53.069"),
        ("03:11:53.069","03:11:53.070"),("30 Dec 2026","29 Dec 2026"),
        ("21 candidates for safety","22 candidates for safety"),("1 because","2 because"),
        ("All 9 checks","All 8 checks"),("9 of 31","10 of 31"),
        ("All 31 reviews","All 30 reviews"),("307 timeout","306 timeout"),
        ("No labels carried over in this sample.","A label can carry over from an earlier review."),
        ("one safety report was missing","the provider was down"),
        ("every safety report","a single safety report"),
        ("<footer>","<footer>Trading was approved. "),
        ("<footer>","<footer>Same generation confirmed. "),
        ("<footer>","<footer>The release restored quotes. "),
    ]
    for k,val in re.findall(r'data-window="([a-z]+)">([0-9/]+)',html):
        prefix=f'data-window="{k}">'
        changes.append((prefix+val,prefix+"99"))
    for before,after in changes:
        assert before in html,before
        try:
            check(html.replace(before,after,1))
        except ValueError:
            continue
        raise AssertionError(before)
    print("PASS independent published-page review and",len(changes),"rejected changes")

if __name__=="__main__":
    run()
