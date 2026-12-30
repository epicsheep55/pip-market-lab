"""Independent attribution counterexample. No data inputs beyond this control's frozen receipts."""
from pathlib import Path
import json,sys,hashlib,itertools

HOME=Path(__file__).resolve().parent
HASHES={'RolePlan.md':'3799db3e50bf32ea469543ca9202c815060101ce9985889e32f7a6607492b066',
        'Matrix.json':'22f996fc004c4bbfed72d4b7e28eab16876e7f3e5cde31f46d2b75d554bb12d3'}

def check(ok):
    if not ok: raise ValueError('attribution check')

def examine(end):
    start,fee,cap,target=24,1,12,3
    # Tuple order is attributable setup, other outflows, incoming credits.
    cases={(t,u,c) for t,u,c in itertools.product(range(cap+1),repeat=3)
           if t+u<=cap and start-fee-t-u+c==end}
    # Distinct inversion. Outbound sum must be q plus the incoming amount.
    q=start-fee-end
    inferred={(t,o-t,o-q) for o in range(q,cap+1) for t in range(o+1)}
    check(cases==inferred)
    check(len(cases)==(cap-q+1)*(q+cap+2)//2)
    known_setup={(u,c) for t,u,c in cases if t==target}
    known_out={(t,u,c) for t,u,c in cases if t+u==5}
    check(len(known_out)==6 and len(known_setup)==cap-q+1)
    check({u-c for u,c in known_setup}=={q-target})
    check(len({(t+u,c) for t,u,c in cases})==cap-q+1)
    for t,u,c in cases:
        out=t+u
        check(q==t+u-c)
        check((out-t,out-q)==(u,c))
        check((q+c-t,q+c)==(u,out))
        check(20+t+u-c==20+q)
    check((target,q-target,0) in cases and (target,q-target+2,2) in cases)
    check((0,q,0) in cases and (q,0,0) in cases)
    return dict(ending=end,nonfee_net=q,possible_allocations=len(cases),
        distinct_gross_pairs=len({(t+u,c) for t,u,c in cases}),other_net_if_setup_is_three=q-target,
        alternatives_if_setup_is_three=len(known_setup),alternatives_if_gross_out_is_five=len(known_out),
        alternatives_if_both_known=len([1 for t,u,c in known_out if t==target]),
        witness_order=['setup','other_out','incoming'],
        witnesses=[[0,q,0],[q,0,0],[target,q-target+2,2],[target,q-target,0]])

def run():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    for file,expected in HASHES.items():check(hashlib.sha256((HOME/file).read_bytes()).hexdigest()==expected)
    return dict(synthetic_only=True,sources=HASHES,code=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                matched=examine(20),additional_net_debit=examine(18))

if __name__=='__main__':
    check(sys.argv[1:] in (['record'],['verify']))
    data=run()
    packet=(json.dumps(data,sort_keys=True,indent=2)+'\n').encode()
    p=HOME/'Roles.json'
    if sys.argv[1:] == ['record']:
        with p.open('xb') as f:f.write(packet)
    check(p.read_bytes()==packet)
    print(hashlib.sha256(packet).hexdigest())

