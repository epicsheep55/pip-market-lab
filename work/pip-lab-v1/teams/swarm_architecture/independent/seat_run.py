"""Deterministic local comparison of same-venue full-list replacement."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from seat_ref import *
from shared_check import sources
import seat
def corpus():
    old=json.loads((here/'Shared-01.json').read_bytes())['cases']
    def previous():
        yield from sources()
        for c,pairs,stage in precision():yield 'precision',c,ref(c)
    for record,(label,c,answer)in zip(old,previous(),strict=True):
        assert record['label']==label and record['name']==c.tag and record['expected']==stamp(binary(answer))
        if answer=='ValueError':
            yield label,c,answer,answer,answer,None
        else:
            first=choose(c)
            yield label,c,answer,first,explore(c,first),None
    for c,goal,initial in additions():
        first=choose(c)
        yield 'challenge',c,None,first,explore(c,first),None
    for mode,t,c,first,answer,distinct in evolving():yield mode,c,None,first,answer,distinct
def execute(args,reverse):
    if reverse:
        args['quotes']=tuple(reversed(args['quotes']))
        for key in ('catalog','providers','last'):
            if args[key]is not None:args[key]=dict(reversed(args[key].items()))
    before={k:v.copy()if type(v)in (list,dict)else v for k,v in args.items()}
    try:result=seat.reserve(**args)
    except ValueError:result='ValueError'
    assert before==args
    return result
def run(tag):
    assert tag.isalnum()
    ids=pins('SeatReference.json','seat_run.py','../seat.py','../Seat.md','shared_check.py')
    assert ids['SeatReference.json']=='3a61b6197d48ac72f09dc86dc4cc243eb4b28705d24fb5f4adb53c3bc05fe36d'
    assert ids['../seat.py']=='6627c892588904b832f1a94d835ce65f43fb3905d9004ac68f663dd36044c4c9'
    for file in ('SeatReference.json','Shared-01.json','ExtraSeal.json','ReserveSeal.json','Reserve-01.json'):
        rec=json.loads((here/file).read_bytes())
        assert pins(*rec['sources'])==rec['sources']
    assert precheck()==json.loads((here/'SeatReference.json').read_bytes())['predictions']
    records=[]
    failures=[]
    trace={}
    for label,c,old,base,target,distinct in corpus():
        if distinct is not None:trace.setdefault(label,[]).append(distinct)
        expected=stamp(binary(target))
        row=dict(label=label,name=c.tag,reference=expected,actual=[],status=target[1] if target!='ValueError'else 'ValueError')
        if old is not None and old!='ValueError':
            row.update(changed=old[0]['shortlist']!=target[0]['shortlist'],before=old[1])
        for rev in ((0,1)if target!='ValueError'else (0,)):
            actual=execute(parameters(c),rev)
            row['actual'].append(stamp(binary(actual)))
            if binary(target)!=binary(actual):
                failures.append(dict(tag=c.tag,reverse=rev,expected=target,actual=actual))
            elif actual!='ValueError':
                out,kind=actual
                strict(c,out)
                assert dict(out,shortlist=base['shortlist'])==base
                if kind=='replaced':
                    i=spot(base)
                    ids_before=base['shortlist']
                    ids_after=out['shortlist']
                    assert [k for k in range(len(ids_before))if ids_before[k]!=ids_after[k]]==[i]
                    oldrow,newrow=ids_before[i],ids_after[i]
                    assert oldrow['asset']in c.last and newrow['asset']not in c.last
                    assert newrow['asset']not in {q['asset']for q in ids_before}
                    assert (oldrow['venue'],oldrow['group'])==(newrow['venue'],newrow['group'])
                else:assert base==out
        records.append(row)
    assert ids==pins(*ids)
    assert len(records)==717 and {k:len(v)for k,v in trace.items()}==dict(six=60,twelve=60,uneven=60)
    disposition={k:dict(Counter(x['status']for x in records if x['label']==k))for k in sorted(set(r['label']for r in records))}
    summary={k:v[-1]for k,v in trace.items()}
    change_count=sum(bool(r.get('changed'))for r in records)
    doc=dict(sources=ids,rows=records,scenarios=len(records),calls=sum(len(r['actual'])for r in records),
             changed_vs_prior=change_count,errors=failures,mismatches=len(failures),dispositions=disposition,coverage=trace)
    print('Seat',save(here/f'Seat-{tag}.json',doc),doc['scenarios'],doc['calls'],'mismatches',len(failures))
    print(disposition,summary,'differences from first policy',change_count)
    assert not failures
if __name__=='__main__':
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    run(sys.argv[1])
