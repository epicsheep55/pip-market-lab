"""Isolated lifecycle regression. No application imports, processes, threads, sockets or application data."""
from __future__ import annotations
import ast
import builtins
from contextlib import ExitStack, contextmanager, nullcontext, suppress
from io import BytesIO
from pathlib import Path, PurePosixPath
from types import SimpleNamespace as Box
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2] / "operator/trial01"
def source(rel):
    return (ROOT / rel).read_text(encoding="utf-8-sig")

def functions(rel, *names):
    selected = [n for n in ast.walk(ast.parse(source(rel))) if isinstance(n, ast.FunctionDef) and n.name in names]
    assert sorted(a.name for a in selected) == sorted(names)
    return selected

def isolate(nodes, **data):
    # No imports, native resource access or state paths in the evaluated scope.
    data["__builtins__"] = {k:getattr(builtins,k) for k in
        "type isinstance int float bool str len range min max OSError RuntimeError ValueError TypeError Exception ConnectionError TimeoutError KeyboardInterrupt".split()}
    exec(compile(ast.Module(body=nodes,type_ignores=[]), "<trial01 selection>", "exec"), data)
    return data

def guardian_lifetime(*, unavailable=False, stopped=False):
    events=[]
    stop=Box(active=stopped)
    stop.exists=lambda:stop.active
    guard=Box(state=PurePosixPath("/synthetic"), stop_path=stop,
              disarm_path=Box(touch=lambda:events.append("disarm")), watch_spot=False,process=None,
              _beat=lambda state,*args:events.append(state),
              _spawn=lambda:events.append("new supervisor"),
              _recover=lambda *_:events.append("retry"))
    def monitor():
        if events.count("new supervisor")==2:
            stop.active=True
        return "synthetic exit"
    guard._monitor=monitor
    @contextmanager
    def display(_state):
        events.append("attempt")
        if unavailable:
            raise OSError("synthetic unavailable")
        events.append("opened")
        try:
            yield 8765
        finally:
            events.append("closed")
    scope=isolate(functions("core/guardian.py","run","_loop"), exclusive=lambda _:nullcontext(),
                  locked=lambda _:False,time=Box(monotonic=lambda:0),ExitStack=ExitStack,
                  suppress=suppress,serve_dashboard=display,HEALTHY_RUN=300,
                  finish_owned=lambda *args,**kwargs:events.append("finished"))
    guard._loop=lambda:scope["_loop"](guard)
    scope["run"](guard,preserve_stop=True)
    if stopped:
        assert events==["disarm","stopped"],events
        return
    assert events.count("attempt")==1 and events.count("new supervisor")==2
    assert events.count("retry")==1 and events[-1]=="stopped"
    if unavailable:
        assert "opened" not in events and "closed" not in events
    else:
        assert events.count("opened")==events.count("closed")==1
        assert events.index("opened")<events.index("retry")<events.index("closed")<events.index("finished")

def ports():
    # No thread or listener can start. Only the branch outcomes are modeled.
    events=[]
    class FakeServer:
        def __init__(self,address,_handler):
            self.server_port=address[1]
            if self.server_port!=8766:raise OSError("busy")
        def __enter__(self):return self
        def __exit__(self,*_):events.append("closed")
        def serve_forever(self):raise AssertionError("must not execute a server")
        def shutdown(self):events.append("shutdown")
    def fake_thread(**kw):
        assert kw["daemon"] is True
        return Box(start=lambda:events.append("start"),join=lambda timeout:events.append("joined"))
    scope=isolate(functions("dashboard/server.py","serve_dashboard"),contextmanager=contextmanager,
                  threading=Box(Thread=fake_thread),DashboardServer=FakeServer,
                  os=Box(getpid=lambda:13),handler=lambda _state:None,
                  write=lambda _dest,payload:events.append(payload))
    path=PurePosixPath("/synthetic")
    with scope["serve_dashboard"](path,ports=[8765,8766]) as port:
        assert port==8766 and events==["start",{"port":8766,"pid":13}]
    assert events[-3:]==["shutdown","joined","closed"]
    events.clear()
    with scope["serve_dashboard"](path,ports=[8765,8767]) as port:
        assert port is None and events==[{"port":None,"pid":13}]

def discovery():
    now=1800000000
    g=dict(at=now,state="running",pid=13,supervisor_pid=14,guardian_id="A")
    s=dict(at=now,state="running",pid=14,guardian_pid=13,guardian_id="A")
    ui=dict(port=8766,pid=13)
    records={}
    nodes=functions("dashboard/health.py","positive_pid","fresh","guarded","guardian_matches")
    nodes+=functions("dashboard/server.py","dashboard_url")
    scope=isolate(nodes,read=lambda p:records[p.name],time=Box(time=lambda:now))
    def visible(guard=g,supervisor=s,owner=ui):
        records.update({"guardian.json":guard,"supervisor.json":supervisor,"ui.json":owner})
        return scope["dashboard_url"](PurePosixPath("/synthetic")) is not None
    assert visible() and visible(supervisor=s|{"state":"restarting"})
    assert not visible(guard=g|{"state":"restarting"})
    assert not visible(guard=g|{"guardian_id":"previous"})
    assert not visible(guard=g|{"at":now-31})
    assert not visible(supervisor=s|{"at":now-31})
    assert not visible(owner=ui|{"pid":14})
    assert not visible(owner=ui|{"port":None})
    assert visible(guard=g|{"supervisor_pid":15,"guardian_id":"B"},supervisor=s|{"pid":15,"guardian_id":"B"})

def passive_assets():
    # Execute only the asset branch on an in-memory request-shaped object.
    content=Box(value=b"first bundle")
    class VirtualWeb:
        def __truediv__(self,name):
            assert name=="app.js"
            return Box(read_bytes=lambda:content.value)
    scope=isolate(functions("dashboard/server.py","do_GET"),WEB=VirtualWeb(),
                  ASSETS={"/app.js":("app.js","text/javascript")},CSP="synthetic",urlsplit=urlsplit)
    def get_asset():
        headers={}
        reply=Box(server=Box(server_port=8766),headers={"Host":"localhost:8766"},
                  path="/app.js",send_response=lambda status:headers.update(status=status),
                  send_header=headers.__setitem__,end_headers=lambda:None,wfile=BytesIO())
        scope["do_GET"](reply)
        assert headers["status"]==200 and headers["Cache-Control"]=="no-store"
        return reply.wfile.getvalue()
    opened=get_asset()
    content.value=b"replacement bundle"
    assert get_asset()==b"replacement bundle" and opened==b"first bundle"
    assert 'src="/app.js"' in source("dashboard/web/index.html")
    js=source("dashboard/web/app.js")
    assert "await getJSON('status')" in js and "location.reload(" not in js
    supervisor=source("core/supervisor.py")
    assert "serve_dashboard" not in supervisor
    assert "self._disarm()" in supervisor
    launch=source("main.py")
    assert launch.index("if _scanner_ready():")<launch.index("child = subprocess.Popen")
    in_stop=launch[launch.index("def stop()"):launch.index("def stop()")+540]
    assert in_stop.index('"DISARM"')<in_stop.index('"STOP"')

if __name__=="__main__":
    guardian_lifetime()
    guardian_lifetime(unavailable=True)
    guardian_lifetime(stopped=True)
    ports()
    discovery()
    passive_assets()
    print("PASS: guardian retry, unavailable dashboard, preserved stop, port selection, discovery and static bundle refresh")
