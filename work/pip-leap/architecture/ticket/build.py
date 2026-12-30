"""Stage a self-contained offline sizing report with no private account information."""
import io,sys,zipfile,tempfile,time,subprocess
from storage_proof import *
from summary import summary,TICKET,FIRST
ROOT=BASE.parents[3]/'outputs/Pip-Leap/Sizing'
def manifest(items):
    return ''.join(sha(raw)+'  '+name+'\n'for name,raw in sorted(items.items())).encode()
def pack(items):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w')as z:
        for k,b in sorted(items.items()):
            need(Path(k).name==k and not k.startswith('.'),'filename')
            info=zipfile.ZipInfo(k,date_time=(2026,12,27,0,0,0))
            info.create_system=3;info.external_attr=0o100644<<16
            z.writestr(info,b,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    return out.getvalue()
def verify_archive(data):
    with tempfile.TemporaryDirectory(prefix='size-audit-')as root:
        folder=Path(root).resolve()
        with zipfile.ZipFile(io.BytesIO(data),'r')as z:
            need(len(z.namelist())==len(set(z.namelist()))<30 and z.testzip()is None,'archive')
            for entry in z.infolist():
                name=entry.filename
                need(Path(name).name==name and not name.startswith('.')and entry.file_size<1000000,'entry')
                with (folder/name).open('xb')as f:f.write(z.read(entry))
        r=subprocess.run([sys.executable,'-B','-X','utf8','verify_offline.py'],cwd=folder,
               text=True,encoding='utf-8',capture_output=True,timeout=25)
        need(r.returncode==0 and 'Verified'in r.stdout,'offline verification '+r.stderr[:310])
        return r.stdout.splitlines()[0]
def content(tag,fixture=False):
    need(tag in ('a','b')and (not fixture or tag=='a'),'block')
    info=summary(tag);doc=canonical(info)
    if not fixture:
        check=info['profiles']['source']
        need(time.time()>=END or check==['ok','ok'],'wait until storage window closes')
    names=['summary.py','test_fit.py','test_storage.py','verify_offline.py',
       'Ticket.json','Storage.json','ticket-a.json','Plan.md','Fit.md','fit.py','boundary.py','storage_proof.py']
    if tag=='b':names.append('ticket-b.json')
    for size in SIZES:
        for f in files(size):
            if f.exists():names.append(f.name)
    kit={fn:bytesof(BASE/fn)for fn in names}|{'Size.json':doc}
    kit['SHA256SUMS.txt']=manifest(kit)
    kit_bytes=pack(kit)
    page=bytesof(BASE/'size.html').decode()
    for k,v in [('__CSS__',bytesof(BASE/'size.css').decode()),('__JS__',bytesof(BASE/'size.js').decode()),
              ('__DATA__',doc.decode().replace('<','\\u003c'))]:
        need(page.count(k)==1,'template');page=page.replace(k,v)
    guide=('Pip order sizes\n===============\n\nOpen Size.html locally. It displays the limits of an example portfolio. '
            'It cannot connect a wallet, fetch prices or change votes.\n\n'
            'Unpack Size-kit.zip into a new folder. In that folder run python -B verify_offline.py '
            'using Python 3.11 or later. It needs no installed packages. It checks the included file digests, '
            'aggregate review counts, storage receipts and all 42 sizing scenarios in two implementations. '
            'It also runs 15 protocol and arithmetic tests. The raw scanner records and private wallet data are omitted. '
            'Hashes help detect changes and do not authenticate the original network provider. Separate studies keep '
            'their original observation rules. No missing price or earlier network reading is filled by this report.\n')
    bundle={'Size.json':doc,'Size.html':page.encode(),'Size-kit.zip':kit_bytes,'Readme.txt':guide.encode()}
    bundle['SHA256SUMS.txt']=manifest(bundle)
    return bundle
def emit(where,items):
    need(where.resolve()==where,'destination')
    where.mkdir(exist_ok=True,parents=True)
    for key,data in items.items():
        path=where/key
        if path.exists():need(bytesof(path)==data,'output collision '+key)
        else:
            with path.open('xb')as f:f.write(data)
def check(where,items):
    need(where.resolve()==where and set(p.name for p in where.iterdir())==set(items),'inventory')
    need(all(bytesof(where/k)==v for k,v in items.items()),'files differ')
def main(tag,action):
    need(action in ('dry','stage','publish','verify'),'operation')
    sub='Fixture'if action=='dry'else('First'if tag=='a'else 'Both')
    data=content(tag,action=='dry')
    if action in ('dry','stage'):emit(BASE/sub,data)
    check(BASE/sub,data)
    if action=='publish':emit(ROOT/sub,data)
    if action in ('publish','verify'):check(ROOT/sub,data)
    print(action,sub,sha(data['Size.json']),sha(data['Size-kit.zip']),verify_archive(data['Size-kit.zip']))
if __name__=='__main__':main(*sys.argv[1:])
