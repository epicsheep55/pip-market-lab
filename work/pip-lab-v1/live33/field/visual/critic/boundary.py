"""First receipt plus entirely synthetic later results. Never reads a later observation."""
from pathlib import Path
from runpy import run_path
import re

HERE=Path(__file__).resolve().parent
checker=run_path(HERE/"review.py")
check,Claims=checker["check"],checker["Claims"]
saved=(HERE.parent/"first/PriceChecks.html").read_text(encoding="utf-8")
assert check(saved)
# These labels exist only for the adversarial tests below. No actual later cycles are represented.
SYNTHETIC=["No check","Blank","No candidates","Expired","Technical pass","No pair",
           "Technical pass","No check","Blank","Technical pass","Independent hold","Risk outage"]
START=17738
stale=3

def insert_window(rows,all_count,later_count):
    content=" ".join(f"<div>Slot {i+1} Cycle {cycle} <span>{label}</span></div>" for i,(cycle,label) in enumerate(rows))
    section=f"""<section id="window">Synthetic test only. The first cycle is included once in 12.
    Technical passes All scans {all_count}/12 Later scans {later_count}/11
    <div class="marker">{content}</div></section>"""
    start='<div class="lower">'
    assert saved.count(start)==1
    return saved.replace(start,section+start)


def compare_visible(html):
    check(html)
    doc=Claims()
    doc.feed(html)
    doc.close()
    win=doc.select("#window")
    extraction=re.findall(r"slot (\d+) cycle (\d+) (.*?)(?= slot \d+ cycle |$)",win)
    truth=[(str(i+1),str(START+i),label.lower()) for i,label in enumerate(SYNTHETIC)]
    if extraction!=truth:
        raise ValueError("The slot label, chronology or retained gap changed.")
    actual=SYNTHETIC.count("Technical pass")
    if f"all scans {actual}/12 later scans {actual}/11" not in win:
        raise ValueError("Pass counts do not match the separate synthetic evidence")
    return True


def run():
    tested=0
    def reject(html,validator):
        nonlocal tested
        try:
            validator(html)
        except ValueError:
            tested+=1
        else:
            raise AssertionError("Unexpectedly accepted boundary mutation "+str(tested+1))
    for old,new in [
        ("03:06:30.540","03:06:30.655"),("03:06:30.654","03:06:30.539"),
        ("Published ","Observed "),("Observed ","Published "),
        ('data-first="approved">0','data-first="approved">1'),
        ('data-first="vetoed">3','data-first="vetoed">0'),
        ('data-first="skipped">3','data-first="skipped">0'),
        ('data-first="failed">0','data-first="failed">3'),
        ('data-first="checked">0/3','data-first="checked">3/3'),
        ('data-first="pairs">0','data-first="pairs">1'),
        ("quote availability untested","a stale quote"),
        ("quote availability untested","an unobserved scan"),
        ("quote availability untested","quotes unavailable"),
        ("technical check still needed a current pair","technical check declared a technical pass"),
    ]:
        assert old in saved,old
        reject(saved.replace(old,new),check)
    rows=list(enumerate(SYNTHETIC,START))
    good=insert_window(rows,3,3)
    assert compare_visible(good)
    for overall,later in [(4,3),(3,4),(12,12),(13,11),(4,4),(2,2),(0,0)]:
        reject(insert_window(rows,overall,later),compare_visible)
    for old,new in [
        ("3/12","3/13"),("3/11","3/12"),("included once","included again"),
        ("Technical passes","Trading enabled"),("Synthetic test only","The release caused recovery"),
        ("Synthetic test only","Approved trades"),("Synthetic test only","Confirmed profit"),
    ]:
        reject(good.replace(old,new),compare_visible)
    for j,label in [(0,"Technical pass"),(1,"No candidates"),(2,"Blank"),(stale,"Technical pass"),
                    (4,"No pair"),(5,"Technical pass"),(10,"Technical pass"),(11,"Technical pass")]:
        mutant=list(rows)
        mutant[j]=(START+j,label)
        reject(insert_window(mutant,3,3),compare_visible)
    for contaminated in (rows[1:],rows+[rows[0]],rows[1:]+[(START+12,"No check")],
                         [rows[0],rows[0],*rows[2:]],rows[::-1],[(17683,"Technical pass")]+rows[1:]):
        reject(insert_window(contaminated,3,3),compare_visible)
    print("PASS: saved first report, one synthetic window,",tested,"rejected changes")

if __name__=="__main__":
    run()
