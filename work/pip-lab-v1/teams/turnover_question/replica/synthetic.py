"""Decision chronology, missing prices and setup tests. No historical results used."""
from independent import *

def tests():
    seen=[]
    def check(label,observed,expected):
        equal(observed,expected,label)
        seen.append(label)
    def dummy():
        bars={s:[[100.]*260,[100.]*260,[100.]*260,[1.]*260] for s in 'ABCDE'}
        for name in 'AB': bars[name][2][167]=105.
        return bars
    hist=dummy()
    on=ranking(hist,168)
    check('alphabetical tie',on.winner,'A')
    check('equality proceeds',on.weak,False)
    hist['A'][3][162]=.99999
    blocked=ranking(hist,168)
    check('below turnover threshold',blocked.weak,True)
    hist['A'][3][162]=1.00001
    check('above turnover threshold',ranking(hist,168).weak,False)
    hist['A'][3][162]=1.
    hist['A'][3][138]=1.01
    check('oldest preceding quote included',ranking(hist,168).weak,True)
    hist['A'][3][138]=1.
    hist['A'][3][137]=100.
    check('earlier quotes excluded',ranking(hist,168).weak,False)
    for series in hist.values():
        for col in series:
            col[168:]=[99999.]*92
    check('current and future bars excluded',ranking(hist,168),on)
    hist=dummy()
    hist['A'][2][161]=106.
    check('up over 24h alone insufficient',ranking(hist,168).winner,'B')
    hist['B'][2][143]=107.
    check('up over 6h alone insufficient',ranking(hist,168).winner,'')
    hist=dummy()
    hist['C'][2][0]=0.
    check('four complete histories accepted',ranking(hist,168).winner,'A')
    hist['D'][2][0]=0.
    check('three complete histories blocked',ranking(hist,168).winner,'')
    check('42 cents admitted',stake(4262000,3100),420000)
    check('one microdollar less blocked',stake(4261999,3100),0)
    check('62 cents maximum',stake(10000000,3100),620000)
    class Stub:
        sol='E'
        bars=dummy()
        t=lambda _,i:3600*i
        signals={i:on for i in range(168,260,6)}
    data=Stub()
    data.signals[168]=blocked
    def run(challenge=True,right=231):return replay(data,168,right,(20,3100),challenge)
    v,s,_=run()
    base,s0,_=run(False)
    check('first pick rejected without substitute',s[168],'reject')
    check('new open opportunity on independent clock',s[174],'buy')
    check('original book still occupied',s0[174],'held')
    check('entry delayed one hour',v['trades'][0][2],175*3600)
    check('24-hour expiry',v['trades'][0][3],199*3600)
    check('flat price net charges',v['trades'][0][7],-8678)
    check('window boundary strict',run(False,193)[0]['n'],0)
    check('last hour eligible',run(False,194)[0]['n'],1)
    data.signals[174]=blocked
    check('held outranks objection',run(False)[1][174],'held')
    data.signals[168]=on
    check('challenge occupied outranks objection',run()[1][174],'held')
    data.signals[174]=on
    op,low=data.bars['A'][:2]
    low[193]=50.
    check('timer before expiry low',run()[0]['trades'][0][4],'time')
    low[193]=100.
    low[174]=85.
    check('15 percent touch stops',run()[0]['trades'][0][6],.85)
    check('decision at stop hour still held',run()[1][174],'held')
    op[174]=low[174]=70.
    check('worse gap at open',run()[0]['trades'][0][6],.7)
    op[174]=low[174]=100.
    low[169]=85.
    check('entry-hour stop',run()[0]['trades'][0][3],169*3600)
    low[169]=100.
    op[169]=0.
    check('missing entry not charged',run()[1][168],'no_entry')
    op[169]=100.
    op[190]=0.
    q=run()[0]
    check('held gap halts before scheduled sale',q['net'],None)
    check('missing held hour retained',q['unresolved']['unknown'],190*3600)
    check('no later decisions after gap',q['audit']['reviews'],4)
    op[190]=100.
    op[193]=0.
    check('missing expiry stays unknown',run()[0]['net'],None)
    return seen

if __name__=='__main__':print(len(tests()),'synthetic tests passed')

