"""Only in-memory public labels. Never read a session, account, activity or user file."""
import ast,json,sys,runpy
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
H=Path(__file__).resolve().parent
def must(ok):
    if not ok:raise ValueError('label control failed')
def check():
    must(sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    folder=H/'scratch'
    m=(H/'Trial.json').read_bytes()
    must(sha256(m).hexdigest()=='abbc61277197e697d1ed907f42e4da63889f4f6f4d66ae4f98f0802aa0b8b37f')
    names=json.loads(m)
    for k in ('dashboard/execution_notes.py','live/provider_notice.py','live/session.py'):
        must(sha256((folder/k).read_bytes()).hexdigest()==names[k])
    sys.path.insert(0,str(folder))
    from dashboard import execution_notes as e
    must(Path(e.__file__)==folder/'dashboard/execution_notes.py')
    msgs=ast.literal_eval('{'+(H/'phrases.inc').read_text(encoding='utf8')+'}')
    rec=0;bad=0
    for key,text in msgs.items():
        full='Buy skipped. '+text+'.'
        token=('z'*64,1)
        row=dict(at=400,message=full,pending=False,armed=False,blocked_ballot=token[0],blocked_cycle=token[1])
        def eval_rows(rows):
            lines=b''.join((json.dumps(x,allow_nan=False)+'\n').encode()for x in rows)
            with patch.object(e,'_tail',return_value=lines):
                return e.last_block(Path('no-state'),401),e.linked_blocks(Path('no-state'),401)
        last,index=eval_rows([row])
        must(last==index[token] and last['title']==text and 'z'*16 not in str(last))
        must(sorted(last)==['at','category','detail','title'])
        rec+=1
        for extra in [dict(message=full+'?'),dict(message=full[:-1]),dict(message=full.lower()),
                      dict(message=full+' sample info'),dict(pending=True),dict(armed=True),
                      dict(message=full.replace('Buy skipped','Exit delayed')),
                      dict(message='an unrelated message.'),dict(at=402),dict(at=-90000),
                      dict(message=full.replace('SOL','asset')),dict(message=full.replace(' ','  ',1))]:
            a,b=eval_rows([dict(row,**extra)])
            must(a is None and b.get(token)is None);bad+=1
        must(eval_rows([row,row])[1][token]is None);bad+=1
        must(eval_rows([{**row,'blocked_ballot':None}])[1]=={});bad+=1
    must(rec==4 and bad==56)
    return dict(known=rec,unsafe_or_ambiguous_rejected=bad,network_reads=0,runtime_reads=0,
        script=sha256(Path(__file__).read_bytes()).hexdigest(),source=sha256(m).hexdigest())
if __name__=='__main__':
    obj=check()
    doc=(json.dumps(obj,indent=2,sort_keys=True)+'\n').encode()
    f=H/'Display.json'
    if not f.exists():
        with f.open('xb')as w:w.write(doc)
    must(f.read_bytes()==doc)
    print(obj)
