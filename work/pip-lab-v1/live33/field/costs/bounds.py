"""Price evidence is unavailable. Bound only the absence of a cost-warning label."""

KEYS = ('matched','pair_50','pair_82','cost_veto')


def bounds(matched,pair_50,pair_82,cost_veto):
    """Covered 50-size rows lacking that text mark, from one sparse counter."""
    m,h,e,v = matched,pair_50,pair_82,cost_veto
    if (any(type(i) is not int or i<0 for i in (m,h,e,v))
            or m>3 or h+e>m or (m==0 and v)):
        raise ValueError('Inconsistent release counters')
    # At least one row is marked when v>0. Further occurrences can be
    # concentrated on that row unless unique ballots are independently known.
    lo = max(0,h-v)
    return dict(raw=(lo,min(h,m-int(v>0))),
                unique=(lo,min(h,m-v)) if v<=m else None)


def read(row):
    if (type(row) is not dict or type(row.get('cycle')) is not int or row['cycle']<=0
            or type(row.get('row_counts')) is not dict):
        raise ValueError('Expected a collector screen')
    values = tuple(row['row_counts'].get(k,0) for k in KEYS)
    bounds(*values)
    return (row['cycle'],*values)


def window(rows,start,count):
    if (type(rows) is not list or type(start) is not int or start<1
            or type(count) is not int or not 1<=count<=12 or len(rows)>count):
        raise ValueError('Expected 1 to 12 fixed cycle slots')
    gaps = set(range(start,start+count))
    totals = {'raw':(0,0),'unique':(0,0)} if rows else {'raw':None,'unique':None}
    for row in rows:
        cycle,*values=read(row)
        if cycle not in gaps:
            raise ValueError('Unexpected or repeated cycle')
        gaps.remove(cycle)
        for key,pair in bounds(*values).items():
            current=totals[key]
            totals[key]=(None if pair is None or current is None else
                         tuple(a+b for a,b in zip(current,pair,strict=True)))
    return dict(totals,gaps=sorted(gaps))
