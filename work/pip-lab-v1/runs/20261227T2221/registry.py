"""Pin and replay a finite set of named, verified contributions. No runtime inspection."""
import csv,json,hashlib,io,re,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
PROJECT=LAB.parents[1]
def check(c,err='invalid record'):
    if not c:raise ValueError(err)
def digest(b):return hashlib.sha256(b).hexdigest()
def take(p):
    check(p==p.resolve()and p.is_relative_to(LAB)and p.is_file()and 0<p.stat().st_size<10_000_000,p.name)
    return p.read_bytes()
def assemble():
    t=take(HERE/'roles.tsv')
    table=list(csv.reader(io.StringIO(t.decode('utf-8')),delimiter='\t',strict=True))
    check(len(table[0])==5 and len(table)==45)
    rows=table[1:]
    people={r[0]for r in rows}
    check(len(people)==18 and '/root'in people)
    distinct={r[2]for r in rows}
    check(distinct=={'PIP-'+str(n)for n in range(36,59)})
    known=[(PROJECT/p).read_text('utf8')for p in ('TASKS.md','TASKS-COMPLETE.md')]
    stream=io.StringIO(newline='')
    w=csv.writer(stream,lineterminator='\n')
    w.writerow([*table[0],'sha256'])
    found=set()
    for contributor,role,task,message,location in rows:
        check(re.fullmatch('/root(?:/[a-z0-9_]+){0,2}',contributor))
        if contributor!='/root':check(contributor.rsplit('/',1)[0]in people)
        check(role in ('Lead','Reviewer','Operator')and bool(message.strip()))
        check((role=='Operator')==(contributor=='/root'))
        check(location not in found and re.fullmatch(r'[a-zA-Z0-9_./-]+',location))
        check(sum(len(re.findall(r'(?m)^- \[[x ]\] '+task+r' ·',s))for s in known)==1,task)
        p=LAB/location
        b=take(p)
        check(bool(json.loads(b))if p.suffix=='.json'else p.suffix=='.md'and b.startswith(b'#'))
        found.add(location)
        w.writerow([contributor,role,task,message,location,digest(b)])
    body=stream.getvalue().encode()
    result=dict(people=len(people),contributions=len(rows),ids=len(distinct),operator=1,
              roles={k:len({r[0]for r in rows if r[1]==k})for k in ('Lead','Reviewer','Operator')},
              roles_hash=digest(t),evidence=digest(body),method=digest(take(Path(__file__).resolve())))
    return body,(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
def main():
    check(sys.version_info[:2]==(3,12))
    contents=assemble()
    for label,b in zip(('Contributions.csv','Roster.json'),contents,strict=True):
        f=HERE/label
        if not f.exists()and sys.argv[1:]==['record']:
            with f.open('xb')as h:h.write(b)
        check(take(f)==b)
    print(json.loads(contents[1]))
if __name__=='__main__':main()
