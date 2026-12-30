"""Synthetic archive-only checks for format and admissible bounds. Network is disabled."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import checked as c
def forbidden(*a,**kw):raise AssertionError('network')
c.http.client.HTTPSConnection=forbidden
s,m='TAOUSDT','2026-08'
name=c.label(s,m)
start=c.calendar.timegm((2026,8,1,0,0,0))
def row(i):return [str((start+3600*i)*1000000),'2','3','1.1','2.2','80',str((start+3600*(i+1))*1000000-1),'170','3','70','150','0']
def zip_entries(items,n=None,twice=False):
    z=c.io.BytesIO()
    with c.zipfile.ZipFile(z,'w',compression=c.zipfile.ZIP_DEFLATED)as f:
        f.writestr(n or name[:-4]+'.csv',''.join(','.join(r)+'\n'for r in items))
        if twice:f.writestr('unexpected.csv','0')
    b=z.getvalue()
    return b,(c.sha(b)+'  '+name+'\n').encode()
def reject(*a):
    try:c.rows(s,m,*a)
    except Exception:return
    raise AssertionError('accepted tainted entry')
def main():
    v=zip_entries([row(i) for i in range(744)])
    r=c.rows(s,m,*v)
    assert r['bars']==r['hours']==744 and not r['inactive'] and not r['missing']
    assert c.rows(s,m,*zip_entries([row(0),row(2)]))['missing']==742
    x=row(1);x[8]='0'
    assert c.rows(s,m,*zip_entries([x]))['inactive']==1
    inputs=[zip_entries([row(1),row(1)]),zip_entries([row(1),row(0)]),zip_entries([row(744)]),zip_entries([row(-1)]),
     zip_entries([row(0)],'x.csv'),zip_entries([row(0)],twice=True),zip_entries([row(0)][0:1],n='../x'),
     (v[0],b'0'*64+b'  '+name.encode()),(v[0],v[1].replace(b'TAO',b'ZEC')),(b'0'*250001,v[1]),
     (v[0],b'0'*257),zip_entries([row(0)[1:]])]
    for i,value in ((0,'1'),(0,str(start*1000000+1)),(1,'0'),(2,'0.5'),(3,'9'),(4,'8'),(5,'-1'),
                    (6,'4'),(7,'500'),(8,'0.5'),(9,'81'),(10,'171'),(10,'1'),(10,'115'),(9,'79'),(3,'NaN'),(9,'Inf'),(9,'0e5')):
        a=row(0);a[i]=value;inputs.append(zip_entries([a]))
    dust=row(0);dust[9]='0';dust[10]='0.00000001'
    assert c.rows(s,m,*zip_entries([dust]))['bars']==1
    for args in inputs:reject(*args)
    try:c.Reader().pull('BTCUSDT','2026-09',False)
    except ValueError:pass
    else:raise AssertionError('scope')
    print('passed',len(inputs),'invalid files, complete, hole, inactive and scope checks')
if __name__=='__main__':main()
