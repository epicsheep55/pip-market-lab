"""Generate an inert private research desk beside preserved earlier pages."""
from pathlib import Path
from html import escape as esc
from hashlib import sha256
from base64 import b64encode
import json,runpy,sys,re

HERE=Path(__file__).resolve().parent
PULSE=HERE.parent
ROOT=HERE.parents[3]
facts=runpy.run_path(str(HERE/"facts.py"))
def digest(s):return "'sha256-"+b64encode(sha256(s.encode('utf8')).digest()).decode('ascii')+"'"
def html(finished=False,tape=False):
    d=facts["gather"]("Ten" if finished else "Nine")
    more=runpy.run_path(str(HERE/"panels.py"))
    html=(HERE/"shell.html").read_text("utf8")
    css=(HERE/"pulse.css").read_text("utf8").strip()
    js=(HERE/"pulse.js").read_text("utf8").strip()
    csp="default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; object-src 'none'; style-src "+digest(css)+"; script-src "+digest(js)
    owner=[]
    for i,t in enumerate(d["teams"],1):
        ref='../../work/pip-lab-v1/pulse33/'+t['name']+'/Review.md'
        owner.append(f'<article class="card compact"><span class="micro">Team {i:02d} · {esc(t["name"].title())}</span><h3>{esc(t["role"])}</h3><p>{esc(t["mission"])}</p><div class="byline">Specialist · {esc(t["specialist"].replace("_"," "))}<br>Separate review · {esc(t["name"])} / critic</div><a href="{esc(ref)}">Open the review →</a></article>')
    links=[]
    for i,case in enumerate(d["cases"]):
        loc=case['path']
        assert (PULSE/loc/"Review.md").is_file() and re.fullmatch('[a-z0-9/]+',loc)
        links.append(f'<a hidden id="source-{i}" href="../../work/pip-lab-v1/pulse33/{loc}/Review.md">Read the {esc(case["name"].lower())} review →</a>')
    html=html.replace('id="owners"></div>','id="owners">'+"".join(owner)+'</div>').replace('<div id="comparison">',"".join(links)+'<div id="comparison">')
    content=facts["compact"](d).replace('&',r'\u0026').replace('<',r'\u003c').replace('>',r'\u003e')
    substitutions={
       'CSS':css,'JS':js,'POLICY':csp,'DATA':content,
       'US_STATE':'IEX snapshot',
       'JOB_COUNT':str(len(d['jobs'])),
       'US_NOTE':'Alpaca supplied all 21 quotes. Five of 18 core stocks passed at 17:38 UTC. Historical rankings and later observations are kept separate.',
       'US_PANEL':more["prices"](finished,tape),
       'US_NEWS':more["issuer"](),
       'TW_TERMS':esc(facts["load"]("validation/Result.json")["terms"]),
       'TAIWAN_PANEL':'<div class="notice">The second closing session is pending. The selection used prices already observed. Changes are descriptive only.</div>',
       'DEPTH_PANEL':more["depth"]()
    }
    for key,value in substitutions.items():
        old='%%'+key+'%%'
        if html.count(old)!=1:raise ValueError(key)
        html=html.replace(old,value)
    if '%%'in html:raise ValueError("Unknown slot")
    check=runpy.run_path(str(PULSE/'visual/roundtrip/critic/verify.py'))
    raw=html.encode('utf8')
    check['run'](raw)
    return raw
def pages(finished=False,tape=False):
    base=runpy.run_path(str(PULSE/'visual/wrap.py'))['pages']()
    return {**base,"Pulse.html":html(finished,tape)}
def build(dest,finished=False,tape=False):
    pack=pages(finished,tape)
    dest.mkdir(exist_ok=False)
    for name,raw in pack.items():
        with (dest/name).open('xb')as f:f.write(raw)
    print(json.dumps({k:sha256(b).hexdigest() for k,b in pack.items()}))
if __name__=='__main__':
    if sys.argv[1:]==['draft']:build(HERE/'draft')
    elif sys.argv[1:]==['publish']:build(ROOT/'outputs'/'Pip-Pulse',True,True)
    elif sys.argv[1:]==['check']:print(sha256(html()).hexdigest())
    else:raise SystemExit("choose check or draft")
