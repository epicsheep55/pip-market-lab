"""Read three adjacent public tick arrays from the same finalized bank as their pool."""
from hashlib import sha256
import sys
from pathlib import Path
D=Path(__file__).resolve().parent
if not (D/'extract.py').exists():sys.path.insert(0,str(D.parent/'depth'))
import extract as prior
from extract import old,PROGRAM
from multi import require,integer
from interior import BOUND,Q
HEADER=sha256(b'account:TickArrayState').digest()[:8]
TOTAL=10240

def identity(pool,start):
    return old.derive(PROGRAM,b'tick_array',bytes(old.Pubkey.from_string(pool)),
             start.to_bytes(4,'big',signed=True))[0]

def coordinates(pool,tick,spacing):
    integer(tick,-BOUND,BOUND-1)
    width=60*integer(spacing,1,1000)
    start=tick//width*width
    out=[]
    for off in (-width,0,width):
        a=start+off
        require(a//width in range(-512,512)and -BOUND-width<a<=BOUND,'extension required')
        out.append(dict(start=a,address=identity(pool,a)))
    return out

def signed(raw,start,size):
    return int.from_bytes(raw[start:start+size],'little',signed=True)

def read(pool,spacing,start,addr,account,bitmap):
    """Use the pool's built-in bitmap only. Unknown regions never become free movement."""
    width=60*integer(spacing,1,1000)
    integer(start,-BOUND-width+1,BOUND)
    require(addr==identity(pool,start),'tick address')
    offset=start//width+512
    require(start%width==0 and offset in range(1024),'extension required')
    require(type(bitmap)is bytes and len(bitmap)==128,'bitmap format')
    active=(bitmap[offset//8]>>(offset%8))&1
    if account is None:
        require(active==0,'expected tick data missing')
        return []
    raw=old.account(account,PROGRAM,TOTAL)
    require(raw[:8]==HEADER and raw[8:40]==bytes(old.Pubkey.from_string(pool)),'tick identity')
    require(signed(raw,40,4)==start and not any(raw[10133:]),'tick span or extensions')
    rows=[]
    for j in range(60):
        p=44+j*168
        i=signed(raw,p,4)
        expected=start+j*spacing
        net=signed(raw,p+4,16)
        gross=old.number(raw,p+20,16)
        orders=bool(old.number(raw,p+124,8) or old.number(raw,p+132,8))
        require(not any(raw[p+156:p+168]) and old.number(raw,p+140,16)<=Q,'tick layout')
        require(abs(net)<=gross and net>-(1<<127) and (gross+net)%2==0,'inconsistent liquidity')
        if not(gross or orders):
            require(i in (0,expected),'inactive location')
            continue
        require(i==expected and -BOUND<=i<=BOUND,'tick index')
        rows.append(dict(tick=i,gross=gross,net=net,orders=orders))
    require(len(rows)==raw[10124]and bool(rows)==bool(active),'count or bitmap disagreement')
    return rows

def book(pool,state,request,bank):
    s=state['spacing']
    width=60*integer(s,1,1000)
    require(type(request)is list and len(request)==3,'tick request shape')
    center=request[1]['start']
    require(request==coordinates(pool,center,s),'tick neighborhood mismatch')
    low,high=center-width,center+width*2
    require(low<=state['tick']<high,'starting array outside coverage')
    raw=old.account(bank[pool],PROGRAM,1544)
    require(s==old.number(raw,235,2) and signed(raw,269,4)==state['tick'] and
        old.number(raw,253,16)==state['sqrt'] and old.number(raw,237,16)==state['liquidity'],'bank mismatch')
    result=[]
    for query in request:
        addr=query['address']
        require(addr in bank,'unqueried ticks')
        result.extend(read(pool,s,query['start'],addr,bank[addr],raw[904:1032]))
    return dict(label='checked',low=low,high=high,levels=result)
