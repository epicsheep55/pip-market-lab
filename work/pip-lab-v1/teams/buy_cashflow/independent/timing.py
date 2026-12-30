"""Cost timing and variable additions after the constant-rate test."""
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent


def test(cac, mode):
    cash, active, service, floor = 7000, 0, 0, 5000
    history = []
    for m in range(1,17):
        if m == 1 or m > 12:
            add = 0
        elif mode == 'maximum_prepay':
            add = (cash - floor)//cac if m <= 10 else 0
            if m <= 10:
                # Monotone upper bound for cumulative additions.
                bound = (2000 + 275*(m-1) + 41*service)//cac
                assert active + add == bound
        elif mode.startswith('constant'):
            add = 46
        else:
            add = 40 if m < 4 else 55
        debit_first = mode.endswith('prepay')
        available = cash - cac*add if debit_first else cash
        ending = cash + 275 + 41*(active + add) - cac*add
        if min(available, ending) < floor:
            return {'fails_at':m,'gap':floor-min(available, ending),'cash_at_stop':cash}
        active += add
        service += active
        cash = ending
        assert cash == 7000 + 275*m + 41*service - cac*active
        history.append(dict(month=m, add=add, merchants=active, low=min(available, ending), end=cash))
    return dict(merchants12=history[11]['merchants'], cash12=history[11]['end'],
                cash16=cash, low=min(row['low'] for row in history), history=history)


if __name__ == '__main__':
    results = {
        f'{mode}_{fee}': test(fee,mode)
        for mode,fee in [('variable_settle',93),('variable_prepay',93),
                         ('constant_prepay',90),('maximum_prepay',90),('maximum_prepay',93)]
    }
    (HERE/'Timing.json').write_text(json.dumps(results,indent=2)+'\n',encoding='utf-8')
    for label,values in results.items():
        print(label,{k:v for k,v in values.items() if k!='history'})
