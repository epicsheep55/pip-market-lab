"""Preserve chronological handoff, resolving each original link from the archive."""
from pathlib import Path
from urllib.parse import urlsplit, unquote
import hashlib, re, json, sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
OLD=ROOT/"RESUME.md"
SAVED=HERE/'History-098.md'
CODE='8451c99f0b5873d6d8f35a3a86e8241d6128aeb850e97ccc18e535f2017ffc7a'
H=lambda b:hashlib.sha256(b).hexdigest()
PREFIX="../../../../"
BANNER="""# Working history through receipt 98

Archived on 28 December 2026. Historical instructions and status checks below may have expired. Use the [current handoff](../../../../RESUME.md) first.

---

"""
LINKS=re.compile(r'\]\(([^)\n]+)\)')


def check(ok):
    if not ok:raise ValueError('archive changed')


def save(p,b):
    check(p.resolve()==p and p.parent==HERE)
    if not p.exists():
        with p.open("xb")as f:f.write(b)
    check(p.read_bytes()==b)


def target(p,s):
    u=urlsplit(s)
    check(not u.scheme and not u.netloc)
    t=(p.parent/unquote(u.path,errors='strict')).resolve()
    check(t.is_relative_to(ROOT) and t.exists())
    return t,u.query,u.fragment


def verify():
    check(SAVED.resolve()==SAVED)
    archived=SAVED.read_bytes().decode()
    check(archived.startswith(BANNER))
    hist=archived[len(BANNER):]
    prev=hist.replace(']('+PREFIX,'](')
    check(H(prev.encode())==CODE)
    old=[target(OLD,x)for x in LINKS.findall(prev)]
    new=[target(SAVED,x)for x in LINKS.findall(hist)]
    check(len(old)==198 and old==new and target(SAVED,PREFIX+"RESUME.md")[0]==OLD)
    record={'before':CODE,'archived':H(archived.encode()),'references':len(new),
            'unique_references':len(set(new)),'code':H(Path(__file__).read_bytes())}
    save(HERE/'History-098.json',(json.dumps(record,sort_keys=True,indent=2)+'\n').encode())
    print('verified',record)


if __name__=='__main__':
    check(sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    if sys.argv[1:]==['archive']:
        b=OLD.read_bytes()
        check(OLD.resolve()==OLD and H(b)==CODE)
        save(SAVED,(BANNER+b.decode().replace('](',']('+PREFIX)).encode())
    else:check(sys.argv[1:]==['verify'])
    verify()
