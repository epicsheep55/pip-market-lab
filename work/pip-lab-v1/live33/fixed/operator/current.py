"""Compare verified file versions and make offline results reachable early on a phone."""
from pathlib import Path
from hashlib import sha256
import os,sys,runpy
HERE=Path(__file__).resolve().parent
FINAL=HERE.parents[4]/'outputs/Pip-Strategies'
old={'PriceComparison.html':'c0933d4461def4d41d8e2cf3a778a903f57ec5d78e51b81533e2bc15dc892e80',
     'Roadmap.html':'e80c3f20543247f37df4a67b6e66e9d057963ce7fdc468f0f423076280c9a6f5'}
BAR='''<div class="readout" aria-label="30 December price study"><span><b>30 Dec</b> · 5 entry checks · 0 price pairs</span><div><a href="PriceComparison.html">Results ↗</a><a href="EightDollars.html">$8 sizing ↗</a></div></div>'''
STYLE='''.readout{display:flex;flex-wrap:wrap;align-items:center;gap:4px 20px;margin:0 0 23px;padding:11px 16px;border:1px solid #30453f;border-radius:14px;background:#111e21;color:#e1eeef;font-size:14px;line-height:1.5}.readout b{color:#a9c5be;font-weight:600}.readout>div{margin-left:auto;display:flex;flex-wrap:wrap;gap:4px 19px}.readout a{display:inline-block;padding:7px 0;color:#8affe0;font-weight:620;text-decoration:underline;text-underline-offset:4px}.readout a:focus-visible{outline:2px solid #eef5f7}.readout a:hover{color:white}@media(max-width:560px){.readout{padding:12px 14px 6px}.readout>div{margin:0;gap:4px 22px}.readout a{padding:10px 0}}'''
patches={'PriceComparison.html':[('The fifth reason is unknown.','One check had no specific reason on record.')],
         'Roadmap.html':[('</style>',STYLE+'</style>'),('<div class="plan">',BAR+'\n<div class="plan">')]}
def h(body):return sha256(body).hexdigest()
def need(x):
    if not x:raise ValueError('different publication state')
def update(body,key,back=False):
    for before,after in patches[key]:
        a,b=before.encode(),after.encode()
        if back:a,b=b,a
        need(body.count(a)==1)
        body=body.replace(a,b)
    return body
def legacy(body,key):
    if h(body)==old[key]:return body
    raw=update(body,key,True)
    need(h(raw)==old[key])
    return raw
def process():
    outputs={}
    for key in old:
        path=FINAL/key
        raw=path.read_bytes()
        checked=legacy(raw,key)
        target=update(checked,key)
        if sys.argv[1]=='publish' and target!=raw:
            temp=FINAL/('.'+key+'-may.tmp')
            with temp.open('xb') as f:
                f.write(target)
                f.flush()
                os.fsync(f.fileno())
            need(temp.read_bytes()==target and path.read_bytes()==raw)
            os.replace(temp,path)
        need(path.read_bytes()==target and legacy(target,key)==checked)
        outputs[key]=h(target)
    print(outputs)
if __name__=='__main__':process()
