"""Synthetic file identity through receipt and archival. No installer or runtime imports."""
from pathlib import Path
from types import SimpleNamespace
import ast,hashlib,os,tempfile,json,runpy

HERE=Path(__file__).resolve().parent

def build():
    text=runpy.run_path(str(HERE/'receipt.py'))
    text['authority']()
    fn={n.name:n for n in ast.parse(text['read']('deploy_files3.py')).body if isinstance(n,ast.FunctionDef)}
    names='check sha blob put record verify ident displace replace_file restore keep apply'.split()
    assert os.name=='nt' and __debug__
    return compile(ast.Module([fn[k] for k in names],type_ignores=[]),'only-synthetic-file-helpers','exec')

def run(code,hook):
    with tempfile.TemporaryDirectory(prefix='local-check-',dir=HERE) as root_name:
        root=Path(root_name).resolve()
        assert root.parent==HERE
        src,stage,back=[root/k for k in ('before','candidate','retained')]
        for k in (src,stage,back):k.mkdir()
        name='only.dat'
        before,after,owner=b'previous',b'candidate',b'owner revision'
        for folder,content in [(src,before),(stage,after),(back,before)]:
            (folder/name).write_bytes(content)
        target,marker=root/'before'/name,root/'installed.json'
        foreign=root/'other.dat'
        digest=lambda b:hashlib.sha256(b).hexdigest()
        h0,h1={name:digest(before)},{name:digest(after)}
        ns=dict(HERE=root,SRC=src,STAGE=stage,BACK=back,old=h0,new=h1,FILES=(name,),
                Path=Path,tempfile=tempfile,os=os,time=SimpleNamespace(sleep=lambda _:None),
                json=json,hashlib=hashlib)
        exec(code,ns)
        ids=[]
        def compete(payload):
            with foreign.open('xb') as f:f.write(payload)
            ids.append(ns['ident'](foreign))
            assert ids[-1]!=ns['ident'](target)
            assert target.parent==src and src.parent==foreign.parent==root
            os.replace(foreign,target)
        keep=ns['keep']
        def archive(items):
            if hook=='archive_same':compete(after)
            if hook=='archive_foreign':compete(owner)
            keep(items)
        ns['keep']=archive
        def confirm():
            if hook=='before_prior':
                compete(before)
                raise RuntimeError('simulated failure before receipt')
            if hook=='before_foreign':
                compete(owner)
                raise RuntimeError('simulated failure before receipt')
            if hook=='marker_conflict':marker.write_bytes(owner)
            ns['record']('installed.json',dict(case='synthetic'))
            if hook=='receipt_fault':raise OSError('synthetic error after receipt')
            if hook=='receipt_prior':compete(before)
            if hook=='receipt_same':compete(after)
            if hook=='receipt_foreign':compete(owner)
        def valid(versions):
            try:ns['verify'](src,versions)
            except RuntimeError:return False
            return True
        try:ns['apply'](confirm)
        except Exception:
            eligible='prior bytes' if valid(h0) and not marker.exists() else 'blocked'
        else:
            assert valid(h1)
            eligible='new bytes'
        if ids:assert len(ids)==1 and ns['ident'](target)==ids[0]
        if hook=='marker_conflict':assert marker.read_bytes()==owner
        assert (back/name).read_bytes()==before
        return dict(source_and_receipt_gate_only=eligible,owner_identity_retained=bool(ids),
                    prior_content=valid(h0),candidate_content=valid(h1),marker=marker.exists())

def verify():
    code=build()
    names=['success','receipt_prior','receipt_same','receipt_foreign','before_prior','before_foreign',
           'marker_conflict','receipt_fault','archive_foreign','archive_same']
    rows={n:run(code,n) for n in names}
    states={k:v['source_and_receipt_gate_only'] for k,v in rows.items()}
    assert {n for n in names if states[n]=='new bytes'}=={'success','archive_same'}
    assert {n for n in names if states[n]=='prior bytes'}=={'before_prior'}
    assert sum(v['owner_identity_retained'] for v in rows.values())==7
    assert states['marker_conflict']==states['receipt_fault']=='blocked'
    return dict(rows=rows,installer_calls=0,actual_restarts=0)

if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
