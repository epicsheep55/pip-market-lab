"""Public entry point for invented frames. No real use or data retrieval."""
from hashlib import sha256
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
SOURCE=HERE/'validated.py'
assert sha256(SOURCE.read_bytes()).hexdigest()=='22fce0433550d555be6c5bbff5e0d6a8659287c896e17dad0249a34c9407796a'
V=runpy.run_path(str(SOURCE))
seal,require,admissible=V['seal'],V['require'],V['admissible']
SYMBOLS,FEEDS,END,BLOCK=(V[k] for k in ('SYMBOLS','FEEDS','END','BLOCK'))
JOURNAL=tuple('review/'+str(d) for d in range(0,END,6))+('decisions','bookings')


def verify_export(data,trusted,root):
    """For a retained record, root must be the separate observer's original receipt."""
    require(type(trusted) is dict and set(trusted)==set(JOURNAL),'receipt coverage')
    require(type(root) is str and seal(trusted)==root,'receipt archive differs from observer')
    require(type(data) is dict and type(data.get('reviews')) is list
            and len(data['reviews'])==END//6,'incomplete review set')
    for key,row in zip(JOURNAL[:-2],data['reviews'],strict=True):
        require(trusted[key]==seal(row),'review mismatch '+key)
    return V['verify_export'](data,trusted)


def challenge(frames,*,synthetic,observe=None):
    """Observe each decision before reading more. Real custody is outside this test."""
    trusted={}
    def observe_once(name,pin):
        require(len(trusted)<len(JOURNAL) and name==JOURNAL[len(trusted)],'receipt out of sequence')
        trusted[name]=pin
        if observe is not None:
            observe(name,pin)
    data=V['challenge'](frames,synthetic=synthetic,observe=observe_once)
    if data['withheld']:
        require(data['result'] is None and len(trusted)==len(data['reviews']),'incorrect withholding')
    else:
        verify_export(data,trusted,seal(trusted))
    return data
