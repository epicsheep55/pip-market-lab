"""Run isolated content tests. Only local source and synthetic markup are used."""
from pathlib import Path
from runpy import run_path
root=Path(__file__).resolve().parent
check=run_path(root/"review.py")["check"]
before="Cycle 17664 Reports 0/3 Checked 0/3 Pairs 0"
later="Cycle 17683 Reports 2/2 Checked 1/2 Pairs 1"
wait="Awaiting the first scan"
def page(status):
    cards="".join(f"<article>{card}</article>" for card in [before,"Natural recovery "+later,"After release "+status])
    return (root.parent/"template.html").read_text(encoding="utf-8").replace("@@SCANS@@",cards)

negatives=0
def refuse(html,pending=True):
    global negatives
    try:
        check(html,pending)
    except ValueError:
        negatives+=1
        return
    raise AssertionError("accepted a forbidden mutation")

base=page(wait)
assert check(base)
for cycle in (17684,17690,40600):
    assert check(page(f"Cycle {cycle} Reports 1/2 Checked 1/2 Pairs 0"),False)
refuse(page("Cycle 17683 Reports 2/2 Checked 2/2 Pairs 2"),False)
refuse(base,False)
refuse(page(wait+" 0/0"))
refuse(page(wait+" Quote pairs 0"))
refuse(page(wait+" Cycle 17685"))
refuse(base.replace("0/100","1/100"))
refuse(base.replace("0/100","<span hidden>0/100</span>"))
refuse(base.replace("0/100","<span style='display:none'>0/100</span>"))
refuse(base.replace("1/4","3/4"))
refuse(base.replace("macro veto","vote"))
refuse(base.replace("227","228"))
refuse(base.replace("no recovered trades","222 recovered trades"))
refuse(base.replace(before,before.replace("Checked 0/3","Checked 1/3")))
refuse(base.replace(later,later.replace("Pairs 1","Pairs 0")))
refuse(base.replace(later,later.replace("Reports 2/2 Checked 1/2","Reports 1/2 Checked 2/2")))
refuse(base.replace("before the release","after the release"))
for bad in ["<script></script>", "<form></form>", "<button>View</button>",
            "<a>Open</a>", "<iframe></iframe>", "<span role=button>Click</span>",
            "<meta http-equiv=refresh content='5'>", "<img src=x>", "<p onclick='x'>go</p>",
            "<p tabindex=0>go</p>", "<p contenteditable>go</p>", "<p>Updates every minute</p>",
            "<p>Live dashboard</p>", "<style>div{background:url(example)}</style>",
            "<style>@import 'other.css';</style>"]:
    refuse(base.replace("</body>",bad+"</body>"))
print(f"PASS: pending, three later cycles, and {negatives} negative cases.")
if (root.parent/"PriceChecks.html").is_file():
    html=(root.parent/"PriceChecks.html").read_text(encoding="utf-8")
    assert check(html,wait in html)
    print("PASS: saved PriceChecks.html")
