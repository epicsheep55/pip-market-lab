"""Continue with independent months. Invalid bar timestamps supply no candle at all.
Integrity, namespace or price anomalies fail immediately. A truncated hour is a gap."""
import archive as a,origins_data as d
import io,zipfile,csv,calendar,json,httpx,sys,time
Q=d.HERE/'quarantine'
def valid(s,m,z,ck):
    try:return a.parse(s,m,z,ck)
    except ValueError as exc:
        if str(exc)!='timestamps':raise
    # The original parser has already checked identity, uncompressed size and checksum.
    y,month=map(int,m.split('-'))
    lo=a.ts(y,month);end=lo+calendar.monthrange(y,month)[1]*86400;u=1000
    name=d.lookup(s,m).stem+'.csv'
    with zipfile.ZipFile(io.BytesIO(z))as arc:
        rows=arc.read(name).decode('ascii').splitlines(keepends=True)
    retained=[];conflicts=[];last=-1
    for line in rows:
        cols=next(csv.reader([line]));a.require(len(cols)==12,'layout')
        start=int(cols[0]);close=int(cols[6])
        a.require(lo*u<=start<end*u and start%(3600*u)==0 and start>last,'start/order')
        last=start
        if close!=start+3600*u-1:
            a.require(start<=close<start+3600*u-1,'not a truncated bar')
            conflicts.append([start,close]);continue
        retained.append(line)
    a.require(conflicts,'unexplained timestamps')
    # An in-memory subset is validated again by the unchanged strict parser.
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED)as zipout:
        zipout.writestr(zipfile.ZipInfo(name,(2026,12,26,0,0,0)),''.join(retained).encode('ascii'))
    v=buf.getvalue();subck=(a.dig(v)+'  '+d.lookup(s,m).name).encode('ascii')
    bars,record=a.parse(s,m,v,subck)
    record['truncated_intervals_ms']=conflicts
    record['sha256']=a.dig(z)
    return bars,record
def raw(s,m,source=None):
    f=d.lookup(s,m)
    if (Q/f.name).exists():f=Q/f.name
    c=f.with_name(f.name+'.CHECKSUM')
    a.require(c.resolve()==c and f.resolve()==f)
    if source is None:a.require(f.exists()and c.exists(),'archive missing')
    if not f.exists()or not c.exists():a.require(f.parent==a.LOCAL,'read-only cache')
    ck=c.read_bytes()if c.exists()else source.get(s,c.name)
    b=f.read_bytes()if f.exists()else source.get(s,f.name)
    try:bars,record=valid(s,m,b,ck)
    except Exception:
        print('stop at',s,m,flush=True);raise
    if record.get('truncated_intervals_ms') and not f.exists():
        f=Q/f.name;c=Q/c.name
    if not f.exists()or not c.exists():
        a.require(f.parent in (Q,a.LOCAL))
        a.write_once(c,ck);a.write_once(f,b)
    return bars,record
def load(pub=None):
    d.names();data={s:{}for s in d.SYMS};meta=[]
    for m in d.DATES:
        for s in d.SYMS:
            bars,rec=raw(s,m,pub)
            data[s].update({b.t:b for b in bars});meta.append(rec)
        if pub is not None and m.endswith(('-01','-04','-07','-10')):print(m,pub.count,flush=True)
    return data,meta
def obtain():
    with httpx.Client(timeout=16,trust_env=False,follow_redirects=False,headers={'User-Agent':'PipResearchArchive/1.0','Accept-Encoding':'identity'})as c:
        data,meta=load(a.Public(c))
        print('archives',len(meta),[sum(m['hours']-m['bars']for m in meta if m['symbol']==s+'USDT')for s in d.SYMS])
        a.write_once(d.HERE/'manifest.json',(json.dumps(meta,indent=2)+'\n').encode())
if __name__=='__main__':
    try:obtain()
    except a.Quit as ex:raise SystemExit(str(ex))
