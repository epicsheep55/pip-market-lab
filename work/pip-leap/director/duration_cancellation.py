"""Constructed sensitivity check. No file reads or observed inputs."""
from fractions import Fraction as F

def compare(unknown=None, change=None):
    bids={j:F(100) for j in range(19,61)}
    bids.update({30:unknown,32:F(101),41:F(101),51:F(201,2)})
    sums=[F(0),F(0)]
    missing=[]
    for i in range(19,50):
        early,mid,late=map(bids.get,(i,i+2,i+11))
        if None in (early,mid,late):
            missing.append(i)
            continue
        ask=F(104 if i==change else 102)
        for k,bid in enumerate((mid,late)):
            sums[k] += F(499,5)*(bid-early)/ask
    return missing,tuple(v/(31-len(missing)) for v in sums)

def verify():
    missing,cases=compare()
    assert missing==[19,28,30] and cases==(F(-499,28560),)*2
    for hypothetical in (F(88),F(100),F(101),F(113)):
        missing,ideal=compare(hypothetical)
        assert not missing and ideal==(F(499,31620),)*2
    for i,changes in ((19,(False,True)),(28,(True,False)),(30,(True,True)),(41,(False,False))):
        x,y=(compare(v,i)[1] for v in (100,110))
        assert tuple(a!=b for a,b in zip(x,y))==changes
    print("Illustration only, percentage points",cases,ideal)
if __name__=="__main__":
    verify()
