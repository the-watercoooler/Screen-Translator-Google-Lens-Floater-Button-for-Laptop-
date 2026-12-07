"""
Screen Translator - a floating button that translates any language on your screen.

Click the button (or press Ctrl+Alt+T): the screen is captured, text is read with offline OCR
(RapidOCR), every line that is not already in your target language is translated with Google
Translate (language detected per line), and the translation is painted over the original -
file names, PDFs, scans, apps, web pages, anything visible.

Overlay:  Esc / click = close | hold Space = original | hover = original + language
          Ctrl+C = copy table (language, original, translation) | S = save table to ./saved
Button:   drag = move | right-click = menu (target language, extra scripts, copy, quit)
"""

import ctypes
import ctypes.wintypes
import datetime
import json
import os
import threading
import tkinter as tk
from tkinter import font as tkfont

# Must run before any window exists, so screenshot pixels == window pixels on scaled displays.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import mss
import numpy as np
import requests
from PIL import Image, ImageTk

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(HERE, "settings.json")

# Languages you can translate INTO (Google language codes).
TARGETS = [
    ("English", "en"), ("Chinese (Simplified)", "zh-CN"), ("Chinese (Traditional)", "zh-TW"),
    ("Spanish", "es"), ("French", "fr"), ("German", "de"), ("Portuguese", "pt"),
    ("Italian", "it"), ("Dutch", "nl"), ("Japanese", "ja"), ("Korean", "ko"),
    ("Hindi", "hi"), ("Arabic", "ar"), ("Russian", "ru"), ("Vietnamese", "vi"),
    ("Thai", "th"), ("Indonesian", "id"), ("Turkish", "tr"), ("Polish", "pl"),
]

# The built-in reader handles Chinese, Japanese, English and Latin-alphabet languages
# (French, Spanish, German, Italian, Portuguese, Dutch, Vietnamese...). These add more scripts.
EXTRA_SCRIPTS = [
    ("Korean", "korean"),
    ("Russian / Ukrainian / Cyrillic", "cyrillic"),
    ("Arabic / Persian / Urdu", "arabic"),
    ("Hindi / Marathi / Nepali (Devanagari)", "devanagari"),
    ("Thai", "th"),
    ("Greek", "el"),
    ("Tamil", "ta"),
    ("Telugu", "te"),
]


def load_settings():
    s = {"target": "en", "extra_scripts": []}
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as fh:
            s.update(json.load(fh))
    except Exception:
        pass
    return s


def save_settings(s):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as fh:
            json.dump(s, fh, indent=2)
    except Exception:
        pass


# ----------------------------------------------------------------------------- OCR

_engines = {}
_engine_lock = threading.Lock()


def get_engine(script="default"):
    """OCR engine per script, created on first use (extra scripts download a ~10 MB model once)."""
    with _engine_lock:
        if script not in _engines:
            from rapidocr import RapidOCR
            if script == "default":
                _engines[script] = RapidOCR()
            else:
                from rapidocr import LangRec, ModelType, OCRVersion
                _engines[script] = RapidOCR(params={
                    "Rec.ocr_version": OCRVersion.PPOCRV5,
                    "Rec.model_type": ModelType.MOBILE,
                    "Rec.lang_type": LangRec(script),
                })
        return _engines[script]


def _overlap(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])) or 1
    return ix * iy / smaller


def read_text(img, extra_scripts):
    """Return [(x0, y0, x1, y1, text, score)] for every confident line of text on the image."""
    arr = np.array(img.convert("RGB"))[:, :, ::-1].copy()  # RGB -> BGR
    found = []
    for script in ["default"] + list(extra_scripts):
        r = get_engine(script)(arr)
        if r.boxes is None:
            continue
        for box, text, score in zip(r.boxes, r.txts, r.scores):
            text = text.strip()
            if float(score) < 0.6 or not any(ch.isalpha() for ch in text):
                continue  # low-confidence guess (often an icon) or just numbers/punctuation
            xs, ys = box[:, 0], box[:, 1]
            line = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()), text, float(score))
            # Several readers may read the same spot: keep whichever is most confident.
            clash = [f for f in found if _overlap(f, line) > 0.5]
            if all(line[5] > f[5] for f in clash):
                found = [f for f in found if f not in clash] + [line]
    return found


# ----------------------------------------------------------------------------- Translation

_cache = {}
API = "https://translate.googleapis.com/translate_a/t"


def _google(lines, target):
    """Translate many lines in one request; returns [(translation, detected_language)]."""
    import time
    for attempt in range(4):
        r = requests.post(API, params={"client": "gtx", "sl": "auto", "tl": target, "dt": "t"},
                          data=[("q", t) for t in lines], timeout=20)
        if r.status_code == 429:
            time.sleep(2 * (attempt + 1))
            continue
        r.raise_for_status()
        data = r.json()
        if len(lines) == 1 and data and isinstance(data[0], str):
            data = [data]
        return [(d[0], d[1]) if isinstance(d, list) else (d, "") for d in data]
    raise RuntimeError("Google is rate-limiting this network (TooManyRequests). Wait a minute.")


def translate_all(texts, target):
    """Return [(translation, detected_language)] for each text."""
    todo = [t for t in dict.fromkeys(texts) if (t, target) not in _cache]
    chunk, size = [], 0
    for t in todo + [None]:
        if t is None or (chunk and (size + len(t) > 3000 or len(chunk) >= 100)):
            if chunk:
                for src, res in zip(chunk, _google(chunk, target)):
                    _cache[(src, target)] = res
            chunk, size = [], 0
        if t is not None:
            chunk.append(t)
            size += len(t)
    return [_cache.get((t, target), (t, "")) for t in texts]


def needs_painting(src, dst, lang, target):
    if lang and lang.split("-")[0] == target.split("-")[0]:
        return False  # already in the target language
    return dst.strip().casefold() != src.strip().casefold()


# ----------------------------------------------------------------------------- Overlay


class Overlay:
    def __init__(self, root, shot, mon, items, target, on_close):
        """items: [(x0, y0, x1, y1, src, dst, lang)] already filtered to what needs translating."""
        self.on_close = on_close
        self.rows = [(lang, src, dst) for *_, src, dst, lang in items]
        self.trans_items = []
        self.fonts = []
        self.win = w = tk.Toplevel(root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.geometry(f"{mon['width']}x{mon['height']}+{mon['left']}+{mon['top']}")
        self.c = c = tk.Canvas(w, width=mon["width"], height=mon["height"], highlightthickness=0)
        c.pack()
        self.photo = ImageTk.PhotoImage(shot)
        c.create_image(0, 0, image=self.photo, anchor="nw")
        for x0, y0, x1, y1, src, dst, lang in items:
            self._paint(x0, y0, x1, y1, src, dst, lang)

        langs = sorted({lang for lang, _, _ in self.rows if lang})
        if items:
            msg = (f"{len(items)} line(s) translated to {target}  [from: {', '.join(langs) or '?'}]   |   "
                   f"Esc/click: close   Hold Space: original   Hover: original   Ctrl+C: copy   S: save")
        else:
            msg = f"Nothing to translate - all text on this screen is already in '{target}'.   (Esc / click to close)"
        self.status = c.create_text(mon["width"] // 2, 18, text=msg, fill="white", font=("Segoe UI", 10, "bold"))
        bb = c.bbox(self.status)
        self.status_bg = c.create_rectangle(bb[0] - 12, bb[1] - 5, bb[2] + 12, bb[3] + 5, fill="#1f4e79", outline="")
        c.tag_raise(self.status)

        w.bind("<Escape>", lambda e: self.close())
        c.bind("<Button-1>", lambda e: self.close())
        w.bind("<KeyPress-space>", lambda e: self._show(False))
        w.bind("<KeyRelease-space>", lambda e: self._show(True))
        w.bind("<Control-c>", lambda e: self.copy())
        w.bind("<s>", lambda e: self.save())
        w.bind("<S>", lambda e: self.save())
        w.focus_force()
        w.after(50, w.focus_force)

    def _paint(self, x0, y0, x1, y1, src, dst, lang):
        c = self.c
        bw, bh = max(x1 - x0, 10), max(y1 - y0, 8)
        size = max(int(bh * 0.72), 8)
        f = tkfont.Font(family="Segoe UI", size=-size)
        while size > 9 and f.measure(dst) > bw:
            size -= 1
            f.configure(size=-size)
        self.fonts.append(f)
        if f.measure(dst) > bw:  # still too long: wrap inside the original width
            t = c.create_text(x0, y0, text=dst, font=f, fill="#111111", anchor="nw", width=bw)
        else:
            t = c.create_text(x0, y0 + bh / 2, text=dst, font=f, fill="#111111", anchor="w")
        bb = c.bbox(t)
        r = c.create_rectangle(min(x0, bb[0]) - 2, min(y0, bb[1]) - 1, max(x1, bb[2]) + 2, max(y1, bb[3]) + 1,
                               fill="#fff6c8", outline="#e0a800")
        c.tag_lower(r, t)
        self.trans_items += [r, t]
        tip = f"[{lang}]  {src}   ->   {dst}"
        for item in (r, t):
            c.tag_bind(item, "<Enter>", lambda e, s=tip: self._tip(s))
            c.tag_bind(item, "<Leave>", lambda e: self._tip(None))

    def _tip(self, s):
        c = self.c
        c.delete("tip")
        if not s:
            return
        t = c.create_text(int(c["width"]) // 2, int(c["height"]) - 22, text=s, fill="white",
                          font=("Segoe UI", 11), tags="tip")
        bb = c.bbox(t)
        c.create_rectangle(bb[0] - 10, bb[1] - 5, bb[2] + 10, bb[3] + 5, fill="#333333", outline="", tags="tip")
        c.tag_raise(t)

    def _show(self, visible):
        for i in self.trans_items:
            self.c.itemconfigure(i, state="normal" if visible else "hidden")

    def _table(self):
        return "Language\tOriginal\tTranslation\n" + "\n".join("\t".join(r) for r in self.rows)

    def copy(self):
        self.win.clipboard_clear()
        self.win.clipboard_append(self._table())
        self._flash("Copied as a table (Language | Original | Translation) - paste straight into Excel")

    def save(self):
        name = datetime.datetime.now().strftime("translation_%Y%m%d_%H%M%S.txt")
        path = os.path.join(HERE, "saved", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8-sig") as fh:
            fh.write(self._table())
        self._flash(f"Saved: {path}")

    def _flash(self, msg):
        self.c.itemconfigure(self.status, text=msg)
        bb = self.c.bbox(self.status)
        self.c.coords(self.status_bg, bb[0] - 12, bb[1] - 5, bb[2] + 12, bb[3] + 5)

    def close(self):
        self.win.destroy()
        self.on_close(self.rows)


# ----------------------------------------------------------------------------- Floating button

RED, GREY = "#c00000", "#7f7f7f"


class FloatingButton:
    SIZE = 58

    def __init__(self):
        self.settings = load_settings()
        self.root = r = tk.Tk()
        r.title("Screen Translator")
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.attributes("-alpha", 0.92)
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        r.geometry(f"{self.SIZE}x{self.SIZE}+{sw - self.SIZE - 30}+{int(sh * 0.4)}")
        r.configure(bg=RED)
        self.label = tk.Label(r, bg=RED, fg="white", font=("Segoe UI", 10, "bold"), cursor="hand2")
        self.label.pack(expand=True, fill="both")
        self._set_button(None, RED)

        self.busy = False
        self.last_rows = []
        self._drag = None
        for wdg in (r, self.label):
            wdg.bind("<ButtonPress-1>", self._press)
            wdg.bind("<B1-Motion>", self._move)
            wdg.bind("<ButtonRelease-1>", self._release)
            wdg.bind("<Button-3>", self._menu)
        self._build_menu()

        threading.Thread(target=self._warm_up, daemon=True).start()
        self._start_hotkey()
        r.after(2000, self._keep_on_top)

    # -- menu
    def _build_menu(self):
        r = self.root
        self.menu = m = tk.Menu(r, tearoff=0)
        m.add_command(label="Translate screen   (Ctrl+Alt+T)", command=self.translate)

        self.target_var = tk.StringVar(value=self.settings["target"])
        tm = tk.Menu(m, tearoff=0)
        for name, code in TARGETS:
            tm.add_radiobutton(label=name, value=code, variable=self.target_var, command=self._target_changed)
        m.add_cascade(label="Translate into", menu=tm)

        self.script_vars = {}
        sm = tk.Menu(m, tearoff=0)
        sm.add_command(label="Always on: Chinese, Japanese, English, French, Spanish, German...", state="disabled")
        sm.add_separator()
        for name, code in EXTRA_SCRIPTS:
            v = tk.BooleanVar(value=code in self.settings["extra_scripts"])
            self.script_vars[code] = v
            sm.add_checkbutton(label=name, variable=v, command=self._scripts_changed)
        m.add_cascade(label="Also read these scripts", menu=sm)

        m.add_separator()
        m.add_command(label="Copy last result", command=self.copy_last)
        m.add_command(label="Quit", command=r.destroy)

    def _target_changed(self):
        self.settings["target"] = self.target_var.get()
        save_settings(self.settings)
        self._set_button(None, RED)

    def _scripts_changed(self):
        self.settings["extra_scripts"] = [c for c, v in self.script_vars.items() if v.get()]
        save_settings(self.settings)
        threading.Thread(target=self._warm_up, daemon=True).start()

    def _warm_up(self):
        """Load OCR models in the background so the first click is fast."""
        try:
            for s in ["default"] + self.settings["extra_scripts"]:
                get_engine(s)
        except Exception:
            pass  # any real problem is reported when the user clicks

    # -- dragging vs clicking
    def _press(self, e):
        self._drag = [e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y(), False]

    def _move(self, e):
        if not self._drag:
            return
        x, y, wx, wy, _ = self._drag
        dx, dy = e.x_root - x, e.y_root - y
        if abs(dx) + abs(dy) > 4:
            self._drag[4] = True
        if self._drag[4]:
            self.root.geometry(f"+{wx + dx}+{wy + dy}")

    def _release(self, e):
        moved = self._drag and self._drag[4]
        self._drag = None
        if not moved:
            self.translate()

    def _menu(self, e):
        self.menu.tk_popup(e.x_root, e.y_root)

    def _keep_on_top(self):
        if not self.busy:
            self.root.attributes("-topmost", True)
        self.root.after(2000, self._keep_on_top)

    # -- global hotkey Ctrl+Alt+T
    def _start_hotkey(self):
        def loop():
            user32 = ctypes.windll.user32
            if not user32.RegisterHotKey(None, 1, 0x2 | 0x1, ord("T")):  # MOD_CONTROL | MOD_ALT
                return  # another app owns the hotkey; the button still works
            msg = ctypes.wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                if msg.message == 0x312:  # WM_HOTKEY
                    self.root.after(0, self.translate)
        threading.Thread(target=loop, daemon=True).start()

    # -- main action
    def _monitor_under_button(self, sct):
        cx = self.root.winfo_rootx() + self.SIZE // 2
        cy = self.root.winfo_rooty() + self.SIZE // 2
        for m in sct.monitors[1:]:
            if m["left"] <= cx < m["left"] + m["width"] and m["top"] <= cy < m["top"] + m["height"]:
                return m
        return sct.monitors[1]

    def translate(self):
        if self.busy:
            return
        self.busy = True
        with mss.mss() as sct:
            self._mon = self._monitor_under_button(sct)
        self.root.withdraw()  # hide the button so it is not in the screenshot
        self.root.after(180, self._capture)

    def _capture(self):
        with mss.mss() as sct:
            raw = sct.grab(self._mon)
            shot = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self._set_button("...", GREY)
        threading.Thread(target=self._work, args=(shot, self._mon), daemon=True).start()

    def _work(self, shot, mon):
        target = self.settings["target"]
        try:
            lines = read_text(shot, self.settings["extra_scripts"])
            results = translate_all([l[4] for l in lines], target) if lines else []
            items = [(l[0], l[1], l[2], l[3], l[4], dst, lang)
                     for l, (dst, lang) in zip(lines, results) if needs_painting(l[4], dst, lang, target)]
            self.root.after(0, lambda: self._show(shot, mon, items, target))
        except Exception as e:
            err = f"{e.__class__.__name__}: {e}"
            self.root.after(0, lambda: self._error(err))

    def _show(self, shot, mon, items, target):
        self._set_button(None, RED)
        self.root.withdraw()
        Overlay(self.root, shot, mon, items, target, self._overlay_closed)

    def _overlay_closed(self, rows):
        if rows:
            self.last_rows = rows
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.busy = False

    def _error(self, err):
        self._set_button(None, RED)
        self.busy = False
        from tkinter import messagebox
        messagebox.showerror("Screen Translator", f"Translation failed:\n{err}\n\n"
                             "Check your internet connection (translation uses Google Translate).")

    def _set_button(self, text, colour):
        if text is None:
            text = "A文\n→ " + self.settings["target"].split("-")[0].upper()
        self.label.configure(text=text, bg=colour)
        self.root.configure(bg=colour)

    def copy_last(self):
        if self.last_rows:
            self.root.clipboard_clear()
            self.root.clipboard_append("Language\tOriginal\tTranslation\n" +
                                       "\n".join("\t".join(r) for r in self.last_rows))

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    FloatingButton().run()
