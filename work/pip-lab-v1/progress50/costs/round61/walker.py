"""Place a hypothetical mark after each surviving hour of a recorded paid lot."""
from datetime import datetime, timedelta
from decimal import Decimal as D, Inexact, localcontext
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
read = run_path(str(HERE/'breadth/bars.py'))['read']
mark = run_path(str(HERE/'efficiency/mark.py'))['mark']
confirm = run_path(str(HERE/'reversal/exit.py'))['confirm']
HOUR = timedelta(hours=1)


class Missing(ValueError):
    pass


def field(bar, k):
    if bar is None or k not in bar or bar[k] in ('', None):
        raise Missing('missing '+k)
    return read(bar,k)


def iso(t):
    return t.strftime('%Y-%m-%dT%H:00Z')


def walk(sales,bars,rules,start):
    cash = D(8)
    events = [dict(kind='start',at=start,hour=start,symbol='',equity=cash,base=cash,decision='')]
    exits = {}
    out = dict(events=events,exits=exits,marks=0,missing=0,invalid=0,unresolved=0,
               outstanding_debit=D(0),remaining_cash=cash,problem='')
    with localcontext(prec=80) as ctx:
        ctx.traps[Inexact] = True
        for s in sales:
            symbol,decision = s['symbol'],s['decision']
            rule = rules[symbol]
            first, last = [datetime.fromisoformat(s[k]) for k in ('entry','exit')]
            assert first<=last<=first+72*HOUR and decision not in exits
            assert events[-1]['at']<=decision<s['entry']
            base = cash
            cash -= s['debit']
            assert cash>=0
            stop = s['buy']*D('.85')
            now = first
            try:
                while True:
                    hour = iso(now)
                    bar = bars.get((s['feed'],symbol,hour))
                    opening = field(bar,'open')
                    if now==first:
                        entry_open = opening
                        ticks, rest = divmod(opening*D('1.001'),rule['tick'])
                        if (ticks+int(rest!=0))*rule['tick']!=s['buy']:
                            raise ValueError('recorded purchase and opening disagree')
                    if now==last:
                        # A time sale or an opening gap ends exposure before any low.
                        if s['reason']=='stop' and opening>stop:
                            field(bar,'low')
                        sale = confirm(s,entry_open,bar,rule)
                        cash += s['credit']
                        assert cash == s['settled']
                        exits[decision] = sale
                        events.append(dict(kind='sale',at=sale['at'],hour=hour,symbol=symbol,
                                           equity=cash,base=cash,decision=decision))
                        break
                    if opening<=stop:
                        raise ValueError('opening stop before recorded exit')
                    low = field(bar,'low')
                    if low<=stop:
                        raise ValueError('stop touch before recorded exit')
                    close = field(bar,'close')
                    if low>min(opening,close):
                        raise ValueError('incoherent surviving hour')
                    net = mark(close,s['units'],rule,s['micro'])
                    events.append(dict(kind='mark',at=iso(now+HOUR),hour=hour,symbol=symbol,
                                       equity=cash+net,base=base,decision=decision))
                    out['marks'] += 1
                    now += HOUR
            except ValueError as exc:
                out['missing' if isinstance(exc,Missing) else 'invalid'] = 1
                out.update(problem=f"{s['feed']} {symbol} {hour} {exc}",unresolved=1,
                           outstanding_debit=s['debit'],remaining_cash=cash)
                return out
    out['remaining_cash'] = cash
    return out
