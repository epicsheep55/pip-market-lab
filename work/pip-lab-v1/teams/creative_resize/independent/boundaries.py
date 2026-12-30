"""Counterexamples for timing, cent precision, support validation and free cash."""
from datetime import date
from fractions import Fraction
import json
from panel import (SOURCE, TICKERS, DAY, HERE, Bar, rows, verified, candles, ranking,
                   digest, encode, emit, require)
from replay import FEES, ticket, credit


def run():
    tested = []
    def check(condition, name):
        require(condition,name)
        tested.append(name)
    for case,(rate,fixed) in FEES.items():
        for cents in range(42,63):
            bid = cents*10000
            amount = bid+fixed
            lower = bid-10000 if cents > 42 else 0
            prefix = f'{case} {cents} cents'
            check(ticket('Flexible',10*amount,amount,fixed)==bid,prefix+' exact funding')
            check(ticket('Flexible',10*amount-1,amount,fixed)==lower,prefix+' just under 10% ceiling')
            check(ticket('Flexible',10*amount,amount-1,fixed)==lower,prefix+' just under available cash')
            for slip in (0,15):
                expected = int(bid * Fraction(17,20) * Fraction(10000-rate,10000)**2 *
                               Fraction(10000-slip,10000))
                check(credit(bid,85,100,rate,slip)==expected,prefix+f' exact stop and {slip} bps')
        check(ticket('Fixed62',10*(620000+fixed)-1,8000000,fixed)==0,case+' cannot resize fixed ticket')
        check(ticket('Fixed42',10*(420000+fixed)-1,8000000,fixed)==0,case+' no purchase below minimum')
    monday = date(2024,10,7)
    signal = {s:{monday-30*DAY:Bar(100,100,100,100),monday-2*DAY:Bar(105,105,105,105)}
              for s in TICKERS}
    check(ranking(signal,monday,'')==TICKERS, 'ties alphabetical')
    signal['ADA'][monday-DAY] = Bar(1,1,1,1)
    signal['XRP'][monday] = Bar(1000,1000,1000,1000)
    check(ranking(signal,monday,'')==TICKERS,'Sunday and Monday excluded')
    signal['ADA'][monday-2*DAY] = Bar(100,100,100,100)
    check(ranking(signal,monday,'XRP')==TICKERS[1:-1],'flat name and omitted name excluded')
    source = json.loads(verified('Source.json',SOURCE))['sources']
    data,clock = (rows(verified(f,source[f])) for f in ('prices/BTC.csv','support/BTC.csv'))
    for description,bars,support in (
            ('missing day',data[1:],clock[1:]),
            ('duplicate day',[data[0],*data[:-1]],clock),
            ('reordered days',[data[1],data[0],*data[2:]],clock),
            ('invalid low',[dict(data[0],low='999999'),*data[1:]],clock),
            ('zero price',[dict(data[0],open='0'),*data[1:]],clock),
            ('bad UTC close',data,[dict(clock[0],close_ms='1'),*clock[1:]]),
            ('zero volume',data,[dict(clock[0],volume='0'),*clock[1:]]),
            ('zero trades',data,[dict(clock[0],trades='0'),*clock[1:]])):
        try:
            candles(bars,support)
        except ValueError:
            tested.append('rejected '+description)
        else:
            raise ValueError('undetected '+description)
    return tested


if __name__ == '__main__':
    passed = run()
    emit('Boundaries.json',encode(dict(tests=passed,count=len(passed),script=digest((HERE/'boundaries.py').read_bytes()))))
    print(len(passed),'passed')
