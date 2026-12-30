"""Supplemental closed candles for the three earlier scanner approvals only.

No new requests. The minute and five-minute files were collected independently
for the pre-existing simulation. Never substitute for a missing live tick.
"""
from market_snapshot import ROOT, sha, require, read_previous, TOKEN_2022
from night_watch import RULE
import time, math, json

CYCLES={3443:'SOLC',3454:'JOB',3488:'JOB'}
def same(a,obj):
    # Those three ballots verified this specific token program.
    return (a['token']==sha(obj['mint']) and
            a['pool']==sha([obj['mint'],obj['pair'],obj['quote'],obj['venue'],TOKEN_2022]))
def check(obj,receipt):
    fetched=obj['fetched_at']
    step=obj['interval']
    require(step in (1,5) and receipt['status']=='ok' and receipt['step']==step
            and receipt['pair']==obj['pair'] and receipt['bars']==len(obj['bars'])
            and receipt['cutoff']<=fetched<=receipt['time']<=time.time()+3,'Archive labels')
    last=0
    for row in obj['bars']:
        require(len(row)==6 and all(type(v)in(int,float) and math.isfinite(v) and v>0 for v in row),
                'Invalid closed bar')
        t,o,h,l,c,v=row
        require(int(t)==t and t%(60*step)==0 and t>last and t+60*step<=receipt['cutoff']
                and l<=min(o,c)<=max(o,c)<=h,'Candle time or range')
        last=t
def after(a,minutes,obj):
    if not same(a,obj):return None
    require(0<=a['t']-a['stamp']<=90 and 0<a['price']<math.inf,'Bad anchor')
    width=60*obj['interval']
    require(width in (60,300),'Unexpected resolution')
    end=width*math.ceil((a['t']+minutes*60)/width)
    matches=[b for b in obj['bars'] if b[0]+width==end]
    if not matches:return None
    require(len(matches)==1 and minutes*60<=end-a['t']<minutes*60+width and matches[0][0]>a['t'],
            'Wrong interval')
    return end,100*(matches[0][4]/a['price']-1)

def report(step=5):
    require(step in (1,5),'Unsupported resolution')
    raw=read_previous()[:RULE['baseline_len']]
    require(sha(raw)==RULE['baseline'],'Sealed market records changed')
    first=[a for a in raw if a['approved']]
    require({a['cycle']:a['symbol']for a in first}==CYCLES,'Unexpected approval history')
    receipts=[json.loads(x) for x in (ROOT/'delayed-history.jsonl').read_bytes().splitlines() if x]
    by={}
    locations=[(tag,ROOT/'fixed'/tag) for tag in ('fixed-2','fixed-3','fixed')] if step==5 else [('primary-2',ROOT/'labels'/'2')]
    for tag,folder in locations:
        for f in folder.glob(f'*-{step}.json'):
            require(f.resolve()==f,'Unexpected source location')
            obj=json.loads(f.read_bytes())
            anchors=[a for a in first if same(a,obj)]
            if not anchors:continue
            proofs=[x for x in receipts if x['pair']==obj['pair'] and x['tag']==tag
                and x['status']=='ok' and x['step']==step and x['time']>=obj['fetched_at']]
            require(proofs,'Unknown candle source')
            check(obj,proofs[0])
            for a in anchors:
                for m in (15,60):
                    r=after(a,m,obj)
                    if r is not None:
                        # First available observed close wins. Flag a later revision.
                        previous=by.setdefault((a['cycle'],m),[r,False])
                        if abs(previous[0][1]-r[1])>.01:previous[1]=True
    return [(a,m,*by.get((a['cycle'],m),[None,False]))for a in first for m in (15,60)]
