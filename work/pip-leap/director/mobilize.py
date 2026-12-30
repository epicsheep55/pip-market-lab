"""Resolve reported dispatches against named worker evidence. No state polling."""
from pathlib import Path
from roster import LEADS
import json
HERE=Path(__file__).resolve().parent
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def stamp(x):
    return '2026-12-26T'+x+'Z' if x else None
def main():
    receipt=load(HERE/'mobilization-receipts.json')
    r12=load(HERE/'mobilization-r12.json')
    r13=load(HERE/'mobilization-r13-14.json')
    r15=load(HERE/'mobilization-r15.json')
    r16=load(HERE/'mobilization-r16-17.json')['teams']
    assert set(r15)==set(r16)==set(LEADS)
    assert set(receipt)==set(LEADS)
    assert set(r12)==set(LEADS)
    assert set(r13)==set(LEADS)
    records={}
    for team,names in LEADS.items():
        name_list=names.split()
        n=len(name_list)
        times=receipt[team]
        activ,r10,assigned,early,r11,done=(times+[None]*6)[:6]
        info={'lead':'/root/research_director/'+team,'lead_assignment_utc':stamp(activ),
              'specialists':n,'r10_receipt_utc':stamp(r10),'r10_reported_dispatches':assigned,
              'r10_returned_at_dispatch_cutoff':early,'r11_dispatch_receipt_utc':stamp(r11),
              'completion_receipt_utc':stamp(done)}
        if assigned is not None:assert assigned==n
        if early is not None:assert 0<=early<=n
        info['r12_lead_assignment_utc']=stamp(r12[team][0])
        info['r12_completion_receipt_utc']=stamp(r12[team][1] if len(r12[team])>1 else None)
        info['r13_r14_lead_assignment_utc']=stamp(r13[team][0])
        info['r13_r14_completion_receipt_utc']=stamp(r13[team][1] if len(r13[team])>1 else None)
        info['r15_lead_assignment_utc']=stamp(r15[team][0])
        info['r15_completion_receipt_utc']=stamp(r15[team][1])
        latest=r16[team]
        assert latest['lead']==info['lead'] and latest['each_round']==n
        info['r16_r17_lead_assignment_utc']=latest['lead_assignment_utc']
        info['r16_dispatch_receipt_utc']=latest['r16_dispatch_receipt_utc']
        info['r17_dispatch_receipt_utc']=latest['r17_dispatch_receipt_utc']
        info['r16_r17_completion_receipt_utc']=latest['completion_receipt_utc']
        for stage in ('r10','r11','r12','r13','r14','r15','r16','r17'):
            combined=stage in ('r13','r14','r16','r17')
            fname='r16-17.json' if stage in ('r16','r17') else 'r13-14.json' if combined else stage+'.json'
            loc=HERE.parent/team/fname
            info[stage+'_report']='../'+team+'/'+fname
            info[stage+'_verified_reports']=0
            if loc.is_file():
                data=load(loc)
                if combined:data=data[stage]
                if not isinstance(data,list):raise ValueError(team+' '+stage+' shape')
                ids=[row['name'] for row in data]
                assert len(ids)==len(set(ids)) and set(ids)<=set(name_list),team
                assert len(set(row['task'] for row in data))==len(ids)
                finished=[r['name'] for r in data if isinstance(r.get('outcome'),str) and r['outcome'].strip()]
                info[stage+'_verified_reports']=len(finished)
        records[team]=info
    counts={"r10_dispatches":sum(v["r10_reported_dispatches"] or 0 for v in records.values()),
            "initial_return_lower_bound":sum(v["r10_returned_at_dispatch_cutoff"] or 0 for v in records.values()),
            "r11_confirmed_dispatches":sum(v["specialists"] for v in records.values() if v["r11_dispatch_receipt_utc"] or v["completion_receipt_utc"])}
    counts['r12_confirmed_dispatches']=sum(v['specialists'] for v in records.values() if v['r12_completion_receipt_utc'])
    counts['r13_r14_confirmed_dispatches_each']=sum(v['specialists'] for v in records.values() if v['r13_r14_completion_receipt_utc'])
    for stage in ('r16','r17'):
        counts[stage+'_confirmed_dispatches']=sum(v['specialists'] for v in records.values() if v[stage+'_dispatch_receipt_utc'])
    for s in ('r10','r11','r12','r13','r14','r15','r16','r17'):
        counts[s+'_verified_reports']=sum(v[s+'_verified_reports'] for v in records.values())
        assert counts[s+'_verified_reports']==119,s
    out={'program_people':128,'director':1,'team_leads':8,'specialists':119,'teams':records,'counts':counts,
         'timing':'UTC timestamps at director message boundaries. They record assignment or receipt, never an individual start or exact finish. Partial dispatch counts omit unconfirmed teams. Dispatch and report tallies are cumulative, not simultaneous activity. Null means unavailable.'}
    print(counts)
    (HERE/'mobilization.json').write_text(json.dumps(out,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()
