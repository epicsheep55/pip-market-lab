"""PIP-463 draft only. One gate per RugCheck host on one event loop. No transport."""
from __future__ import annotations
import asyncio
from email.utils import parsedate_to_datetime, format_datetime
import math
import re


def _time(t):
    return type(t) in (int,float) and 0<=t<math.inf


class Gate:
    def __init__(self):
        self.blocked=False
        self.current=None

    def begin(self,order,started,scan_deadline):
        order=tuple(order)
        if (self.current is not None or not order or any(type(i) is not int or i<0 for i in order)
                or len(set(order))!=len(order) or not _time(started) or not _time(scan_deadline)):
            raise ValueError('Invalid or overlapping RugCheck cohort')
        self.current=Round(self,order,started,min(started+5.,scan_deadline))
        return self.current


class Round:
    def __init__(self,gate,order,start,deadline):
        self.gate=gate
        self.order=order
        self.started=start
        self.deadline=deadline
        self.status={}
        self.spent=False
        self.ready=asyncio.Event()

    def check(self):
        if self.gate.current is not self:
            raise ValueError('Inactive cohort')

    def record(self,index,status):
        self.check()
        if (type(index) is not int or index not in self.order or index in self.status
                or type(status) is not str or not status):
            raise ValueError('Unexpected first response')
        self.status[index]=status
        if len(self.status)==len(self.order):
            self.ready.set()

    def claim(self,index,now,cooldown_until):
        self.check()
        # Synchronous reservation occurs before making any second request.
        if (type(index) is not int or index!=self.order[0] or self.spent or self.gate.blocked
                or not _time(now) or not self.started<=now<self.deadline
                or not _time(cooldown_until) or cooldown_until>now
                or not self.ready.is_set() or self.status.get(index)!='ConnectTimeout'
                or not set(self.status.values())<={'OK','ConnectTimeout'}):
            return 0.
        self.gate.blocked=True
        self.spent=True
        return self.deadline-now

    def finish(self):
        self.check()
        # A retry can never rearm itself. A clean ordinary read on a later scan can.
        if (not self.spent and self.ready.is_set() and 'OK' in self.status.values()
                and set(self.status.values())<={'OK','ConnectTimeout'}):
            self.gate.blocked=False
        self.gate.current=None
        self.ready.set()


def verified_stamp(dates,ages,now):
    """Retry-only raw-header guard to apply before reducing data to a result triple."""
    if (not _time(now) or type(dates) not in (list,tuple)
            or type(ages) not in (list,tuple) or len(dates)!=1 or len(ages)>1):
        return None
    if ages and (type(ages[0]) is not str or not re.fullmatch('[0-9]{1,16}',ages[0])):
        return None
    try:
        if type(dates[0]) is not str:
            return None
        parsed=parsedate_to_datetime(dates[0])
        if parsed.tzinfo is None or format_datetime(parsed,usegmt=True)!=dates[0]:
            return None
        date=parsed.timestamp()
        age=int(ages[0]) if ages else 0
    except (TypeError,ValueError,OverflowError,OSError):
        return None
    stamp=min(date,now-age)
    return stamp if 0<=now-date and 0<=now-stamp<=600 and stamp>0 else None


async def retry(round_,index,mint,first,second,*,cooldown,wall_time,clock=None,timeout_at=None):
    """Synthetic integration seam for inspection, never rerun the whole inspection.

    Every first response goes through this function. 'second' must be bound to
    the identical host and mint, the existing guarded _fetch and the two
    original Date/Age lists tied to that response. No cached fallback.
    The clock and timeout share one monotonic epoch.
    """
    if clock is None:
        clock=asyncio.get_running_loop().time
    timeout_at=timeout_at or asyncio.timeout_at
    data,at,status=first
    if status=='OK' and (type(data) is not dict or data.get('mint')!=mint or not _time(at)
                         or not 0<=wall_time()-at<=600):
        status='invalid report'
    if status!='OK' and (data is not None or at is not None):
        status='inconsistent response'
    round_.record(index,status)
    if status!=first[2]:
        return None,None,status
    if (index!=round_.order[0] or status!='ConnectTimeout' or round_.gate.blocked
            or not mint or clock()>=round_.deadline):
        return first
    try:
        async with timeout_at(round_.deadline):
            await round_.ready.wait()
            if not round_.claim(index,clock(),cooldown()):
                return first
            # All response status, size, parser and access controls remain in force.
            value,stamp,state,dates,ages=await second()
            now=wall_time()
            raw=verified_stamp(dates,ages,now)
            if (clock()>=round_.deadline or state!='OK' or type(value) is not dict
                    or value.get('mint')!=mint or not _time(stamp) or raw is None
                    or not 0<=now-stamp<=600):
                return first
            return value,min(raw,stamp),state
    except TimeoutError:
        return first
