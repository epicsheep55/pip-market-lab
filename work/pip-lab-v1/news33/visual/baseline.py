"""Reproduce the pre-fix defect against the pinned copies, without any current output files."""
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
replay=run_path(str(HERE/'replay.py'))


def run():
    replay['api']['pinned']()
    observations=[replay['exercise'](w,HERE/'release',False) for w in (390,1366)]
    assert all(not case['matched'] and case['restored'] for item in observations for case in item['checks'].values())
    replay['api']['pinned']()
    receipt={'release':replay['api']['HASH'],'checks':observations}
    (HERE/'Baseline.json').write_bytes((json.dumps(receipt,indent=2)+'\n').encode('utf8'))
    print('Reproduced all six incorrect pre-fix displays in the released files.')


if __name__=='__main__':
    assert __debug__
    run()
