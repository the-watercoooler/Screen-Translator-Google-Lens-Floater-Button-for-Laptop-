# Screen Translator

**A floating button for Windows that translates any language on your screen, like Google Lens for your whole desktop.**

Click the button and all the foreign text on that screen is shown in English (or another language you choose), painted right on top of the original: file and folder names, PDFs, scanned documents, Excel, ERP systems, web pages, images. It works on anything you can see.

The language of each line is detected automatically, so one screen can mix Chinese, Japanese, French and Russian. Text that is already in your target language is left alone.

Built for auditors and finance teams who review documents from overseas entities. You get a translated copy of the screen, and every translation can be copied or saved as a table.

---

## Install (Windows, one time, about 5 minutes)

1. **Download this project.** Click the green **Code** button → **Download ZIP**. Right-click the zip → **Extract All**, and put the folder somewhere permanent (for example your Desktop).
2. **Check Python.** Press Start, type `cmd`, press Enter, then type `python --version`.
   - Python **3.10 or newer** is fine (tested on 3.12).
   - If you don't have it, install it from [python.org/downloads](https://www.python.org/downloads/) and **tick "Add python.exe to PATH"** on the first installer screen.
3. **Double-click `1 - Install (run once).bat`** and wait until it says *Done*. It downloads about 80 MB and puts a **Screen Translator** icon on your Desktop.

## Use

Double-click **Screen Translator** on your Desktop. A small red button appears on the right edge of your screen.

| Action | How |
|---|---|
| Translate the screen | Click the button, or press **Ctrl+Alt+T** |
| See the original text | Hover over a yellow label, or hold **Space** |
| Copy all translations | **Ctrl+C** gives a table (Language, Original, Translation) you can paste into Excel |
| Save as an audit trail | **S** saves the table to the `saved` folder |
| Close the translated view | **Esc** or click |
| Move the button | Drag it. It translates whichever monitor it is on. |
| Settings / quit | Right-click the button |

### Languages

- **Read out of the box:** Chinese (Simplified and Traditional), Japanese, English, and Latin-alphabet languages: French, Spanish, German, Italian, Portuguese, Dutch, Vietnamese, Indonesian, Turkish, Polish and more.
- **Add more scripts:** right-click → **Also read these scripts** → tick Korean, Russian/Cyrillic, Arabic/Persian/Urdu, Hindi (Devanagari), Thai, Greek, Tamil or Telugu. Each adds a model of about 10 MB, downloaded the first time it is used. Each script you add slows every click a little, so tick only what you need.
- **Translate into another language:** right-click → **Translate into** → English, Chinese, Spanish, French, German, Japanese, Hindi, Arabic and others. The button shows the current target, for example **→ EN**.

## Privacy

- **Reading the text** (OCR) runs **entirely on your laptop** using [RapidOCR](https://github.com/RapidAI/RapidOCR). Screenshots never leave your machine.
- **Translating:** only the **text lines** it reads are sent to Google Translate, the same as pasting them into translate.google.com. No images or files are sent.
- Saved translations (`saved/`) and your settings stay on your laptop. They are excluded from git.
- Machine translation can be wrong. Confirm anything you rely on for a finding with a fluent speaker.

## Troubleshooting

| Problem | Fix |
|---|---|
| `python` is not recognized | Reinstall Python and tick **Add python.exe to PATH** |
| "TooManyRequests" / rate-limiting | Google is throttling your network. Wait a minute and click again. |
| A language is not picked up | Right-click → **Also read these scripts** and tick it |
| Labels are slightly offset | Make sure the button is on the monitor you want to translate |
| Ctrl+Alt+T does nothing | Another app already uses that shortcut. Use the button instead. |

To see error messages, run it from a terminal:
```
python screen_translator.py
```

## How it works

1. `mss` captures the monitor the button sits on.
2. `RapidOCR` (PaddleOCR models on ONNX Runtime) finds each line of text and where it is.
3. All lines are sent to Google Translate in one request. Each line's language is detected separately.
4. A full-screen `tkinter` overlay shows the screenshot with translations drawn over the originals.

Everything is in one file: [`screen_translator.py`](screen_translator.py).

## License

MIT. See [LICENSE](LICENSE).
