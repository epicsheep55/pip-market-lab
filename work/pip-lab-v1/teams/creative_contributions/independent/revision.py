"""Verify the prior release and compare all historical and smooth CSV values."""
from rebuild import HERE, D, json, csv, digest

current = HERE.parent
first = current/'original'
manifest = json.loads((HERE/'Agreement.first.json').read_text())
assert digest(HERE/'compare.first.py')==manifest['independent']['compare.py']
assert all(digest(first/f)==v for f,v in manifest['files'].items())
assert digest(current/'Summary.json')=='529f731f177cfc0470cbacec4aedc4fe164a927a62e0ad018c824e149d660e9e'
changes = []
small = 0
total = 0
for name in ('Accounts.csv','Months.csv','Smooth.csv'):
    with (current/name).open(encoding='ascii',newline='') as f, (first/name).open(encoding='ascii',newline='') as prior:
        old = csv.DictReader(prior)
        new = csv.DictReader(f)
        assert old.fieldnames==new.fieldnames
        for i,(before,after) in enumerate(zip(old,new,strict=True),2):
            for k,v in before.items():
                total+=1
                if after[k]==v:
                    continue
                if abs(D(after[k])-D(v))<=D('1e-10'):
                    small+=1
                else:
                    changes.append((name,i,k,v,after[k]))
assert len(changes)==1 and changes[0][2:]==('losing_months','35','34')
summary = dict(checked=total,changes_above_1e_10=changes,other_numeric_changes=small,
               from_summary=digest(first/'Summary.json'),to_summary=digest(current/'Summary.json'),
               checker=digest(HERE/'revision.py'))
(HERE/'Revision.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='ascii')
print(json.dumps(summary))
