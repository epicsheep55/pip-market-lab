"""US equity sessions 2014 to 2026 including mourning closures. Early closes remain."""
from datetime import date,timedelta
GOOD=('0418','0403','0325','0414','0330','0419','0410','0402','0415','0407','0329','0418','0403')
def dates(lo=date(2014,1,1),hi=date(2026,12,28)):
    if not date(2014,1,1)<=lo<=hi<=date(2026,12,31):raise ValueError("calendar range")
    days=set([date(2018,12,5), date(2025,1,9)])
    for y in range(lo.year,hi.year+1):
        days.add(date.fromisoformat(str(y)+GOOD[y-2014]))
        for m,j in [(1,1),(7,4),(12,25)]+([(6,19)]if y>=2022 else []):
            d=date(y,m,j)
            if d.weekday()==5 and m!=1:d-=timedelta(1)
            if d.weekday()==6:d+=timedelta(1)
            days.add(d)
        for m,j,w in [(1,15,0),(2,15,0),(5,25,0),(9,1,0),(11,22,3)]:
            d=date(y,m,j)
            days.add(d+timedelta((w-d.weekday())%7))
    return [d for i in range((hi-lo).days+1)if (d:=lo+timedelta(i)).weekday()<5 and d not in days]
def endpoints(seq):
    official=dates(seq[0],date(seq[-1].year,12,31))
    if list(seq)!=official[:len(seq)]:raise ValueError("session gap")
    return [i for i in range(len(seq)) if i+1==len(official) or seq[i].month!=official[i+1].month]
if __name__=='__main__':
    a=dates()
    print(len(a),len(endpoints(a)),a[0],a[points[-1]] if (points:=endpoints(a)) else None,a[-1])
