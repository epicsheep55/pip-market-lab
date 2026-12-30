from data import *
import shutil
def hashes(files):
    return ''.join(f'{sha(v)}  {k}\n'for k,v in sorted(files.items())).encode()
def loadkit():
    # Only the frozen study input files. Instructions and build code are specific to Round 2.
    p=OUT.parent/'Pip-Lab'/'Signals.zip'
    stream=get(p)
    ok(sha(stream)=='10d3f73e6169cba5b34c634fd7be0a7319a6b38aa7a649b22d9e597bf945f907')
    with zipfile.ZipFile(io.BytesIO(stream))as z:
        allow={f'engine/{f}'for f in pr.r.CODE}|{'teams/mood/daily.csv','Study.md','protocol.json'}
        allow|={f'inputs/{g}.{t}'for g in m.PERIODS for t in ('bin','json','jsonl')}
        parts={k:z.read(k)for k in allow}
    for k,v in parts.items():ok(get(LAB/k)==v)
    keep=[*(RUN/k for k in pr.FILES),RUN/'Protocol.json',LAB/'round2/Protocol.json',RAW/'results.json',RAW/'receipt.json']
    keep+=[pr.armfile(RAW,i)for i in range(1,13)]
    parts.update({f.relative_to(LAB).as_posix():get(f)for f in keep})
    parts['verify.py']=get(HERE/'verify.py')
    parts['README.md']=get(HERE/'Replay.md')
    parts['SHA256SUMS']=hashes(parts)
    zbuf=io.BytesIO()
    with zipfile.ZipFile(zbuf,'w')as z:
        for k,v in sorted(parts.items()):
            ok(re.fullmatch(r'[a-zA-Z0-9_./-]+',k)and '..'not in k and not k.startswith('/'))
            z.writestr(zipfile.ZipInfo(k,(2026,12,27,21,52,0)),v,compress_type=zipfile.ZIP_DEFLATED,compresslevel=6)
    return zbuf.getvalue()
def payload(v):
    obj=json.loads(canon(v))
    obj['labels']=list(m.LABELS)+['Long hold excluding ZEC']
    obj['hours']=list(m.HOLD)+[96]
    obj['fees']=list(m.CASES)
    for g,d in obj['outcome'].items():
        for x in d['portfolios']:
            x['best']=max(x['trades'],key=lambda t:t[7],default=None)
            del x['trades']
    return canon(obj).decode().replace('<',r'\u003c')
def html(v):
    html=get(HERE/'Research.html').decode('utf8')
    places={'@CSS@':get(HERE/'style.css').decode().replace('@FONT@',base64.b64encode(get(WEB/'manrope.woff2')).decode()),
            '@SCRIPT@':get(HERE/'choices.js').decode(),'@DATA@':payload(v)}
    for token,body in places.items():
        ok(html.count(token)==1)
        html=html.replace(token,body)
    ok('@FONT@'not in html and '@DATA@'not in html)
    return html.encode('utf8')
def build():
    v,b,info=clips()
    parts=exports(v,b,info)
    parts.update({'Notes.md':get(HERE/'Notes.md'),'Methods.md':get(RUN/'Plan.md').replace(b'[protocol](../round2/Protocol.json)',b'protocol in the [offline replay](Replay.zip) at `round2/Protocol.json`'),
      'Replay.zip':loadkit(),'Research.html':html(v),'manrope-LICENSE.txt':get(WEB/'manrope-LICENSE.txt')})
    parts['SHA256SUMS']=hashes(parts)
    return parts
def match(path,parts):
    ok(path.resolve()==path and path.is_dir() and not path.is_symlink())
    ok({p.name for p in path.iterdir()}==set(parts),'inventory')
    for k,v in parts.items():ok(get(path/k)==v,k)
    return sha(parts['SHA256SUMS'])
def save(path,parts):
    ok(path.parent.resolve()==path.parent and path.resolve()==path and not path.is_symlink())
    if path.exists():return match(path,parts)
    t=Path(tempfile.mkdtemp(prefix='choice-stage-',dir=path.parent))
    for k,v in parts.items():
        ok((t/k).parent==t)
        with (t/k).open('xb') as f:f.write(v)
    match(t,parts)
    ok(not path.exists())
    t.rename(path)
    return match(path,parts)
def main():
    cmd,*arg=sys.argv[1:]
    ok(cmd in ('stage','publish','verify'))
    material=build()
    checksum=sha(material['SHA256SUMS'])
    draft=HERE/('review-'+checksum[:8])
    if cmd!='stage':
        ok(arg==[checksum])
        match(draft,material)
    if cmd=='verify':match(OUT,material)
    else:save(OUT if cmd=='publish'else draft,material)
    print(cmd,checksum,sha(material['Replay.zip']),len(material['Research.html']),len(material['Replay.zip']))
if __name__=='__main__':main()
