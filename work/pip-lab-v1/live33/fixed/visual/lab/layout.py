"""Independent offline physical-input, accessibility and layout checks. Windows, Python 3.12."""
import json
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
for module in ("offline.py","checks.py"):
    globals().update({k:v for k,v in run_path(str(HERE/module)).items() if not k.startswith("_")})
probe=(HERE/"probe.js").read_text(encoding="utf8")


def test(b,func):
    return b.evaluate(probe+"."+func+"()")


def viewport(b,w):
    b.viewport(w,844 if w<=740 else 955,w<=740)


def reopen(b,name):
    open_page(b,COVERAGE if name==LAB else LAB)
    open_page(b,name)


def accessibility(b):
    nodes=b.call("Accessibility.getFullAXTree")["nodes"]
    role=lambda s:[n for n in nodes if n["role"]["value"]==s]
    name=lambda n:n.get("name",{}).get("value")
    prop=lambda n,k:next((x["value"]["value"] for x in n.get("properties",[]) if x["name"]==k),None)
    d=dict(bars=[[n["value"]["value"],prop(n,"valuemax"),name(n)] for n in role("progressbar")],
           radios=[[name(n),prop(n,"focusable"),prop(n,"checked")=="true"] for n in role("radio")],
           groups=list(map(name,role("group"))),links=list(map(name,role("link"))),
           status=[[prop(n,"live"),prop(n,"atomic")] for n in role("status")],
           regions=list(map(name,role("region"))))
    check_ax(d)
    return d


def hit(b,value,mobile):
    script="""(()=>{
      const e=document.querySelector('input[value="'+VALUE+'"]');
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
      if(document.elementFromPoint(x,y)!==e)throw Error('unreachable');
      return {x,y};
    })()""".replace("VALUE",json.dumps(value))
    pt=b.evaluate(script)
    if mobile:
        b.call("Input.dispatchTouchEvent",type="touchStart",touchPoints=[pt])
        b.call("Input.dispatchTouchEvent",type="touchEnd",touchPoints=[])
    else:
        for action in ("mousePressed","mouseReleased"):
            b.call("Input.dispatchMouseEvent",type=action,button="left",clickCount=1,**pt)
    assert b.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(document.querySelector('input[value=\""+value+"\"]').checked))))"),value


def gestures(b,log,w,prefix):
    mobile=w==390
    b.call("Emulation.setTouchEmulationEnabled",enabled=mobile)
    reopen(b,LAB)
    rows=[]
    current={"method":"Order","fee":"ceiling","held":"no_new_deposit"}
    for key in precision["KEYS"]:
        for group,v in zip(current,key,strict=True):
            if not rows or current[group]!=v:
                hit(b,v,mobile)
                current[group]=v
        row=test(b,"state")
        assert tuple(row[g] for g in current)==key,key
        rows.append(row)
        if key==("Build","reference","two"):
            shot(b,log,prefix+"Two.png")
        if key==("Order","ceiling","unknown"):
            shot(b,log,prefix+"Unknown.png")
    check_rows(rows)
    b.call("Emulation.setTouchEmulationEnabled",enabled=False)
    log["inputs"][prefix]=rows


def focused(b,label):
    d=test(b,"focus")
    assert d["id"]==label and d["visible"],(label,d)
    return d


def keyboard(b,log,prefix):
    reopen(b,LAB)
    sequence=[]
    b.key("Tab",9)
    sequence.append(focused(b,LINKS[LAB][0]))
    for values in (["Order","Build"],["ceiling","reference"],["no_new_deposit","one","two","unknown"]):
        b.key("Tab",9)
        for i,v in enumerate(values+[values[0]]):
            if i:
                b.key("ArrowRight",39)
            sequence.append(focused(b,v))
            row=test(b,"state")
            check_row(row)
            assert v in (row["method"],row["fee"],row["held"]),v
    for href in LINKS[LAB][1:]:
        b.key("Tab",9)
        sequence.append(focused(b,href))
    log["keys"][prefix]=sequence


def follow_links(b,log,prefix):
    for page in PAGES:
        for idx,target in enumerate(LINKS[page]):
            reopen(b,page)
            tabs=idx+1+(3 if page==LAB and idx>0 else 0)
            for _ in range(tabs):
                b.key("Tab",9)
            focused(b,target)
            b.key("Enter",13)
            api["ready"](b,target)
            assert b.evaluate("location.href")==(PUB/target).as_uri()
            log["links"].append(dict(device=prefix,page=page,tabs=tabs,href=target))


def no_script(b,log,prefix):
    b.call("Emulation.setScriptExecutionDisabled",value=True)
    try:
        reopen(b,LAB)
        row=b.evaluate("""(()=>{
          const n=document.querySelector('noscript'), a=n.querySelector('a');
          return {link:a.getAttribute('href'),caption:a.innerText,visible:n.offsetHeight>0&&a.offsetWidth>0,
            noControls:!document.getElementById('options').offsetHeight&&!document.getElementById('result').offsetHeight,
            fits:document.documentElement.scrollWidth===innerWidth};
        })()""")
        assert row=={"link":NATIVE,"caption":"Read the full static comparison","visible":True,"noControls":True,"fits":True},row
        b.key("Tab",9)
        b.key("Tab",9)
        focused(b,NATIVE)
        b.key("Enter",13)
        api["ready"](b,NATIVE)
        log["fallback"][prefix]=row
    finally:
        b.call("Emulation.setScriptExecutionDisabled",value=False)


def run():
    log=dict(geometry={},states={},inputs={},keys={},links=[],accessibility={},fallback={})
    with offline(log) as b:
        for key,v in SOURCES.items():
            assert log["sources"][key]==v,key
        for name in PAGES:
            open_page(b,name)
            log["geometry"][name]=[]
            for w in WIDTHS:
                viewport(b,w)
                if name==LAB:
                    reopen(b,LAB)
                    assert b.evaluate("!document.querySelector('noscript').offsetHeight && navigator.onLine===false")
                row=test(b,"other")
                check_geometry(row,w,LINKS[name])
                log["geometry"][name].append(row)
                if w in FOCUS:
                    tag=("" if name==LAB else name[:-5])+("Phone" if w==390 else "Desktop")
                    shot(b,log,tag+".png")
                if name==LAB:
                    rows=test(b,"sweep")
                    check_rows(rows)
                    log["states"][str(w)]=rows
        for w,prefix in ((390,"Phone"),(1280,"Desktop")):
            viewport(b,w)
            reopen(b,LAB)
            log["accessibility"][prefix]=accessibility(b)
            gestures(b,log,w,prefix)
            keyboard(b,log,prefix)
            follow_links(b,log,prefix)
            no_script(b,log,prefix)
    (HERE/"Layout.json").write_text(json.dumps(log,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf8")
    print("PASS",len(WIDTHS),"widths, 16 states each, plus touch/mouse, keyboard, 20 links, 2 script-disabled routes")


if __name__=="__main__":
    run()
