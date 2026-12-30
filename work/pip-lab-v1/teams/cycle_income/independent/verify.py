"""Compare sealed exchange ledgers only. No strategy imports."""
from datetime import datetime,timezone
import csv,sys,io,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tape import sig,blob,save,check,need,HERE

INDEPENDENT='8edc3b1cc63244ccff9574e63f5f8793f91f56d7bbd0dd219608b9b8338a4da9'
TABLES={'Accounts.csv':('period','bp','case'),'Sales.csv':('period','bp','case','seq'),'Months.csv':('period','bp','case','month')}

def load(raw,keys):
    fields=csv.reader(io.StringIO(raw.decode('utf8'),newline=''),strict=True)
    header=tuple(next(fields))
    need(len(set(header))==len(header))
    locs=[header.index(x) for x in keys]
    answers={}
    for r in fields:
        need(len(r)==len(header),'width')
        key=tuple(r[x] for x in locs)
        need(key not in answers,'duplicate')
        answers[key]=tuple(r)
    return header,answers

def main(lead_pins,output):
    need(len(lead_pins)==3 and output in ('Match.json','Mismatch.json','Match2.json','Mismatch2.json'))
    manifest=json.loads(check(HERE/'Independent.json',INDEPENDENT))['record']
    report={}
    for (name,keys),expected in zip(TABLES.items(),lead_pins,strict=True):
        mine=check(HERE/name,manifest['digests'][name])
        theirs=check(HERE.parent/name,expected)
        header,a=load(mine,keys)
        h,b=load(theirs,keys)
        need(h==header,'header')
        need(len(a)==manifest['rows'][name],'source')
        missing=sorted(a.keys()-b.keys())
        extra=sorted(b.keys()-a.keys())
        diff=[(k,f,x,y) for k in sorted(a.keys()&b.keys()) for f,x,y in zip(header,a[k],b[k],strict=True) if x!=y]
        report[name]={'lead':expected,'independent':sig(mine),'keys':keys,'columns':header,'missing':missing[:5],'extra':extra[:5],
                      'missing_rows':len(missing),'extra_rows':len(extra),'compared_rows':len(a.keys()&b.keys()),
                      'compared_fields':len(a.keys()&b.keys())*len(header),'different_fields':len(diff),'examples':diff[:5]}
    count=lambda f:sum(t[f] for t in report.values())
    ok=not(count('missing_rows') or count('extra_rows') or count('different_fields'))
    if ok!=output.startswith('Match'):
        print('No evidence written. Use Match for a clean result, Mismatch for other outcomes.')
        print(count('missing_rows'),count('extra_rows'),count('different_fields'))
        print([o['examples'] for o in report.values()])
        return 2
    save(output,dict(check=sig(blob(HERE/'verify.py')),independent=INDEPENDENT,compared_fields=count('compared_fields'),compared_rows=count('compared_rows'),ok=ok,tables=report))
    print('Fields',count('compared_fields'),'matched',ok)
    return int(not ok)

if __name__=='__main__':
    raise SystemExit(main(sys.argv[2:],sys.argv[1]))
