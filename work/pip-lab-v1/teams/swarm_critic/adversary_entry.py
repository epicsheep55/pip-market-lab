"""Launch the sealed checker with explicit isolated local imports."""
from pathlib import Path
import sys
root=Path(__file__).resolve().parent
if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
    raise SystemExit('Python 3.12 -B -I -S required')
sys.path.insert(0,str(root))
from adversary_check import run
run(sys.argv[1])
