"""Independent, section-specific assertions about the displayed research page."""
from pathlib import Path
import re
import runpy

HERE=Path(__file__).resolve().parent
load=lambda filename:runpy.run_path(HERE/filename)
helpers=load("static.py")
Page,need=helpers["Page"],helpers["need"]
facts=load("facts.py")["facts"]


def check(html):
    source=facts()
    page=Page(html)
    text=page.text["all"]
    def require_words(section,*words):
        for word in words:
            need(word in page.text[section],f"{section} missing {word}")
    def cents(value):
        whole,tail=divmod(value,10000)
        return str(whole)+(f".{tail:04d}".rstrip("0") if tail else "")+"¢"
    expected={"market-count":"1/4","sale-count":"0/100","reference-amount":cents(source["study"]),
              "eight-amount":cents(source["balance"][0]),"example-minimum":"51.5¢",
              "example-net":cents(source["recovery"]),"example-gap":cents(source["shortfall"]),"example-flat":"54¢"}
    need(all(page.fields.get(key)==value for key,value in expected.items()),"wrong number, label or hidden field")
    require_words("all","offline snapshot","30 dec 2026","market checks 1/4","new paper sales 0/100",
                  "cannot be scaled","17738–17749","no trading permissions changed")
    need(text.count("market checks ")==1 and text.count("new paper sales ")==1,"duplicate milestone")
    need(not re.search(r"(?i)\b(?:live updates?|trading (?:approved|authorized|enabled)|(?:profit|growth) (?:verified|proven|guaranteed)|"
                       r"(?:verified|actual|funded|live) balance|can replace the required|new credit|paper sale completed|ready to trade)\b",text),
         "unsupported profit, authority, or observation")
    require_words("sizing","disconnected reference","$10 assumed × 5% 50¢","$8 sizing example","$8 equity × 5% 40¢",
                  "assumed equity","60¢","80¢","$8.50","balance","target","costs can change the final size")
    need("starting amount sets the size" not in text,"starting capital is not the sizing base")
    require_words("return","hypothetical","immediate resale","minimum tokens","resale minimum 51.5¢",
                  "fees at 2¢ each way −4¢","after both fees 47.5¢","95%","2.5¢ shortfall",
                  "54¢ before fees","$1 per usdc","no setup deposit")
    require_words("binding","1 complete","2 next","3 waiting","4 waiting","verified pumpswap pool",
                  "first fresh market","migration, rug guard and macro chief","no veto","same review",
                  "50¢ order","0.74%","exact minimum lot","setup and rent","62¢","47.5¢ before rent",
                  "paper sales count separately","later exit","same lot","full cost","missing exit stays open")
    require_words("evidence","12 watch-only scans","31 candidate reviews","22 skipped","9 failed",
                  "no complete pair or entry")
    require_words("pending","reference study","pending","not counted","order","build","in time",
                  "0.75%","cannot replace","50¢ order")
    require_words("pilot","separate $8 pilot","not started","$8 free","own prices after reserves",
                  "reference quotes cannot carry over","no sales")
    need("$7.40" not in page.text["pilot"],"pilot mixed with sizing inputs")
    need("0.75%" not in page.text["binding"] and "0.74%" not in page.text["evidence"],"mixed studies")
    return True


def run():
    html=(HERE.parent/"EightDollars.html").read_text(encoding="utf8")
    check(html)
    tests=load("challenge.py")
    unsafe=tests["static_checks"](html)
    cases=[
        ("market-count","sale-count"),('id="market-count">1/4','id="market-count">2/4'),
        ('id="sale-count">0/100','id="sale-count">1/100'),("$10 assumed","$10 funded"),
        ("$8 equity","$8 confirmed cash"),("$8 free","$7.40 free"),("cannot be scaled","can be scaled"),
        ('id="eight-amount"','id="eight-amount" aria-hidden="true"'),("40¢</strong>","50¢</strong>"),
        ("hypothetical 50¢","completed 50¢"),("51.5¢","50¢"),("−4¢","−2¢"),("2.5¢","0¢"),
        ("54¢","52¢"),("0.74%","0.75%"),("50¢ Order","40¢ Build"),("exact minimum lot","estimated lot"),
        ("62¢","80¢"),("47.5¢ before rent","47.5¢ after rent"),("no veto","a veto"),
        ("later exit","simultaneous sale"),("missing exit stays open","missing exit earns profit"),
        ("31 candidate reviews","30 candidate reviews"),("22 skipped","21 skipped"),("9 failed","9 passed"),
        ("No complete pair or entry","One complete pair or entry"),("Not counted","Credited"),
        ("cannot replace","can replace"),("0.75%","0.74%"),("No trading permissions changed","Trading enabled"),
        ("Not started","Trading underway"),("cannot carry over","can carry over"),
        ("no sales to the 100","three sales to the 100"),("assumed equity","starting cash"),
        ("Costs can change the final size","The final size is guaranteed"),
        ("</style>",'body:before{content:"Profit verified"}</style>'),
    ]
    need(all(old in html for old,_ in cases),"an example needs updating")
    false_claims=tests["rejected"](check,((old,html.replace(old,new,1)) for old,new in cases))
    print("PASS published wording and arithmetic.",unsafe,"active/hidden changes and",false_claims,"misleading changes rejected.")
    return True


if __name__=="__main__":
    run()
