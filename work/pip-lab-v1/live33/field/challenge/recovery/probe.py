"""Synthetic Windows file-move rehearsal only. No installer, app path, or live data."""
from pathlib import Path
from hashlib import sha256
from contextlib import contextmanager
import ctypes,ctypes.wintypes as w,json,msvcrt,os,stat,sys

HERE=Path(__file__).resolve().parent
if not (os.name=='nt' and sys.flags.isolated and sys.dont_write_bytecode
        and sys.flags.no_site and sys.version_info[:2]==(3,12) and __debug__):
    raise RuntimeError('Only the offline Windows Python 3.12 test harness is supported.')
TARGET='source.dat'
PENDING='source.pending'
LOG='ticket.json'
K=ctypes.WinDLL('kernel32',use_last_error=True)
K.CreateFileW.restype=w.HANDLE
K.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE]
K.SetFileInformationByHandle.restype=w.BOOL
K.SetFileInformationByHandle.argtypes=[w.HANDLE,ctypes.c_int,w.LPVOID,w.DWORD]
K.CloseHandle.restype=w.BOOL
K.CloseHandle.argtypes=[w.HANDLE]

def require(x):
    if not x:raise ValueError('Synthetic folder, file identity, or receipt mismatch')

def folder_ok(folder):
    require(type(folder)==type(HERE) and folder.parent in (HERE/'cases',HERE/'reference',HERE/'critic'))
    require(folder==folder.resolve(strict=True) and folder.is_dir() and not folder.is_junction())
    st=folder.stat()
    require(st.st_ino!=0)
    return [st.st_dev,st.st_ino,st.st_birthtime_ns]

def absent(path):
    try:path.lstat()
    except FileNotFoundError:return True
    return False

def index(st):
    require(stat.S_ISREG(st.st_mode) and st.st_ino and st.st_nlink==1 and
            0<st.st_size<=4096 and not (st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT))
    return [st.st_dev,st.st_ino,st.st_birthtime_ns,st.st_mtime_ns,st.st_size]

def encode(value):
    return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode('ascii')

def body(folder):
    require(folder_ok(folder))
    require(absent(folder/PENDING))
    p=folder/TARGET
    idx=index(p.lstat())
    content=p.read_bytes()
    require(len(content)==idx[-1] and index(p.lstat())==idx)
    return dict(target=TARGET,pending=PENDING,directory=folder_ok(folder),file=idx,sha=sha256(content).hexdigest())

def capture(folder):
    folder_ok(folder)
    require(absent(folder/LOG))
    ticket=body(folder)
    ticket['seal']=sha256(encode(ticket)).hexdigest()
    with (folder/LOG).open('xb') as f:
        f.write(encode(ticket))
        f.flush()
        os.fsync(f.fileno())
    require(assess(folder)=='ready')
    return ticket

def saved(folder):
    directory=folder_ok(folder)
    p=folder/LOG
    first=index(p.lstat())
    text=p.read_bytes()
    require(index(p.lstat())==first)
    ticket=json.loads(text)
    require(type(ticket) is dict and set(ticket)=={'target','pending','directory','file','sha','seal'})
    require(encode(ticket)==text and ticket['target']==TARGET and ticket['pending']==PENDING and ticket['directory']==directory)
    digest=ticket.pop('seal')
    require(digest==sha256(encode(ticket)).hexdigest())
    return ticket

def state(folder,ticket):
    for status,a,b in [('ready',TARGET,PENDING),('pending',PENDING,TARGET)]:
        p=folder/a
        if absent(folder/b) and not absent(p):
            require(index(p.lstat())==ticket['file'])
            require(sha256(p.read_bytes()).hexdigest()==ticket['sha'])
            require(index(p.lstat())==ticket['file'] and absent(folder/b))
            return status
    return 'hold'

def assess(folder):
    try:
        t=saved(folder)
        status=state(folder,t)
        require(t==saved(folder))
        return status
    except (OSError,ValueError,TypeError,RecursionError):return 'hold'

@contextmanager
def held(path,t):
    # Keep the source object open through the operation. No delete/write sharing.
    require(path.name in (TARGET,PENDING) and folder_ok(path.parent)==t['directory'])
    require(index(path.lstat())==t['file'])
    h=K.CreateFileW(str(path),0x80000000|0x10000,0,None,3,0x00200000,None)
    if h==w.HANDLE(-1).value:raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd=msvcrt.open_osfhandle(h,os.O_RDONLY|os.O_BINARY)
    except BaseException:
        K.CloseHandle(h)
        raise
    with os.fdopen(fd,'rb') as stream:
        require(index(os.fstat(fd))==t['file'])
        require(sha256(stream.read(4097)).hexdigest()==t['sha'])
        require(index(os.fstat(fd))==t['file'])
        yield h

def move_handle(handle,dest):
    require(dest.name in (TARGET,PENDING) and folder_ok(dest.parent))
    text=str(dest)
    n=len(text.encode('utf-16-le'))
    class Rename(ctypes.Structure):
        _fields_=[('flags',w.DWORD),('root',w.HANDLE),('length',w.DWORD),('name',w.WCHAR*(n//2+1))]
    data=Rename(0,None,n,text)  # Flags zero explicitly forbids replacing any destination.
    if not K.SetFileInformationByHandle(handle,3,ctypes.byref(data),ctypes.sizeof(data)):
        raise ctypes.WinError(ctypes.get_last_error())

def attempt(folder,forward,hook):
    src,dst,needed,done=(TARGET,PENDING,'ready','pending') if forward else (PENDING,TARGET,'pending','ready')
    try:
        ticket=saved(folder)
        status=state(folder,ticket)
        if status!=needed:return status
        if hook:hook('before_move')
        require(saved(folder)==ticket and absent(folder/dst))
        with held(folder/src,ticket) as handle:
            require(saved(folder)==ticket and absent(folder/dst))
            move_handle(handle,folder/dst)
        if hook:hook('after_move')
        require(saved(folder)==ticket and state(folder,ticket)==done)
        return done
    except (OSError,ValueError,TypeError,RecursionError):return 'hold'

def displace(folder,hook=None):
    return attempt(folder,True,hook)

def recover(folder,hook=None):
    return attempt(folder,False,hook)
