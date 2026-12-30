"""Simulate one 18-second Windows delay on optional HTML only. Temporary states, no process or wallet."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys,os,time,tempfile,threading,json
ROOT=Path(__file__).resolve().parent
NAME={'control':'pip-route-diagnostic-preview','candidate':'pip-report-isolation-preview'}[sys.argv[1]]
sys.path.insert(0,str(ROOT.parent/NAME))
from core import supervisor as sv,guardian as guard
from core.storage import read
assert Path(sv.__file__).resolve().is_relative_to(ROOT.parent/NAME)
def run():
    with tempfile.TemporaryDirectory()as loc:
        scope=Path(loc);monitor=guard.Guardian(scope)
        monitor.guardian_id='case';writer=sv.Supervisor(scope,watch=True,guardian_id='case')
        writer.parent=SimpleNamespace(pid=os.getpid());writer.run_id='model'
        monitor.process=SimpleNamespace(pid=os.getpid(),is_alive=lambda:True,join=lambda d:time.sleep(d))
        ticks=[];times=[];start=time.monotonic();calls=[];fired=threading.Event()
        def hang(path,data):
            assert path==scope/'report.html'
            calls.append(data)
            if not fired.is_set():
                fired.set();time.sleep(18)
        def send():
            context=writer._reporting()if sys.argv[1]=='candidate'else nullcontext()
            with context:
                for j in range(20):
                    if time.monotonic()-start>=22:break
                    st={'run_id':writer.run_id,'cycle':j+1}
                    writer._beat('running','test',status=st)
                    times.append(time.monotonic()-start)
                    time.sleep(sv.HEARTBEAT)
                (scope/'STOP').touch()
        orig=guard.read
        def observe(path):
            r=orig(path);ticks.append(r.get('at'));return r
        with patch.object(sv,'write_text',hang),patch('dashboard.report.report_html',lambda s,*_:str(s['cycle'])),patch.object(guard,'read',observe):
            sender=threading.Thread(target=send)
            sender.start();assert fired.wait(4)
            note=monitor._monitor()
            sender.join(30)
            assert not sender.is_alive()
        observed=len(set(t for t in ticks if t))
        out=dict(build=NAME,response=note,pulses_seen=observed,finished=len(times),pages=calls,seconds=time.monotonic()-start,
                 peak_delay=max([times[0]]+[b-a for a,b in zip(times,times[1:])]),timeout=guard.SILENCE,interval=sv.HEARTBEAT)
        print(out)
        (ROOT/('pause-'+sys.argv[1]+'.json')).write_text(json.dumps(out,sort_keys=True),encoding='utf-8')
        assert not any('wallet'in p.name for p in scope.glob('*'))
        if sys.argv[1]=='control':assert 'heartbeat expired'in note and observed==1
        else:assert note=='Stopped by request'and observed>=9 and max(times)>19 and out['peak_delay']<5
if __name__=='__main__':run()

