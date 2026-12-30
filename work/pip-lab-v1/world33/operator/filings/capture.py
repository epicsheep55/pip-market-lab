"""Snapshot four specific published fund disclosures for offline, personal research."""
import http.client,hashlib,json,time,datetime,os,sys,ssl
from pathlib import Path
import xml.etree.ElementTree as ET
HOST='www.sec.gov'
FILES={
 'EIS': ('930667','000100472626010102','S000021462','2026-08-31',128693),
 'ISRA': ('1137360','000141036826125187','S000041167','2026-09-30',79060),
 'VT': ('857489','000085748926000275','S000022482','2026-07-31',9274777),
 'ACWI': ('1100663','000100472626008801','S000021461','2026-07-31',2234299)}
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def ident(blob,series,date,size):
    if len(blob)>size+262144 or len(blob)<size//2 or b'<!' + b'DOCTYPE' in blob.upper() or b'<!ENTITY' in blob.upper():
        raise ValueError('invalid disclosure')
    root=ET.fromstring(blob)
    if root.findtext('.//{*}seriesId')!=series or root.findtext('.//{*}repPdDate')!=date or root.findtext('.//{*}submissionType')!='NPORT-P':
        raise ValueError('wrong filing')
    return root
def capture(dst):
    dst.mkdir(exist_ok=False)
    for index,(code,(cik,doc,series,asof,size)) in enumerate(FILES.items()):
        if index:time.sleep(1.6)
        path='/Archives/edgar/data/'+cik+'/'+doc+'/primary_doc.xml'
        conn=http.client.HTTPSConnection(HOST,port=443,timeout=40,context=ssl.create_default_context())
        note=dict(source='https://'+HOST+path,requested=utc(),series=series,report_date=asof,issuer=code)
        try:
            conn.request("GET",path,headers={"User-Agent":"Pip-Research/1.0 (automated noncommercial review of four public Form N-PORT filings)",
                "Accept":"application/xml, text/xml","Accept-Encoding":"identity","Connection":"close"})
            r=conn.getresponse()
            note.update(status=r.status,format=r.getheader('Content-Type',''))
            if r.status==200 and r.getheader('Content-Encoding','identity')=='identity':
                b=r.read(size+262145)
                note.update(bytes=len(b),digest=hashlib.sha256(b).hexdigest())
                doc=ident(b,series,asof,size)
                note.update(positions=len(doc.findall('.//{*}invstOrSec')))
                # Save the public file only after identifying the expected fund and period.
                with (dst/(code+'.xml')).open('xb')as f:f.write(b)
        except Exception as exc:note['error']=type(exc).__name__
        finally:
            conn.close()
            note['received']=utc()
            with (dst/(code+'.json')).open('x',encoding='utf8')as out:json.dump(note,out,sort_keys=True,indent=1)
        print(code,note.get('status'),note.get('bytes'),note.get('positions'),note.get('error'),flush=True)
        if note.get('status') in (401,403,407,429,451,503) or 'error'in note:break
if __name__=='__main__':
    if sys.argv[1:]!=['public-documents'] or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):raise SystemExit(2)
    capture(Path(__file__).resolve().parent/'first')
