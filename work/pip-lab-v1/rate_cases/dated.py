"""Isolated change of storage only. Positive amounts use integer microdollars."""
RATES=(2575,5080)
def held(style,modern,price,rate):
    if style not in ('target','target_bridge','reuse') or type(modern)is not bool:
        raise ValueError('assumptions')
    if type(price)is not int or price<=0 or type(rate)is not int or rate not in RATES:
        raise ValueError('amount')
    if style=='reuse':return 0
    def charge(width):
        qty=(width+128)*rate
        return (qty*price+999999999)//1000000000
    return charge(170 if modern else 165)+(charge(165) if style=='target_bridge'else 0)

def revalue(previous,principal,held_before,held_after):
    if previous['locked']!=held_before or held_after<held_before:raise ValueError('prior rate')
    diff=held_after-held_before
    now={k:previous[k]for k in ('fees','passive','opening')}
    now['reserve']=previous['reserve']+diff
    now['locked']=held_after
    now['budget']=now['reserve']<=800000
    if now['opening']!='priced':
        now['result']='unavailable'
    elif not now['budget']:
        now.update(quantity=previous['quantity'],result='capacity')
    else:
        now.update(previous)
        now.update(reserve=previous['reserve']+diff,locked=held_after)
        now['zero_spendable']-=diff
        if now['result']=='priced':
            now['spendable']-=diff
            if now['returned']-principal-now['fees']-held_after!=now['spendable']:
                raise ValueError('sale')
    return now
