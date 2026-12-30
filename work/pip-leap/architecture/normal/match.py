from projection import *
from inventory import SEAL,DEST,inputs
def combine(one,stamp1,two,stamp2):
    near=bool(one and two and max(stamp2['end'],stamp1['end'])-min(stamp1['start'],stamp2['start'])<=180)
    mint_match=near and one['program']==two['program'] and two['unit_match']
    market=one['pools']if one else []
    eligible=[r for r in market if r['matched']and r['owners']is True and r['liquid']is True and r['lock']is True]
    token=bool(mint_match and two['supported']and one['vendor'] and one['authority'] and one['freeze'])
    reasons=[]
    if one is None:reasons.append('No complete report')
    if two is None:reasons.append('No verified mint fields')
    elif not two['supported']:reasons.append('Mint checks')
    if one and two and not mint_match:reasons.append('Time or program mismatch')
    if one:
        if not one['vendor']:reasons.append('Contract screen')
        if not(one['authority']and one['freeze']):reasons.append('Authority evidence')
        if not market:reasons.append('No listed pair')
        elif not eligible:
            for key,msg in (('owners','Holder concentration'),('liquid','Liquidity'),('lock','Lock evidence')):
                if not any(row[key]is True for row in market):
                    reasons.append(msg if any(row[key]is False for row in market)else msg+' missing')
            if all(any(row[key]is True for row in market)for key in ('owners','liquid','lock')):reasons.append('No common pool')
    passes=bool(eligible)and token
    need(passes==bool(not reasons))
    return dict(overlap=near,same=mint_match,mint_pass=token,reported_pools=len(market),both_sides=len(eligible),
        matched=passes,why=reasons)
def project(pin,last):
    b=raw(SEAL);need(sha(b)==pin and read(b)['inputs']==inputs())
    q=raw(DEST/'finish.json');need(sha(q)==last)
    a=read(q);need(pin==a['pin'])
    refs=get_index();need('bank.json'in a['by'])
    got={}
    for key,code in a['by'].items():
        need(key in {'bank.json'}|{v+'.json'for v in refs})
        src=raw(DEST/key);need(sha(src)==code);got[key]=read(src)
    bank=got['bank.json'];view=bank['item']
    result={}
    for k in COINS:
        if k not in refs:result[k]=dict(state='not linked');continue
        rep=got.get(k+'.json')
        b=view['rows'].get(k)if view else None
        r=rep['item']if rep else None
        out=combine(r,rep['meta']if rep else {},b,bank['meta'])
        result[k]=dict(state='observed',mint=b,report=r,out=out)
    return result
if __name__=='__main__':
    out=project(*sys.argv[1:])
    for k,r in out.items():
        if 'out'not in r:print(k,r);continue
        v=r['out']
        print(k,v['matched'],v['reported_pools'],v['both_sides'],v['why'])
