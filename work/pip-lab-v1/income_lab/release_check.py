"""Bind the independently checked page to its released copy and the two screen sweeps."""
from pathlib import Path
import sys, hashlib, json, re
p=Path(__file__).resolve().parent
base=p.parent.parent.parent
sources=p.parent/'teams/income_math'
review='b24ad73ff6c075b9afe894517152d930d941bcd4c3d4a5f41f9b3ba38b5d55e7'
public='372e487752b3726d75c8d2bb61e3d7c26b9e7d856760afc500c96d12f40e8564'
def check(t):
    if not t:raise ValueError('release check')
manifest={}
def read(f,expected=None):
    key=f.relative_to(base).as_posix()
    b=f.read_bytes()
    h=hashlib.sha256(b).hexdigest()
    if expected:check(h==expected)
    manifest[key]=h
    return b
def page(f,h):
    b=read(f,h)
    links=[]
    def normalize(m):
        d=(f.parent/m[1].decode()).resolve()
        check(d.is_file() and d.is_relative_to(base))
        read(d);links.append(d)
        return b'href="relative"'
    v=re.sub(b'href="([^"]+)"',normalize,b)
    check(len(links)==14)
    return v,links
def sweep(f,h):
    v=json.loads(read(p/f/'Check.json'))
    check(v['stamp']==h and not v['errors'])
    a=v['checks']
    check(len(a)==len({tuple(t) for t in a})==240 and len(set(t[0] for t in a))==20)
    return a
def main():
    check(sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12))
    check(page(p/'Plan-b24ad73ff6c0.html',review)==page(base/'outputs/Pip-Strategies/Income.html',public))
    check(sweep('LayoutE',review)==sweep('Released',public))
    read(sources/'Final.md','377462d392c55a97dda6d28c1a53fdca772e324cb255470c093604513bcd00ce')
    read(sources/'Review-b24ad73ff6c0-7c6102b1.json','d9f7f11e65ca7d3145d8f412a6d4663fff390f59e2d9b782aa93a7622d36e0c9')
    read(sources/'Scale-b24ad73ff6c0-b0fb3bd8.json','3a6a2454e50a17f66342f60a3a6e1464b8d3e9861407edbac122c3454b807c18')
    inputs=json.loads(read(p/'Inputs-b24ad73ff6c0.json'))
    check(inputs['stage']==review)
    for k,h in inputs['inputs'].items():read(p.parent/k,h)
    read(p/'render.cjs')
    read(Path(__file__).resolve())
    f=p/'Release.json'
    b=(json.dumps({'files':manifest,'review':review,'output':public,'links':14,'screen_checks_each':240},indent=2,sort_keys=True)+'\n').encode()
    if not f.exists():
        with f.open('xb')as t:t.write(b)
    check(b==f.read_bytes())
    print('release',hashlib.sha256(b).hexdigest(),len(manifest))
if __name__=='__main__':main()
