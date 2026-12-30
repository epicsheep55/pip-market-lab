"""Read completed saved-public periods only. Keep the originals and prefix evidence intact."""
from capture import *
FOLDER=HERE/'measured'
def prior(i,j,pin,w,c):
    p=file(i,j)
    need(time.time()>allowed(i,j)[1],'not closed')
    if not p.exists():
        return dict(state='missing',cause='no_receipt'),None
    data=raw(p)
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:
        full=f.read(5*1024*1024+1)
    need(len(full)<=5*1024*1024)
    obj=c.uns(full)
    need(enc(obj)==full and obj['seal']==pin and obj['i']==i and obj['j']==j)
    if obj['state']=='ready':
        validate(obj,i,j,time.time(),pin,w,c)
    else:
        need(obj['state']=='missing' and type(obj['cause']) is str and len(obj['cause'])<=50 and 'packet'not in obj)
    return obj,sha(data)
def decide(n,pin):
    need(1<=n<=4 and time.time()>=allowed(n-1,3)[1]+8,'period incomplete')
    w,c=locked(pin)
    FOLDER.mkdir(exist_ok=True)
    need(FOLDER.resolve()==FOLDER and not FOLDER.is_symlink())
    allrows=[];hashes=[];path=[]
    for i in range(n):
        packets=[];receipts=[]
        for j in range(4):
            item,digest=prior(i,j,pin,w,c)
            packets.append(item)
            receipts.append(dict(state=item['state'],reason=item.get('cause'),digest=digest))
        rec=as_record(c,i,packets)
        allrows.append(rec)
        hashes.append(receipts)
        name=FOLDER/f'Period-{i+1}.json'
        out=dict(pin=pin,through=i+1,sources=hashes,records=allrows,summary=make(allrows),previous=path)
        b=enc(out)
        if i+1==n and not name.exists():
            put(name,b)
        need(raw(name)==b,'prior release changed')
        path.append(sha(b))
    print('through',n,'digest',path[-1])
    print(out['summary']['statuses'],out['summary']['floors'])
    print([(z['bps'],z['timing'],z['ranking'],{k:round(float(Q(v)),6) if v else None for k,v in z['mean'].items()})for z in out['summary']['results']])
    return out
if __name__=='__main__':
    decide(int(sys.argv[1]),sys.argv[2])
