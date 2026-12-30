"""Field-by-field comparisons with the broad basket only."""
from accounts import *

OLD_CAL='690b3c02b6f29062dd7b21a43bf9bf4eb3b7ec60dc5c88ab891c22322e32d51d'
EXPORTS=('Scores.csv','Choices.json','Accounts.json','Reviews.csv','Months.csv',
         'Positions.csv','Controls.json','Tests.json','Attribution.json')

def exact(a,b,hint):
    if a==b:
        return
    if isinstance(a,dict) and isinstance(b,dict):
        need(set(a)==set(b),f'{hint}: fields {sorted(set(a)^set(b))}')
        for k in a:
            exact(a[k],b[k],f'{hint}/{k}')
    elif isinstance(a,list) and isinstance(b,list):
        need(len(a)==len(b),f'{hint}: lengths {len(a)} vs {len(b)}')
        for idx,(x,y) in enumerate(zip(a,b)):
            exact(x,y,f'{hint}/{idx}')
    else:
        need(False,f'{hint}: expected {a!r}, actual {b!r}')

def prior_only(results):
    return compare(results,PAST,OLD_FILE,OLD_CAL)

def compare(results,folder,receipt,calendar_pin):
    phase=results['phase']
    need((phase=='extension' and folder==LEAD) or (phase in ('validation','later') and folder==PAST))
    group='majors'
    window=group+'/'+phase
    doc=json.loads(read(folder/'Computed.json',receipt))
    files=doc.get('files',doc)
    full=json.loads(read(folder/'Calendars.json',calendar_pin))['calendars']
    for i in ROLES:
        rec=results['calendars'][i]
        got=full[f'{window}/{i:02d}']
        exact(rec,got,'calendar '+str(i))
    if phase=='extension':
        old=json.loads(read(PAST/'Calendars.json',OLD_CAL))['calendars']
        for i in ROLES:
            k=f'majors/later/{i:02d}'
            exact(old[k],full[k],k)
    count=dict(calendars=12,events=sum(len(s['events']) for s in results['calendars'].values()))
    def broad(rows):
        return [a for a in rows if a['group']==group and a['phase']==phase]
    def indexed(rows,name):
        ids={'Scores.csv':['month','role'],'Accounts.json':[],
             'Months.csv':['month'],'Positions.csv':['decision'],'Reviews.csv':['decision']}
        tags=([] if name=='Scores.csv' else ['policy','sizing','cost'])+ids[name]
        mapped={'/'.join(str(row[t]) for t in tags):row for row in rows}
        need(len(mapped)==len(rows),'duplicate '+name)
        return mapped
    for name in EXPORTS:
        data=read(folder/name,files[name])
        k=name.split('.')[0].lower()
        if name.endswith('.csv'):
            expected=[{field:'' if v is None else str(v) for field,v in r.items()} for r in results[k]]
            actual=broad(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))
            exact(indexed(expected,name),indexed(actual,name),name)
            count[k]=len(actual)
        elif k=='accounts':
            actual=broad(json.loads(data))
            exact(indexed(results[k],name),indexed(actual,name),name)
            count[k]=len(actual)
        elif k=='choices':
            exact(results[k],json.loads(data)[window],name)
            count[k]=len(results[k])
        else:
            obj=json.loads(data)
            for cost in TERMS:
                anchor=window+'/'+cost
                if k=='attribution':
                    exact(results['bridges'][cost],obj[anchor]['bridge'],anchor+' bridge')
                elif k=='tests':
                    exact(results['tests'][cost],obj['tested'][anchor],anchor+' test')
                else:
                    exact(results[k][cost],obj[anchor],anchor+' '+name)
            count[k if k!='attribution' else 'bridges']=3
    return dict(phase=phase,computed=receipt,calendar=calendar_pin,equal=count)
