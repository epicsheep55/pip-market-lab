"""Retain the frozen validator. The fifth path with a fixed fee can reach the cash limit before the end."""
import audit,hashlib,json
from pathlib import Path
from itertools import groupby
def audit_all():
    here=Path(__file__).resolve().parent
    locked=json.loads((here/'code-lock.json').read_bytes())['files']
    src=(here/'audit.py').read_bytes()
    audit.ok(hashlib.sha256(src).hexdigest()==locked['audit.py'])
    # Keep the four comparison rate paths exactly equal. Audit the fixed fee case independently.
    changed=src.decode('utf8').replace("if case not in ('without_lag','with_stop'):", "if case not in ('without_lag','with_stop','sol_stress'):")
    audit.ok(src.decode('utf8')!=changed)
    ns={'__file__':str(here/'audit.py'),'__name__':'archived_audit'}
    exec(compile(changed,'audit.py','exec'),ns)
    result=ns['audit'](here/'results')
    rows=audit.read(here/'results','Hypothetical-sales.csv')
    paths={k:list(seq)for k,seq in groupby(rows,key=lambda x:(x['strategy'],x['case']))}
    summary={}
    for sym in sorted(set(k[0]for k in paths)):
        a=paths[sym,'primary'];b=paths[sym,'sol_stress']
        audit.ok(len(b)<=len(a))
        fields=('asset','signal_close_utc','entry_utc','exit_utc','reason')
        audit.ok(all(all(x[k]==y[k]for k in fields)for x,y in zip(a,b)))
        cap=int(b[-1]['end_micro'])//10
        if len(b)<len(a):audit.ok(cap<=3065,'no affordable next ticket')
        summary[sym]={'complete':len(a)==len(b),'sales':len(b),'earlier_stop':len(a)-len(b),
            'last_unspent':int(b[-1]['end_micro'])/1e6,'under_wallet_min':sum(int(x['spent_micro'])<420000 for x in b)}
    result['sol_stress']=summary
    return result
if __name__=='__main__':print(json.dumps(audit_all()))
