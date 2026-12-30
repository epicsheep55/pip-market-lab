"""PIP-117. Turn the fixed retrospective brief into an offline page."""
from pathlib import Path
import sys,hashlib,json,base64,re
here=Path(__file__).resolve().parent
lab=here.parent
root=lab.parents[1]
dest=root/'outputs/Pip-Day'
name='Brief-28.html'
def sha(b):return hashlib.sha256(b).hexdigest()
def safe(f):
    if f!=f.resolve()or not f.is_relative_to(root):raise ValueError()
    return f
def check(f,h):
    v=safe(f).read_bytes()
    if sha(v)!=h:raise ValueError(f.name)
    return v
def put(p,b):
    safe(p)
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    assert p.read_bytes()==b
def page():
    proof=json.loads(check(here/'Counts.json','3d5b6954cf2d8cd94aebef478c04e3c43458aeaa2f125e6e7037f2dfb9a9f35d'))
    brief=json.loads(check(lab/'teams/brief_review/Proof.json','cb88db536d9295b0fc14c87e2d22c76c7f6826f4150407327d09fc6c574a6427'))
    z=proof['after_switch'];q=proof['screen'];counts=z['linked']['all'];model=brief['economic_bounds']
    assert [z[k]for k in ('reviews','unique_pools','risk','tens','approvals','approval_pools','approval_mints','reverse_below','all_10','usable')]==[3924,125,43,11,10,2,2,10,10,10]
    assert counts['old']==2 and counts['sol']==8 and z['linked']['first']['sol']==2 and proof['excluded_reference_rows']==9
    assert z['start']<=q['start']<q['end']<=z['end']
    assert q['approvals']==brief['screen_totals']['approvals']==9 and q['reviews']==brief['screen_totals']['rows']==3594
    assert q['approval_size_micro']=={k[1:]:v for k,v in brief['approvals']['plans'].items()}
    assert [model['s60_w170_n'+key]['proposed'] for key in ('1_t0','1_t90','2_t90')]==[5,1,0]
    assert model['s60_w170_n2_t90']['min_micro_usd']==931600 and model['s60_w170_n2_t90']['cap_micro_usd']==692009
    g=brief['history']
    assert g['full']==g['full_losses']==40 and g['channel']['sales']==83 and g['channel']['cash_micro_usd']==6346504 and g['hold']['cash_micro_usd']==6159014
    font=check(lab.parent/'pip-marks/dashboard/web/manrope.woff2','8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e')
    check(dest/'manrope-LICENSE.txt','638bcd49dc65d44e9b7c427147ace7929dce7f1b51ea36c841c00c1fd500df21')
    body=check(here/'reviewed.html','048a440f1eb26a12220013064064bee887e476bd9325d286fa49027679826bd4')
    assert b'<script'not in body and body.count(b'@@FONT@@')==1
    links=re.findall(r'href="([^"]+)"',body.decode())
    assert len(links)==5
    for link in links:
        assert ':'not in link and (dest/link).resolve().is_relative_to(root) and (dest/link).is_file()
    return body.replace(b'@@FONT@@',base64.b64encode(font))
def main():
    assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__
    key=sys.argv[1];assert key in ('stage','publish','check')
    b=page();h=sha(b)
    if key=='stage':put(here/'preview'/name,b)
    else:
        assert sys.argv[2:]==[h]
        check(here/'preview'/name,h)
        ok=json.loads(safe(here/'Display-stage.json').read_bytes())
        assert ok['page']==h and ok['requests']==0 and ok['widths']>=12
        if key=='publish':put(dest/name,b)
        check(dest/name,h)
    print(key,h,len(b))
if __name__=='__main__':main()
