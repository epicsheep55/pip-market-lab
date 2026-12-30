"""Check each lead anchor against the sealed daily record. No price-file access."""
from pathlib import Path
from datetime import UTC, datetime
import json, hashlib, sys

review=Path(__file__).resolve().parent
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def check(ok,message):
    if not ok: raise ValueError(message)

def compare():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
          sys.dont_write_bytecode,'isolated Python 3.12 needed')
    path=review.parent/'Anchors.json'
    own=review/'Days.json'
    check(sha(path)=='931727d3185a92dddec223bbee15aeeb64aeeb11eb1f4c547466ae89c729d909','lead hash')
    check(sha(own)==json.loads((review/'Before.json').read_bytes())['bound']['daily'],'review hash')
    early=json.loads(own.read_bytes())
    lead=json.loads(path.read_bytes())
    rebuilt={}
    counts={}
    for g,name in [('majors','BTCUSDT'),('solana','SOLUSDC')]:
        merged=[]
        for part in ('validation','later'):
            key=g+'|'+part
            rows=early[key]
            counts[key]=dict(days=len(rows),rising=sum(x[-1] is True for x in rows))
            for day,symbol,start,opening,end,last,passed in rows:
                check(day%86400==0 and start==day-604800 and end==day-3600,'times')
                check(name==symbol and passed is not None and passed is (last>opening),'reference')
                if merged: check(day==merged[-1]['day']+86400,'missing date')
                merged.append(dict(day=day,first=start,last=end,open=opening,close=last,rise=passed,missing=0))
        check(len(merged)==365,'365-day inventory')
        rebuilt[g]={'reference':name,'days':merged}
    check(json.dumps(rebuilt,sort_keys=True)==json.dumps(lead,sort_keys=True),'anchor fields')
    result=dict(driver=sha(Path(__file__)),lead=sha(path),independent=sha(own),agreement=sha(review/'Agreement.json'),
                counts=counts,dates=730,missing=0)
    dest=review/'Daily-check.json'
    if not dest.exists():
        with dest.open('x',encoding='ascii',newline='\n') as out:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),bound=result),out,sort_keys=True,indent=2)
            out.write('\n')
    check(json.loads(dest.read_bytes())['bound']==result,'receipt')
    print(sha(dest),counts)
if __name__=='__main__':
    compare()
