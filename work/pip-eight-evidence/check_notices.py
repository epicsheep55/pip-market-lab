"""Supplement previously unclassified approval windows with fixed local status types."""
import json,sys
import approval_timing as a
from native import read,write,hashes,ok
EXTRA={
    'Trade checks incomplete. Swaps paused while Pip rechecks the data.':'incomplete',
    'Submission check interrupted. Verify transaction status before trying again.':'uncertain',
    'Receipt check delayed. Rechecking the original transaction. New orders are locked.':'waiting_receipt',
    'Buy blocked. Exit quote failed. Estimated impact above 1%.':'sale',
    'Buy quote outside the 3% limit for the market quote.':'market',
    'Buy blocked. Exit quote outside the 3% limit for the market quote.':'market',
    'Buy blocked. The provider refused the exit quote.':'skipped',
    'Buy blocked. The exit quote expired.':'skipped',
    'Buy blocked. The exit quote could not be verified.':'skipped',
    'Buy skipped. The unsigned trial swap failed.':'skipped',
    'Buy skipped. The unsigned swap could not be verified.':'skipped'
}
SKIPS=frozenset({
    'Buy skipped. A required address list is inactive or unavailable.',
    'Buy skipped. A required token account is missing.',
    'Buy skipped. A token account disappeared.',
    'Buy skipped. A token balance changed.',
    'Buy skipped. Balance updates are out of sync.',
    'Buy skipped. Network fee estimates disagree.',
    'Buy skipped. Pool accounts did not match.',
    'Buy skipped. Pool details could not be verified.',
    'Buy skipped. SOL balance is out of date.',
    'Buy skipped. Solana could not confirm the transaction details.',
    'Buy skipped. Solana data could not be verified.',
    'Buy skipped. Solana data expired.',
    'Buy skipped. Solana provider is behind the required update.',
    'Buy skipped. Solana provider limited requests.',
    'Buy skipped. Solana provider rejected the request.',
    'Buy skipped. Solana provider reported an unhealthy node.',
    'Buy skipped. Solana provider unavailable.',
    'Buy skipped. Solana read failed verification.',
    'Buy skipped. Solana read timed out.',
    'Buy skipped. The SOL balance changed.',
    'Buy skipped. The account deposit changed.',
    'Buy skipped. The check could not be completed.',
    'Buy skipped. The check timed out.',
    'Buy skipped. The data connection failed.',
    'Buy skipped. The route needs unsupported token permissions.',
    'Buy skipped. The transaction is invalid or nearly expired.',
    'Buy skipped. The transaction is too large.',
    'Buy skipped. The trial swap returned unexpected token amounts.',
    'Buy skipped. The trial swap would move unexpected SOL.',
    'Buy skipped. The unsigned swap could not be verified.',
    'Buy skipped. The unsigned trial swap failed.',
    'Buy skipped. Token and wallet data are out of sync.',
    'Buy skipped. Token settings changed.',
    'Buy skipped. Token settings could not be verified.',
    'Buy skipped. Too little SOL would remain for fees.',
    'Buy skipped. Transaction check timed out.',
})
def status_type(message):
    if type(message)is not str:return None
    if message in SKIPS:return 'skipped'
    return EXTRA.get(message)
def link(points,events,extra,last):
    all_events=events+extra
    received={'unclear':0,'none':0,'waiting':0}
    for k in set(a.CODES.values()) | set(EXTRA.values()):received[k]=0
    for t in points:
        hits=[(s,k)for s,k in all_events if t<=s<=min(t+30,last)]
        shared=any(sum(0<=s-x<=30 for x in points)>1 for s,k in hits)
        tag='unclear'if len(hits)>1 or shared else hits[0][1]if hits else 'waiting'if last<t+30 else 'none'
        received[tag]+=1
    ok(sum(received.values())==len(points),'timing')
    return received
def data(j):
    a.report(j)
    old='approval-timing-'+str(j)+'.json'
    v=read(old)
    pts,_=a.eligible(j)
    return pts,v,hashes([old,'check_notices.py'])
def collect(j):
    pts,v,files=data(j);events=[]
    path=a.w.p.STATE/'execution.jsonl'
    if path.exists():
        ok(path.resolve()==path and path.is_file()and path.stat().st_size<=9000000,'unexpected record location')
        for line in path.read_bytes().splitlines(keepends=True):
            if not line.endswith(b'\n'):continue
            r=json.loads(line)
            kind=status_type(r.get('message'))
            if kind and any(t<=r['at']<=min(t+30,v['through']) for t in pts):
                events.append((r['at'],kind))
    print(write(f'more-status-{j}.json',dict(source=files,events=events)),link(pts,v['events'],events,v['through']))
def report(j):
    if j==1:return None
    if j==2:
        s=a.report(j)
        return dict(**s,incomplete=0,uncertain=0,waiting_receipt=0,skipped=0)
    pts,v,files=data(j)
    z=read(f'more-status-{j}.json')
    ok(z['source']==files,'sources')
    return link(pts,v['events'],z['events'],v['through'])
if __name__=='__main__':collect(int(sys.argv[1]))

