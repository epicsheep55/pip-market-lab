"""Offline receipts for the three released pages. Never execute JavaScript or write HTML."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import re

HERE=Path(__file__).resolve()
VIS=HERE.parents[1]
FROZEN=VIS/"release"
APPEND_SHA256="3b30637955ab1ad52aa99709fd982a1bb9c5a52859d650eb0b9d586b48aca809"
RELEASE={
    "Stocks":"1907120c35e99aaa3e22f1f6a83ca5e2b635cd56285f3a65dffda6399b900386",
    "Holdings":"c73f637a7cac0a599c2dbb9dd2ccd74abbeb0d2106a269af2e55302bd9ff4280",
    "Participation":"8a7d83910701b153d4ab55fda20f8eb23a76697d44279b625b73715ae11bfcb8",
}
ROUTES={"Stocks":("snapshot","sector","page"),"Holdings":("packet","q"),"Participation":("inputs","delay","plot")}
POLICY=re.compile(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">')
SCRIPTS=re.compile(r"<script([^>]*)>(.*?)</script>",re.S|re.I)


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def digest(text):
    return sha256(text.encode("utf8")).hexdigest()


def token(text):
    raw=text.replace("\r\n","\n").replace("\r","\n").encode("utf8")
    return "'sha256-"+b64encode(sha256(raw).digest()).decode("ascii")+"'"


def policy(text):
    [meta]=POLICY.findall(text)
    pieces=[p.split() for p in meta.split(";") if p.strip()]
    csp={name:values for name,*values in pieces}
    require(len(csp)==len(pieces),"duplicate policy")
    for key in ("default-src","form-action","base-uri"):
        require(csp[key]==["'none'"],"weakened "+key)
    require(csp.get("connect-src",csp["default-src"])==["'none'"],"connections permitted")
    require("script-src-elem" not in csp and "script-src-attr" not in csp,"extra executable directive")
    scripts=SCRIPTS.findall(text)
    require(len(scripts)==text.count("<script") and not any("src=" in a for a,_ in scripts),"active resource")
    executable=[token(body) for attrs,body in scripts if 'type="application/json"' not in attrs]
    require(sorted(executable)==sorted(csp["script-src"]),"unbound script or policy")
    if csp["style-src"]!=["'unsafe-inline'"]:
        require(sorted(csp["style-src"])==sorted(token(css) for css in re.findall(r"<style>(.*?)</style>",text,re.S)),"changed CSS hash")
    return csp,scripts


def original(name,text):
    require(digest(text)==RELEASE[name],"unexpected release "+name)
    csp,blocks=policy(text)
    require(len(blocks)==2 and len(csp["script-src"])==(2 if name=="Participation" else 1),"initial count")
    ids=re.findall(r'\sid="([^"]+)"',text)
    require([n for n,keys in ROUTES.items() if all(ids.count(k)==1 for k in keys)]==[name],"non-unique route")
    js=blocks[-1][1]
    signatures={
        "Stocks":("const controls=['country','sector','source','price','kind','sales'];",
                  "for(const id of controls)by(id).addEventListener('change',apply);","page=1;",
                  "const query=fold(by('search').value)","by('page').value=String(page);",
                  "page=Math.max(1,Math.min(page,pages||1));","by('page').addEventListener('change',",
                  "by('page').max=String(pages||1)"),
        "Holdings":('function update(){page=0;render()}','$("q").addEventListener("input",update)',
                    'const q=$("q").value.toLowerCase().trim(),country=$("country").value;'),
        "Participation":('by("inputs").querySelectorAll("input,select")','for (const el of inputs) el.addEventListener("input",',
                         'if (el.id === "stop") priorStop = "none";','selected=12;render();'),
    }
    require(all(part in js for part in signatures[name]),"original handler changed")
    return csp,blocks


def verify(name,before,after,js):
    old,blocks=original(name,before)
    new,actual=policy(after)
    require(actual==blocks+[("",js)],"script moved or original changed")
    require(new==dict(old,**{"script-src":[token(js),*old["script-src"]]}),"unexpected policy edit")
    require(after.endswith(before[before.index("</body>"):]),"page tail changed")
    prefix="script-src "+token(js)+" "
    suffix="<script>"+js+"</script>\n</body>"
    require(after.count(prefix)==after.count(suffix)==1,"unrecognized insertion")
    reverted=after.replace(prefix,"script-src ",1).replace(suffix,"</body>",1)
    require(reverted==before,"unexpected HTML or navigation changes")
    return digest(after)


def trial(js):
    # The owner's integration function only reads history.js. No page file is written.
    path=VIS/"append.py"
    require(sha256(path.read_bytes()).hexdigest()==APPEND_SHA256,"review modified append.py before loading")
    app=run_path(str(path))
    require(js==app["script"](),"script changed during review")
    receipts={}
    for name in RELEASE:
        old=(FROZEN/(name+".html")).read_bytes().decode("utf8")
        require(digest(old)==RELEASE[name],"wrong frozen release")
        patched=app["apply"](old)
        receipts[name]=verify(name,old,patched,js)
        try:
            app["apply"](patched)
        except ValueError:
            pass
        else:
            raise ValueError("duplicate application accepted")
    return receipts


if __name__=="__main__":
    print(trial((VIS/"history.js").read_text("utf8").strip()))
