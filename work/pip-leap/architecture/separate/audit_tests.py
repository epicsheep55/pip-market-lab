from test_periods import fake,rec,group,item,enc,make
from audit import check,PIN
from itertools import product
from copy import deepcopy

def scenario(i,kind):
    p=fake(i,[1.07,.98,1.004,1.25][i])
    if kind=='open':
        p[0]=dict(state='missing',i=i)
    elif kind=='empty':
        group(p[0])['rows'].pop(0)
        group(p[0])['count']=1
    elif kind=='peer':
        group(p[3])['rows'].pop()
        group(p[3])['count']=1
    elif kind=='late':
        p[2]=dict(state='missing')
    elif kind=='leader':
        group(p[3])['rows'].pop(0)
        group(p[3])['count']=1
    elif kind=='restart':
        p[2]['packet']['started']-=20
    elif kind=='repeat':
        p[3]['packet']['cycle']=3
        for t in p[3]['packet']['teams']:t['rounds']=3
    return rec(p)

def run():
    def test(rows):
        z=dict(records=rows,summary=make(rows),pin=PIN,through=len(rows),sources=[[]for j in rows])
        check(enc(z))
        return z
    modes=['good','open','empty','peer','late','leader','restart','repeat']
    count=0
    bank=[{k:scenario(i,k)for k in modes}for i in range(4)]
    for i in range(4):
        for mode in modes:
            rows=[t['good']for t in bank]
            rows[i]=bank[i][mode]
            for k in range(i+1,5):test(rows[:k]);count+=1
    for pair in product(modes,repeat=2):
        test([bank[i][pair[i%2]]for i in range(4)]);count+=1
    sample=test([t['good']for t in bank])
    def reject(change):
        t=deepcopy(sample)
        change(t)
        try:check(enc(t))
        except ValueError:return
        raise ValueError('accepted change')
    reject(lambda t:t['summary']['results'][0].update(timing='met'))
    reject(lambda t:t['records'][1]['rows'][0]['peers'][1].update(mark=None))
    reject(lambda t:t['records'][2]['rows'][0]['marks'][0].update(at='0'))
    reject(lambda t:t['records'][0]['rows'][0]['choice'].update(yes=9))
    reject(lambda t:t['records'][3]['rows'][0]['marks'][0].update(bid='12345'))
    reject(lambda t:t['summary'].update(floors={'fits':4}))
    print(count,'synthetic sequences, six tamper checks passed')
if __name__=='__main__':run()
