"""Execute parser-only synthetic controls in a disposable, offline interpreter."""
import asyncio
import json
import runpy
from pathlib import Path
import selectors
import sys
import time

HERE=Path(__file__).resolve().parent
if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
    raise RuntimeError('Use Python 3.12 -B -I')


def no_io(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.spawn','os.mkdir','os.remove','os.rename'):
        raise PermissionError('offline check')
    if event=='open' and len(args)>1 and isinstance(args[1],str) and any(x in args[1] for x in 'wax+'):
        raise PermissionError('read only')


class Loop(asyncio.SelectorEventLoop):
    def __init__(self):
        selector=selectors.SelectSelector()
        def idle(timeout=None):
            if timeout is None: raise RuntimeError('no runnable jobs')
            if timeout: time.sleep(timeout)
            return []
        selector.select=idle
        super().__init__(selector)

    def _make_self_pipe(self):
        pass

    def _close_self_pipe(self):
        pass


def check():
    sys.addaudithook(no_io)
    module=runpy.run_path(str(HERE.parents[1]/'operator/study/release.py'),run_name='offline_release')
    inventory=runpy.run_path(str(HERE/'sources.py'))['check'](module)
    critic=runpy.run_path(str(HERE/'critic/challenge.py'))['check'](module)
    with asyncio.Runner(loop_factory=Loop) as runner:
        proof=runner.run(runpy.run_path(str(HERE/'probes.py'))['check'](module,inventory))
    return dict(inventory=inventory,critic=critic,diagnostic=proof)


if __name__=='__main__':
    print(json.dumps(check(),sort_keys=True))
