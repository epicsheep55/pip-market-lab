"""Exact UTC session labels for the two named US benchmark dates. No live input."""
from datetime import date
import re

STAMP=re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})T([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])(?:\.([0-9]{1,9}))?Z")
DATES=("2026-12-30","2026-12-31")
NS=1_000_000_000
OPEN=(14*60+30)*60*NS
CLOSE=21*3600*NS


def _stamp(value):
    m=STAMP.fullmatch(value) if type(value) is str and len(value)<=30 else None
    if m is None:
        raise ValueError("explicit_utc_timestamp_required")
    day,h,mn,s,fract=m.groups()
    try:
        base=date.fromisoformat(day).toordinal()*86_400*NS
    except ValueError:
        raise ValueError("bad_date") from None
    intra=(int(h)*3600+int(mn)*60+int(s))*NS+int((fract or "").ljust(9,"0"))
    return day,base,intra


def classify(event_utc,received_utc,as_of_utc):
    """Order three independent clocks and label the event against its own US core window."""
    day,zero,offset=_stamp(event_utc)
    event=zero+offset
    receipt=sum(_stamp(received_utc)[1:])
    cutoff=sum(_stamp(as_of_utc)[1:])
    if not event<=receipt<=cutoff:
        raise ValueError("clock_order")
    if day not in DATES:
        state="outside_scope"
    elif offset==CLOSE:
        state="at_close"
    elif not OPEN<=offset<CLOSE:
        state="outside_regular"
    elif receipt>=zero+CLOSE:
        state="late_receipt"
    elif cutoff>=zero+CLOSE:
        state="session_ended"
    else:
        state="same_regular_session"
    return dict(state=state,
                regular_open_utc=day+"T14:30:00Z" if day in DATES else None,
                regular_end_utc=day+"T21:00:00Z" if day in DATES else None,
                event_age_at_receipt_ns=receipt-event,event_age_ns=cutoff-event,
                feed_delay_ns=None,official_close=False,tradable=False,
                freshness_verified=False,orders=0,research_only=True)
