"""Deterministic, account-free fixture. Nothing here represents a listed market."""
import json
from observer import ROLES, SCHEMA, TEAMS, TS

def votes(n,changes=None):
    return [[role,(changes or {}).get(role,'YES' if j<n else 'NO')] for j,role in enumerate(ROLES)]

def attach(row,choices):
    """Populate the redundant panel fields for a known synthetic ballot."""
    row['votes']=choices
    row['yes']=sum(v=='YES' for _,v in choices)
    row['wait']=sum(v=='WAIT' for _,v in choices)
    row['vetoes']=[role for role,v in choices if role in ('RISK','LIQUIDITY') and v!='YES']
    row['flag']=row['yes']>=10 and not row['wait'] and not row['vetoes']
    return row

def frame(i,phase):
    t=TS(i)
    entering=phase=='entry'
    receipt=t+(-10000 if entering else 1020000)
    p=dict(id=('E' if entering else 'X')+str(i),phase=phase,slot=i,receipt=receipt,
           first=True,mode='research',ready=True,saved=True,teams={})
    for j,team in enumerate(TEAMS):
        group=dict(fault=False,rows=[])
        if entering:group['roster_complete']=True
        p['teams'][team]=group
        for letter,score,turnover,bid in (
           ('A',10,100,101),('B',9,80,98),('C',11,80,103),('D',12,60,99),
           ('E',9,125,100),('F',8,50,100)):
            base='FX'+str(j)+str(i%2)+letter
            r=dict(team=team,venue='SYN',base=base,quote='Q',symbol=base+'Q',
                   stamp=receipt-2000,until=receipt+60000)
            if entering:
                m=['0.695606','0.695607','0.82','5',None][i%5]
                r.update(bid='99',ask='100',turnover=str(turnover),minimum=m)
                attach(r,votes(score))
            else:r.update(bid=str(bid),ask=str(bid+1))
            group['rows'].append(r)
    return p

def fixture():
    return dict(schema=SCHEMA,
        draw={'profile':'neutral-utf8-v1','phrase':'SYNTHETIC DEMONSTRATION ONLY'},
        bootstrap_seed=73219,entries=[frame(i,'entry') for i in range(60)],
        exits=[frame(i,'exit') for i in range(60)])

if __name__=='__main__':
    print(json.dumps(fixture(),separators=(',',':')))
