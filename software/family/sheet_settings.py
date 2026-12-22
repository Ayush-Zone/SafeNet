"""Per-user Windows DPAPI storage for this laptop's Sheets mirror."""
import ctypes
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

FILE = Path(__file__).resolve().parents[2] / "data/local/sheets.dpapi"


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def protect(data, decrypt=False):
    source = ctypes.create_string_buffer(data)
    raw = Blob(len(data), ctypes.addressof(source))
    result = Blob()
    api = ctypes.windll.crypt32
    operation = api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not operation(ctypes.byref(raw), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def validate(url, key):
    if not re.fullmatch(r"https://script\.google\.com/macros/s/[\w-]+/exec", url):
        raise ValueError("Paste the Google Apps Script web app URL ending in /exec.")
    if len(key) < 32:
        raise ValueError("Paste the complete private key (at least 32 characters).")


def save(url, key):
    url, key = url.strip(), key.strip()
    validate(url, key)
    encrypted = protect(json.dumps([url, key]).encode())
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=FILE.parent, delete=False) as temp:
        temp.write(encrypted)
    try:
        os.replace(temp.name, FILE)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def load():
    if FILE.exists():
        url, key = json.loads(protect(FILE.read_bytes(), decrypt=True))
        validate(url, key)
        return url, key
    return os.getenv("SAFENET_SHEET_URL", "").strip(), os.getenv("SAFENET_SHEET_KEY", "").strip()


def configure():
    import tkinter as tk
    from tkinter import ttk, messagebox

    window = tk.Tk()
    window.title("SafeNet | Google Sheets")
    panel = ttk.Frame(window, padding=20)
    panel.pack(fill="both", expand=True)
    panel.columnconfigure(0, weight=1)
    ttk.Label(panel, text="Google Sheets setup", font=("Segoe UI", 16, "bold")).grid(sticky="w")
    ttk.Label(panel, text="Apps Script web app URL ending in /exec").grid(sticky="w", pady=(14, 3))
    url = ttk.Entry(panel, width=66)
    url.grid(sticky="ew")
    try:
        url.insert(0, load()[0])
    except (OSError, ValueError):
        pass
    ttk.Label(panel, text="Private key from SAFENET_SHEET_KEY").grid(sticky="w", pady=(12, 3))
    key = ttk.Entry(panel, show="*")
    key.grid(sticky="ew")
    length = ttk.Label(panel, text="0 characters")
    length.grid(sticky="w")
    key.bind("<KeyRelease>", lambda _: length.configure(text=f"{len(key.get().strip())} characters"))
    ttk.Label(panel, wraplength=460, text="The next receiver launch will sync all pending local records, including earlier demo rows, to the SafeNet tab. Settings are encrypted for this Windows account.").grid(sticky="w", pady=12)

    def submit():
        try:
            save(url.get(), key.get())
        except ValueError as error:
            messagebox.showerror("Check settings", str(error), parent=window)
            return
        except OSError:
            messagebox.showerror("Save failed", "Check Windows encryption and folder access.", parent=window)
            return
        messagebox.showinfo("Settings saved", "Close any running receiver with Ctrl+C. Then open Start SafeNet GPS.cmd.", parent=window)
        window.destroy()

    def disable():
        if messagebox.askyesno("Remove saved settings?", "The next launch will use session settings or local mode. Your research log stays saved.", parent=window):
            FILE.unlink(missing_ok=True)
            window.destroy()

    buttons = ttk.Frame(panel)
    buttons.grid(sticky="ew")
    ttk.Button(buttons, text="Remove saved settings", command=disable).pack(side="left")
    ttk.Button(buttons, text="Save settings", command=submit).pack(side="right")
    url.focus_set()
    window.mainloop()


if __name__ == "__main__":
    configure()
