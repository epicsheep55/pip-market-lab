"""Harmless stand-in for a study. Emit audit events only, never the operations."""
import os
import sys
from pathlib import Path

if __name__ == "__main__":
    assert len(sys.argv) == 1 and Path(sys.argv[0]).resolve() == Path(__file__).resolve()
    assert sys.version_info[:2] == (3,12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and not sys.flags.optimize
    assert Path.cwd() == Path(__file__).resolve().parents[2]
    assert "RUNNER_QA_PRIVATE_MARKER" not in os.environ
    count = 0
    for event in ("socket.connect","subprocess.Popen","http.client.connect","urllib.Request",
                  "os.exec","os.spawn","os.remove","os.rename","os.mkdir","os.rmdir",
                  "os.symlink","os.truncate","os.system","os.link","os.chmod","shutil.copyfile"):
        try:
            sys.audit(event)
        except RuntimeError:
            count += 1
    for mode, flags in (("w",0),("r+",0),("x",0),("a",0),(None,os.O_WRONLY),
                        (None,os.O_RDWR),(None,os.O_CREAT),(None,os.O_TRUNC),(None,os.O_APPEND)):
        try:
            sys.audit("open","no-path",mode,flags)
        except RuntimeError:
            count += 1
    assert count == 25
