"""Update a reviewed, static report while retaining the prior study exactly."""
from build import *
sys.path.insert(0,str(LAB/'ops'))
import notes
def existing(folder,expected):
    ok(re.fullmatch('[0-9a-f]{64}',expected))
    receipt=get(folder/'SHA256SUMS')
    ok(sha(receipt)==expected)
    data={}
    for line in receipt.decode().splitlines():
        h,name=line.split('  ')
        ok(re.fullmatch('[a-zA-Z0-9._-]+',name) and name not in data)
        blob=get(folder/name)
        ok(sha(blob)==h)
        data[name]=blob
    data['SHA256SUMS']=receipt
    ok(match(folder,data)==expected)
    return data
def update(old,new):
    ok(old!=new)
    original=existing(HERE/('review-'+old[:8]),old)
    changed=existing(HERE/('review-'+new[:8]),new)
    ok(set(original)==set(changed))
    ok(build()==changed)
    diff=[k for k in sorted(original)if original[k]!=changed[k]]
    ok(set(diff)<={'Methods.md','Notes.md','Research.html','SHA256SUMS'} and diff[-1]=='SHA256SUMS')
    ok({p.name for p in OUT.iterdir()}==set(changed))
    for k in original:
        ok(get(OUT/k)in (original[k],changed[k]),'file changed independently '+k)
    applied=[]
    try:
        for k in diff:
            if get(OUT/k)==changed[k]:continue
            notes.put(OUT/k,original[k],changed[k])
            applied.append(k)
        ok(match(OUT,changed)==new)
    except BaseException:
        for k in reversed(applied):
            if get(OUT/k)==changed[k]:notes.put(OUT/k,changed[k],original[k])
        raise
    print('validated',old,'to',new,'changed',diff)
if __name__=='__main__':update(*sys.argv[1:])
