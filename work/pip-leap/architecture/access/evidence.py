"""Time-specific checks of selected public accounts. No link to a signer."""
from bank import *
SEAL='a92bfdd3cfffc2bfa0452246e36d3ac7d39736784e7c6e424de08ffecba2f457'
def obtain_proof(folder=BANK):
    info=inventory()
    selected=info['selected']
    note=prior(folder/'bank-note.json');check(sha(note)==SEAL)
    lock=strict(note);check(lock['index']==INDEX)
    for n,h in lock['source'].items():check(sha(prior(HERE/(n+'.py')))==h,n)
    early,late=lock['jobs']
    p=early['request'];q=late['request']
    check(early['tag']=='first'and late['tag']=='final')
    check(early['status']==late['status']=='ok')
    check(early['start']<=early['end']<late['start']<=late['end']and late['end']-early['start']<60)
    def captured(d):
        raw=prior(folder/(d['tag']+'.json'))
        check(sha(raw)==d['hash'])
        slot,bank=decode(raw,d['request']);check(slot==d['slot'])
        return slot,bank
    check(query([r['public_id']for r in selected])==p)
    start,first=captured(early)
    more,excluded=follow(selected,first)
    check(query(more,start)==q)
    last,final=captured(late)
    timestamp=clock(final,last);check(0<=late['end']-timestamp<=60,'clock age')
    rows=[]
    for d in selected:
        try:
            data=bind(d,first,final,timestamp)
            check(data['clock']==timestamp)
            rows.append(dict(**d,matched=True,record=data))
        except (ValueError,KeyError,TypeError,ArithmeticError)as e:
            rows.append(dict(**d,matched=False,reason='Association pending'if str(e)=='legacy market association'else 'Incomplete identity'))
    return dict(count=info['count'],reasons=info['reasons'],missing=info['missing'],early=start,late=last,clock=timestamp,
                records=rows,online=False)
if __name__=='__main__':
    data=obtain_proof()
    print(data['count'],len(data['records']),sum(u['matched']for u in data['records']))
