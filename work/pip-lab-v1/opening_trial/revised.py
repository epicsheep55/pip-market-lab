"""Calculate the same plan with a narrowly scoped unsupported-row classification."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import replay as base
from projection import ck,sha,encode,record
ROOT=base.HERE
OLD='e5c364f765dd11080314c1f65f95759ace841180a4a663a376f1039464b8ce3b'
AUDIT='3f176cf050f5735b91fa009426fa110396e34a5aecae3f567672b00c490c7e2a'
OLD_INTERPRET=base.prior.interpret
def exception(t,d):
    try:return OLD_INTERPRET(t,d)
    except ValueError as exc:
        if str(exc)!='refinement':raise
    q=base.prior.past.decomposition(t,d)
    b=d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps
    z,ex=base.m.pay(d.quote_amount_exact,b)
    ck(t.multi_hop is True and q['tag']=='exact_in'and q['off']==0)
    ck(ex==(d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback)and z+1==q['gross'])
    x,y,v=q['post']
    return dict(tag='formula',prior=(d.r1_exact,d.r2_exact+d.r3_exact),post=(x,y+v),physical=d.r2_exact,
                rates=b,tx=(t.slot,t.idx))
def design():
    ck(sha(encode(base.design()))==OLD==sha((ROOT/'Design.json').read_bytes()))
    ck(sha((ROOT/'Failure.json').read_bytes())==AUDIT)
    return dict(original=OLD,audit=AUDIT,correction={name:sha((ROOT/name).read_bytes())for name in
         ['exception.py','revised.py','Clarification.md','test_revision.py']})
def evaluate():
    # Only this process imports the new classifier. Restore it even on a failed evaluation.
    ck(base.prior.interpret is OLD_INTERPRET)
    base.prior.interpret=exception
    try:results=base.score()
    finally:base.prior.interpret=OLD_INTERPRET
    audit=base.json.loads((ROOT/'Failure.json').read_bytes())
    ck(results['events']==audit['events'])
    a=audit['labels']
    ck(results['filters']['kept']==a.pop('kept'))
    ck(results['summary']['all_labels']==a)
    return results
def main(args):
    ck(__debug__ and sys.version_info[:2]==(3,12))
    if args==['design']:
        ck(not(ROOT/'Replay-2.json').exists()and not(ROOT/'Replay.json').exists())
        return print(record(ROOT/'Design-2.json',encode(design())))
    ck(len(args)==2 and args[0]in('score','verify'))
    seal=encode(design())
    ck(sha(seal)==args[1]and seal==(ROOT/'Design-2.json').read_bytes())
    result=evaluate()
    ck(seal==encode(design()))
    f=ROOT/'Replay-2.json';b=encode(dict(seal=args[1],results=result))
    if args[0]=='score':print(record(f,b))
    else:
        ck(b==f.read_bytes())
        print('confirmed',sha(b))
    print(result['prices'],result['summary'])
    for s in result['scenarios']:
        if s['case']=='standard' and s['accounts']=='target_bridge':
            print(s['input'],s['single'],s['coverage']['outcomes'],s['coverage']['spendable'])
if __name__=='__main__':main(sys.argv[1:])
