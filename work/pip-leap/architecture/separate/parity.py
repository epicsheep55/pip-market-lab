"""Test the projection against all completed historical frames. No observations for the new sample."""
from capture import *
def parity():
    w,c=dependencies()
    seal=c.safety()
    rows=0;groups=0;passed=0;frames=0;empty=0
    fields=['base','symbol','team','quote','bid','ask','volume','min_order','yes','waiting','passed','at','valid_until']
    def project(ok):
        return {s:[x[j]for j in fields]for s,x in ok.items()}
    for i in range(60):
        for stage in ('before','later'):
            x=c.read(i,stage,seal)
            if x['state']!='ready':
                empty+=1
                continue
            p=prepare(x['packet'])
            c.header(p,x['received'])
            z=dict(x,packet=c.uns(enc(p)))
            need(prepare(z['packet'])==p,'projection')
            frames+=1
            for team in TEAMS:
                before,why=c.candidates(x,team,c.at(i),stage=='later')
                after,why2=c.candidates(z,team,c.at(i),stage=='later')
                need(why==why2 and project(before)==project(after),'candidates')
                if stage=='before':
                    def selected(v):
                        return [(name,r['symbol'],[t['symbol']for t in controls])for name,r,controls in c.choices(i,team,v)if name in ('cash','clearedMean')]
                    k=selected(before)
                    need(selected(after)==k,'ranking')
                    passed+=len(k)>0
                rows+=len(before)
                groups+=1
    print('Frames',frames,'absent',empty,'team comparisons',groups,'eligible or priced rows',rows,'selected',passed)
    need(frames==85 and empty==35 and passed==145 and groups==85*9)
if __name__=='__main__':parity()
