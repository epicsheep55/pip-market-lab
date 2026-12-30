"""Pip's separate, read-only GMGN credential. Never reads a trading wallet.

The Windows DPAPI blob is bound to this profile. A process running as this
Windows user can still read the key. Use a query-only permission at the source.
"""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import tempfile

from core.storage import replace_file

PORTAL = "https://gmgn.ai/ai?chain=sol&tab=api_management"
_managed = False


def directory():
    return Path(os.environ["LOCALAPPDATA"]) / "PipMarketLab" / "research"


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.c_void_p)]


def _dpapi(src: bytes, *, decrypt=False) -> bytes:
    if os.name != "nt" or not isinstance(src, bytes) or not 0 < len(src) <= 16_384:
        raise ValueError("Windows profile protection unavailable")
    dll = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    release = kernel.LocalFree
    release.argtypes, release.restype = [ctypes.c_void_p], ctypes.c_void_p
    func = dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    func.restype = wintypes.BOOL
    func.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
                     ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    memory = ctypes.create_string_buffer(src)
    arg, out = _Blob(len(src), ctypes.addressof(memory)), _Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN, current user only. Never use machine scope.
        if not func(ctypes.byref(arg), None, None, None, None, 1, ctypes.byref(out)):
            raise OSError("Windows user protection failed")
        if not out.pbData or not 0 < out.cbData <= 16_384:
            raise OSError("Invalid Windows profile data")
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.memset(ctypes.addressof(memory), 0, len(src))
        if out.pbData:
            ctypes.memset(out.pbData, 0, out.cbData)
            release(out.pbData)


def _atomic(path: Path, value: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            f.write(value)
            f.flush()
            os.fsync(f.fileno())
        replace_file(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def public_key() -> str:
    """Create a PUBLIC registration file only. No signing key is retained."""
    from nacl.signing import SigningKey
    p = directory() / "gmgn-query-public.pem"
    if not p.exists():
        # Ed25519 SubjectPublicKeyInfo (RFC 8410). GMGN only requires the
        # private key for its trading APIs, which this app deliberately omits.
        verify = bytes(SigningKey.generate().verify_key)
        spki = bytes.fromhex("302a300506032b6570032100") + verify
        value = b"-----BEGIN PUBLIC KEY-----\n" + base64.b64encode(spki) + b"\n-----END PUBLIC KEY-----\n"
        _atomic(p, value)
    if p.stat().st_size > 256:
        raise ValueError("Invalid registration file")
    lines = p.read_text(encoding="ascii").splitlines()
    if (len(lines) != 3 or lines[0] != "-----BEGIN PUBLIC KEY-----"
            or lines[-1] != "-----END PUBLIC KEY-----"
            or not re.fullmatch(r"MCowBQYDK2VwAyEA[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=", lines[1])):
        raise ValueError("Invalid registration file")
    return "\n".join(lines) + "\n"


def _valid(key: str) -> bool:
    # Never accept PEM, whitespace, mnemonic lists, JSON or common private-key encodings.
    return (isinstance(key, str) and re.fullmatch(r"[!-~]{8,512}", key) is not None
            and "PRIVATE" not in key.upper() and not key.startswith(("[", "{", "0x", "-----"))
            and re.fullmatch("[1-9A-HJ-NP-Za-km-z]{86,88}", key) is None)


def _read_saved() -> str:
    f = directory() / "gmgn-read.dpapi"
    if not f.is_file() or f.stat().st_size > 16_384:
        return ""
    key = _dpapi(f.read_bytes(), decrypt=True).decode("ascii")
    if not _valid(key):
        raise ValueError("Invalid query key")
    return key


def save_key(key):
    if not _valid(key):
        raise ValueError("Expected only a GMGN read-only API key")
    cipher = _dpapi(key.encode("ascii"))
    if _dpapi(cipher, decrypt=True) != key.encode("ascii"):
        raise ValueError("Check of protected credential failed")
    _atomic(directory() / "gmgn-read.dpapi", cipher)


def refresh_query_access():
    """Recheck at every scan. Removal disables subsequent requests without restart."""
    global _managed
    if os.name != "nt":
        return
    mode = os.getenv("ENABLE_GMGN", "").strip().lower()
    if not _managed and (mode and (mode != "true" or os.getenv("GMGN_API_KEY"))):
        return
    try:
        key = _read_saved()
    except (KeyError, ValueError, OSError):
        key = ""
    if key:
        os.environ["GMGN_API_KEY"] = key
        os.environ["ENABLE_GMGN"] = "true"
        _managed = True
    elif _managed:
        for name in ("GMGN_API_KEY", "ENABLE_GMGN"):
            os.environ.pop(name, None)
        _managed = False


def setup_window() -> int:
    """Offline setup form. The only network operation is opening the official site on request."""
    if os.name != "nt":
        print("Use the documented query-only .env setup on non-Windows hosts.")
        return 1
    import tkinter as tk
    from tkinter import ttk
    import webbrowser

    try:
        pem = public_key()
        app = tk.Tk()
    except (OSError, ValueError, KeyError, tk.TclError):
        print("Unable to open the private setup window. Check the local Windows profile and installation.")
        return 1
    app.title("Pip  /  Connect GMGN")
    app.resizable(False, False)
    outer = ttk.Frame(app, padding=24)
    outer.pack(fill="both", expand=True)
    ttk.Label(outer, text="Connect GMGN for research", font=("Segoe UI", 17, "bold")).pack(anchor="w")
    def label(text):
        ttk.Label(outer, text=text, wraplength=535, justify="left", font=("Segoe UI", 10)).pack(
            anchor="w", pady=(9, 5))
    label("GMGN is optional. Its free tier may require a $100 balance. Funds held at GMGN cannot fund Pip’s separate wallet. Check current terms before proceeding.")
    label("1. Open API Management. Keep Enable Reading on and Enable Trading off. Restrict the key to your own public IPv4 address if offered.")
    ttk.Button(outer, text="Open official GMGN API Management", command=lambda: webbrowser.open(PORTAL)).pack(anchor="w")
    label("2. If asked for an API public key, copy this entire block. This is separate from your Solana wallet. Pip discards the signing key.")
    box = tk.Text(outer, width=65, height=3, wrap="none", font=("Consolas", 10))
    box.insert("1.0", pem.strip())
    box.configure(state="disabled")
    box.pack(anchor="w", fill="x")
    status = tk.StringVar(value="A saved key is present." if (directory() / "gmgn-read.dpapi").exists()
                          else "No saved query key yet.")
    def copy():
        app.clipboard_clear()
        app.clipboard_append(pem.strip())
        status.set("Copied the public registration key.")
    ttk.Button(outer, text="Copy public key", command=copy).pack(anchor="w", pady=4)
    label("3. Paste only the new GMGN read-only API key below. Never paste a wallet key, recovery phrase or exchange credential. Windows protects it for this user.")
    entry = ttk.Entry(outer, width=62, show="*")
    entry.pack(fill="x", pady=4)
    confirm = tk.BooleanVar(value=False)
    ttk.Checkbutton(outer, text="I chose read-only access in GMGN.", variable=confirm).pack(anchor="w", pady=5)
    actions = ttk.Frame(outer)
    actions.pack(anchor="w", pady=5)
    def save():
        if not confirm.get():
            status.set("First verify the permission in GMGN.")
            return
        try:
            save_key(entry.get().strip())
            status.set("Saved. Check GMGN on Pip’s Checks tab after the next scan.")
            confirm.set(False)
        except (ValueError, OSError, KeyError):
            status.set("Could not save a valid query key. Check the key and Windows profile.")
        finally:
            entry.delete(0, "end")
    def remove():
        try:
            (directory() / "gmgn-read.dpapi").unlink(missing_ok=True)
            entry.delete(0, "end")
            confirm.set(False)
            status.set("Local saved key removed. Revoke it on GMGN to end provider access.")
        except OSError:
            status.set("Cannot remove the local key. Revoke it through GMGN.")
    for name, action in (("Save for this Windows user", save), ("Forget saved key", remove), ("Close", app.destroy)):
        ttk.Button(actions, text=name, command=action).pack(side="left", padx=(0, 9))
    ttk.Label(outer, textvariable=status, wraplength=535, foreground="#174da1").pack(anchor="w", pady=5)
    app.mainloop()
    return 0
