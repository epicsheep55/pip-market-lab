"""Build a self-contained, read-only dashboard using only local assets."""
import json,html
from pathlib import Path
from records import ROOT
from report_data import snapshot,export

def render(q):
    page=(ROOT/"trials.html").read_text(encoding='utf8')
    for field,filename in (("CSS","trials.css"),("JS","trials.js")):
        src=(ROOT/filename).read_text(encoding='utf8')
        if "</script>"in src.lower() or "</style>"in src.lower():raise ValueError("unexpected asset")
        page=page.replace("{{"+field+"}}",src)
    j=json.dumps(q,allow_nan=False,separators=(',',':'),ensure_ascii=True).replace("&",r"\u0026").replace("<",r"\u003c").replace(">",r"\u003e")
    page=page.replace("{{DATA}}",j)
    if "{{DATA}}"in page:raise ValueError("missing script")
    return page

def preview():
    from follow_report import decorate
    import market_note
    q=decorate(snapshot())
    q["markets"]=market_note.add(q)
    import collection_note
    q["collection"]=collection_note.readings(q)
    import eight_note
    _,q['eight'],_=eight_note.analyze(q['generated'])
    import score_note
    q['scores']=score_note.panel()
    import pattern_note
    q['patterns']=pattern_note.panel()
    import continuity_note
    _,q['continuity'],_=continuity_note.analyze(q['generated'])
    import overview
    q["overview"]=overview.panel(q)
    import restart_note
    restart_note.mark(q)
    import route_reasons
    q["routes"]=route_reasons.panel(q)
    import market_replay, rejected_prices
    q["market_replay"]=market_replay.panel(q)
    q["sampled_prices"]=rejected_prices.panel(q)
    import sniper_note
    q["sniper"]=sniper_note.extra(sniper_note.read())
    import cost_note
    q['affordability']=cost_note.panel(q['generated'])
    export(q,"reportdata.json")
    page=render(q)
    (ROOT/'preview.html').write_text(page,encoding="utf8",newline="\n")
    print("Reviews",q["prospective"]["stats"]["reviews"],"characters",len(page))
if __name__=="__main__":preview()
