"""Offline artifact. Run with Python 3.12 -B -I -S."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from proof import *
import book,earlier
require_env()
pin('Frozen.json')
reference={'primary':book.score(),'small':earlier.small(),'earlier':earlier.older(),'moving':earlier.moving(),'ceiling':earlier.bounds()}
pin('Frozen.json')
reference['checks']=dict(indicators)
reference['source']=sha(raw(HERE/'Frozen.json'))
print(indicators)
save('Reference.json',reference)
