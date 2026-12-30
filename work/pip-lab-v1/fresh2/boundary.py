"""Clock check on every supplied source archive. No interpolation or replacement."""
from history import *
LOCKED='e9ddcbc69cd0a8af02986b067e57aa9521b57e959bd7cfb06538ed44522073ff'
def bounds(digest):
    f=get(ROOT/'Archives.json')
    ok(sha(f)==digest and sha(get(LOCK))==LOCKED)
    data=json.loads(f)
    ok(data['pin']==LOCKED)
    history={};conflicts=[]
    full=boundaries=count=rawoverlap=0
    for entry in data['files']:
        if entry['status']!='verified':continue
        sym=entry['symbol'];m=entry['month']
        name=basename(sym,m)
        raw=get(BASE/name,250000)
        ok(sha(raw)==entry['meta']['sha256'])
        with zipfile.ZipFile(io.BytesIO(raw))as z:
            ok(len(z.infolist())==1 and z.infolist()[0].file_size<350001)
            times=[(int(a[0]),int(a[6])) for a in csv.reader(io.StringIO(z.read(z.infolist()[0]).decode('ascii')))]
        if sym in history:
            prior,finish=history[sym]
            boundaries+=1
            if times[0][0]<=finish:conflicts.append((sym,prior,m,finish-times[0][0]+1))
        history[sym]=(m,times[-1][1])
        rawoverlap+=sum(t[1]>=u[0]for t,u in zip(times,times[1:]))
        count+=len(times)
        full+=1
    result=dict(archive=digest,policy=LOCKED,count=count,files=full,compared=boundaries,across=conflicts,within=rawoverlap)
    print(json.dumps(result,separators=(',',':')))
    write(ROOT/'Boundaries.json',canon(result))
    ok(not conflicts)
if __name__=='__main__':bounds(sys.argv[1])
