"""First-time setup only. Show the new recovery words privately, never in a log.

This module never imports an existing recovery phrase and makes no network
requests. Only the derived Solana signer is encrypted in the local vault.
"""
from __future__ import annotations

import hmac
import secrets

from mnemonic import Mnemonic
from solders.keypair import Keypair

PATH = "m/44'/501'/0'/0'"


def _derive(words: str) -> Keypair:
    language = Mnemonic("english")
    if len(words.split()) != 24 or not language.check(words):
        raise ValueError("Recovery checksum could not be verified")
    return Keypair.from_seed_and_derivation_path(language.to_seed(words, passphrase=""), PATH)


def _answers_match(words, indexes, answers):
    if (len(words) != 24 or len(indexes) != 4 or len(set(indexes)) != 4
            or any(type(i) is not int or not 0 <= i < 24 for i in indexes) or len(answers) != 4):
        return False
    return all(isinstance(answer, str) and hmac.compare_digest(
        answer.strip().lower().encode("utf8"), words[i].encode("ascii"))
        for i, answer in zip(indexes, answers))


class _RecoveryView:
    """Private local display. An explicit click reveals new words once."""
    bg, fg, soft, accent = "#101419", "#F1F6FB", "#B1BCCA", "#7CE8BF"

    def __init__(self, tk, root, words, indexes):
        self.tk, self.root = tk, root
        self.words, self.indexes = words, indexes
        self.confirmed = False
        root.title("Pip  /  New Solana wallet")
        root.configure(bg=self.bg)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = lambda *_: self.close()
        root.bind("<Escape>", lambda _: self.close())
        self.box = tk.Frame(root, bg=self.bg, padx=26, pady=20)
        self.box.pack()
        self.intro()

    def _reset(self, title, description):
        for widget in self.box.winfo_children():
            widget.destroy()
        self.tk.Label(self.box, text="PIP    /    PRIVATE SETUP", fg=self.accent, bg=self.bg,
                      font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.tk.Label(self.box, text=title, fg=self.fg, bg=self.bg,
                      font=("Segoe UI", 19, "bold")).pack(anchor="w", pady=(4, 6))
        self.tk.Label(self.box, text=description, fg=self.soft, bg=self.bg, justify="left",
                      font=("Segoe UI", 11), wraplength=570).pack(anchor="w", pady=(0, 15))

    def _actions(self, text, next_step):
        row = self.tk.Frame(self.box, bg=self.bg)
        row.pack(fill="x", pady=(18, 0))
        for label, side, color, action in (("Cancel", "left", self.soft, self.close),
                                           (text, "right", self.accent, next_step)):
            self.tk.Button(row, text=label, font=("Segoe UI", 11, "bold"), bg=color, fg=self.bg,
                           relief="flat", padx=14, pady=6, command=action).pack(side=side)

    def intro(self):
        self._reset("Get a pen and paper", "The next screen shows 24 new recovery words once. "
                    "Anyone with these words can spend the wallet balance. Stop screen sharing "
                    "and recording first. Never send them to support, chat or a website.")
        self._actions("I’m in private  ·  Show words", self.reveal)

    def reveal(self):
        self._reset("Write these words in order", "Use the printed numbers. Keep your copy offline. "
                    "Do not take a screenshot. You’ll check four words on the next screen.")
        grid = self.tk.Frame(self.box, bg=self.bg)
        grid.pack(anchor="w")
        for i, word in enumerate(self.words):
            self.tk.Label(grid, text=f"{i+1:02d}  {word}", anchor="w", width=13,
                          fg=self.fg, bg="#222A33", padx=5, pady=5,
                          font=("Consolas", 11)).grid(row=i // 4, column=i % 4, padx=2, pady=2)
        self._actions("I wrote all 24  ·  Check copy", self.verify)

    def verify(self):
        self._reset("Check your paper copy", "Use only the new words you just wrote down. "
                    "A mismatch cancels setup. No deposit is needed.")
        self.inputs = []
        for index in self.indexes:
            line = self.tk.Frame(self.box, bg=self.bg)
            line.pack(fill="x", pady=3)
            self.tk.Label(line, text=f"Word {index+1}", bg=self.bg, fg=self.fg,
                          font=("Segoe UI", 11), anchor="w", width=11).pack(side="left")
            entry = self.tk.Entry(line, show="*", exportselection=False, width=24,
                                  font=("Consolas", 12))
            entry.pack(side="left")
            for event in ("<<Copy>>", "<<Cut>>", "<<Paste>>"):
                entry.bind(event, lambda _: "break")
            self.inputs.append(entry)
        self.inputs[0].focus_set()
        self._actions("Verify paper copy", self.check)

    def check(self):
        self.confirmed = _answers_match(self.words, self.indexes, [e.get() for e in self.inputs])
        self.close()

    def close(self):
        self.root.quit()


def _show(words):
    import tkinter as tk
    root = tk.Tk()
    try:
        root.withdraw()
        indexes = sorted(secrets.SystemRandom().sample(range(24), 4))
        view = _RecoveryView(tk, root, words, indexes)
        root.deiconify()
        root.mainloop()
        return view.confirmed
    finally:
        root.destroy()


def create_signer() -> Keypair:
    """Return only after the human verifies a new backup on the local display."""
    words = Mnemonic("english").generate(strength=256)
    if not _show(words.split()):
        raise ValueError("New recovery words were not verified")
    return _derive(words)
