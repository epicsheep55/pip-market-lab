"""Synthetic checks only, before primary replay."""
import datetime as dt
from fractions import Fraction as F
from replay import STAKE, START, settled, series, replay, drawdown


def controls():
    epoch=dt.date(2024,1,1)
    def fake(seq,mode="sma"):
        obs=[(epoch+dt.timedelta(days=n),F(o),F(max(o,c)),F(l),F(c),sig)
             for n,(o,l,c,sig) in enumerate(seq)]
        return replay(obs,2024,"standard",mode)
    def trend(final):
        closes=[100]*50+[101,final]
        return series([(epoch+dt.timedelta(days=i),c,c,c,c) for i,c in enumerate(closes)])
    assert trend(100)[0][-1]==trend(50)[0][-1]=="up"
    equal=series([(epoch+dt.timedelta(days=i),12,12,12,12) for i in range(52)])
    assert equal[0][-1]=="flat"
    buy=(100,92,105,"up")
    flat=(105,103,106,"flat")
    down=(110,72,81,"down")
    a,b,c=fake([buy,flat,down])
    assert a["exits"]["cross"]==1 and b[0]["exit_px"]=="110" and a["closed"]==1
    assert c[0][8]==START and c[0][7]!=START and c[-1][7]==c[-1][8]==a["ending"]
    assert a["net"]==int(STAKE*110*998**2//(100*1000**2))-STAKE-6200
    assert a["net_without_best"]==0
    a,b,c=fake([buy,(80,68,75,"down"),flat])
    assert b[0]["reason"]=="gap" and b[0]["exit_px"]=="80" and a["price_breach"]==1
    assert a["net_without_best"]==a["net"]
    a,b,c=fake([(100,85,110,"up"),flat])
    assert b[0]["reason"]=="stop" and b[0]["exit_px"]=="85" and a["net_breach"]==1
    assert a["closed"]==1 and a["price_breach"]==0 and a["held_at_close_days"]==0
    a,b,c=fake([buy,(85,70,75,"down")])
    assert b[0]["reason"]=="stop" and b[0]["exit_px"]=="85"
    a,b,c=fake([buy,(110,80,106,"flat")])
    assert b[0]["reason"]=="stop" and b[0]["exit_px"]=="85"
    a,b,c=fake([buy,(110,80,106,"flat")],"hold")
    assert b[0]["reason"]=="end" and b[0]["exit_px"]=="106"
    a,b,c=fake([flat,buy])
    assert b[0]["reason"]=="end" and b[0]["exit_px"]=="105"
    a,b,c=fake([flat,down])
    assert a["closed"]==0 and a["ending"]==START
    a,b,c=fake([(100,60,105,"up")]*25)
    assert a["denied"]>0 and a["closed"]+a["denied"]==25
    d=drawdown([("a",7_000_000),("b",8_000_000),("c",7_000_000)])
    assert d==dict(peak_day="initial",peak=START,trough_day="a",trough=7_000_000,
                   recovery="b",signed_percent=-12.5)
    assert drawdown([("a",START),("b",START-1)])["recovery"] is None
    return "signal lag, equality, scheduled and terminal sales, gap, stops, hold, exposure, cap, fees, drawdown and best-win deletion"
