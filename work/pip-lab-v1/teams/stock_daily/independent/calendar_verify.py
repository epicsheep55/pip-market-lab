"""No imported calendar code other than our sealed independent implementation."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify import *
from challenge import SCOPE

def main():
    audit(SCOPE)
    source=(ROOT.parent / 'calendar_check' / 'Calendar.json').read_bytes()
    shared=json.loads(source)
    d0,d1=day(shared['start']),day(shared['end'])
    days=range_dates(d0,d1)
    dates_hash=digest(''.join(f'{d}\n' for d in days).encode('ascii'))
    need(len(days)==shared['sessions']==8053,'number')
    need(dict(Counter(str(d.year) for d in days))==shared['annually'],'years')
    need(dates_hash==shared['session_yyyy_mm_dd_lf_sha256'],'daily chronology')
    result=dict(validator=digest(Path(__file__).read_bytes()),preflight=SCOPE,
                reference=digest(source),first=str(days[0]),last=str(days[-1]),
                sessions=len(days),dates_sha256=dates_hash,external_calendar=False,
                same=True)
    print('agreed',len(days),save(ROOT/'CalendarProof.json',encode(result)))


if __name__ == '__main__':
    main()
