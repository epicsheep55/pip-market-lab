"""One explicit, fully local US equity market snapshot or historical comparison."""
import argparse
import json
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import source, scanner, replay

def run(args=None):
    p=argparse.ArgumentParser(allow_abbrev=False,description=__doc__)
    p.add_argument('command',choices=['scan','test'])
    p.add_argument('--file',required=True,help='Local CSV under lab multi_asset or stock_daily/fixtures')
    p.add_argument('--sha256',required=True,help='Exact lowercase SHA-256 supplied with the verified file')
    p.add_argument('--as-of',required=True,help='Last US market session, YYYY-MM-DD')
    p.add_argument('--compact',action='store_true',help='Print one line of JSON')
    o=p.parse_args(args)
    try:
        a=source.load(o.file,o.sha256,o.as_of)
        value=(scanner.scan if o.command=='scan' else replay.score)(a)
        print(json.dumps(value,allow_nan=False,ensure_ascii=True,indent=None if o.compact else 2))
        return 0
    except (ValueError,OSError,ArithmeticError,RuntimeError) as e:
        reason=str(e) if type(e) is ValueError else 'Input unavailable or calculation failed safely'
        print(json.dumps({'status':'withheld','reason':reason,'kind':o.command,'actions':0},ensure_ascii=True))
        return 2

if __name__=='__main__':
    raise SystemExit(run())
