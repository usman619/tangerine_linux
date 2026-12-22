<p align="center"><img src="assests/tangerine.png" width="128" alt="Open-Tangerine icon"></p>

# Open-Tangerine for Linux

**Drag. Tap. Done.**
*Convert, compress and act on files right under your cursor, locally, without opening an app.*

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-blue.svg?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/UI-PyQt6-FF7E14.svg?style=flat-square" alt="UI: PyQt6">
  <img src="https://img.shields.io/badge/Platform-Linux%20%28X11%20%2F%20Wayland%29-success.svg?style=flat-square&logo=linux&logoColor=white" alt="Platform: Linux (X11 / Wayland)">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-orange.svg?style=flat-square" alt="License: GPL-3.0"></a>
</p>

An open-source Linux take on the *drag + modifier* radial workflow of
[Tangerine for Mac](https://tangerineformac.com/). Start dragging files in your file manager, tap
**Shift**, **Alt** or **Ctrl**, and drop them on the wheel that opens under the cursor. The result
is saved next to the original. Nothing is uploaded, and there are no accounts or size limits.

> Independent community project. Not affiliated with Tangerine for Mac.

<table>
  <tr>
    <td align="center"><img src="images/wheel-convert.png" width="340" alt="Convert wheel for a PNG: JPG, WEBP, AVIF, TIFF and PDF"><br><b>Convert</b> (<code>Shift</code>), dragging a PNG</td>
    <td align="center"><img src="images/wheel-tools.png" width="340" alt="Tools wheel for a video: Compress, Trim, Mute and Audio"><br><b>Tools</b> (<code>Alt</code>), dragging a video</td>
  </tr>
  <tr>
    <td align="center"><img src="images/wheel-actions.png" width="340" alt="Actions wheel: Float, Copy, Move, Copy Path, Terminal, ZIP and SHA-256"><br><b>Actions</b> (<code>Ctrl</code>), dragging a PDF</td>
    <td align="center"><img src="images/wheel-merge.png" width="340" alt="Tools wheel for three PDFs: Merge, Split, Compress, Rotate and Images"><br><b>Tools</b>, dragging three PDFs (Merge appears)</td>
  </tr>
</table>

---

## How it works

1. **Start dragging** one or more files (or folders) in Files/Nautilus, Dolphin, Nemo, Thunar…
2. **Tap a key** while still holding the mouse button:

   | Key (default) | Wheel | Colour |
   | :-- | :-- | :-- |
   | `Shift` | **Convert** — change format | orange |
   | `Alt` | **Tools** — compress, resize, trim, merge… | cyan |
   | `Ctrl` | **Actions** — float, copy/move, copy path, terminal… | violet |

   One tap is enough. You don't need to keep holding the key, so the file manager never sees
   Shift/Ctrl/Alt + drop. Tap another key, or hover the pills under the wheel, to switch wheels.
3. **Drop on a slice.** Progress shows in a small toast you can cancel. When it's done you get
   **Show in Folder** / **Open**.

The wheel only offers what makes sense for what you're holding. A PNG doesn't get "→ PNG", a
Word file gets no image tools, and a slice whose helper program isn't installed is dimmed with
the exact install command.

**Keyboard on the wheel:** `←` `→` choose · `Enter` run · `1`–`9` run slice N · `Tab` switch wheel ·
`Esc` close.

### Safe by default

- Your originals are never modified and existing files are never overwritten (`photo_1.jpg`, `photo_2.jpg`…).
- Drops are always accepted as a *copy*, so a Shift-drag can't make the file manager delete the source.
- Optional **Replace originals** (Preferences) moves originals to the **Trash**, never deletes them.
- Cancelling stops the running tool right away and removes the half-written output.
- If a compressed file isn't smaller, it's thrown away and you're told: "already as small as it gets".

---

## The wheels

### Convert (`Shift`)

| You drop | You can get |
| :-- | :-- |
| **Images**: png, jpg, webp, avif, tiff, bmp, gif, heic¹ | PNG · JPG · WEBP · AVIF · TIFF · PDF (several images → **one** PDF) · GIF → MP4 |
| **SVG** | PNG · JPG · WEBP (sharp, ≥1024 px) · PDF (vector) |
| **Video**: mp4, mov, mkv, webm, avi… | MP4 · WEBM · MOV · MKV · GIF · MP3 · WAV |
| **Audio**: mp3, wav, flac, m4a, ogg, opus… | MP3 · M4A · WAV · FLAC · OGG · OPUS |
| **PDF** | PNG / JPG (one image per page, in a folder) · TXT · DOCX |
| **Word / ODT / RTF** | PDF · ODT · DOCX · TXT · MD · HTML · EPUB |
| **Markdown / TXT / HTML** | PDF · DOCX · HTML · MD · TXT · EPUB |
| **EPUB** | PDF · DOCX · MD · HTML · TXT |
| **Spreadsheets**: xlsx, xls, ods | PDF · XLSX · ODS · CSV |
| **Slides**: pptx, ppt, odp | PDF · PNG (one per slide) · PPTX · ODP |
| **Subtitles**: srt, vtt | SRT · VTT · TXT (plain dialogue) |
| **Data**: csv, tsv, json | JSON · CSV · TSV · XLSX |
| **Archives**: zip, tar.gz… | ZIP · TAR.GZ (repack) |
| **Folders / mixed selections** | ZIP · TAR.GZ (and PDF if they're all images/PDFs) |

¹ HEIC needs the optional `pillow-heif` package.

### Tools (`Alt`)

| Tool | For | What it does |
| :-- | :-- | :-- |
| **Compress** | images, video, audio, PDF | Images: quality slider, max-size presets and a live size estimate. GIF/WEBP animations keep every frame. Video: High / Balanced / Small presets (H.264). Audio: bitrate. PDF: Print / eBook / Screen (Ghostscript). |
| **Resize** | images | By percent, long edge or "fit inside W×H", plus rotate. Shows the result size as you type. |
| **Clean EXIF** | images | Removes camera, GPS and other metadata. The photo stays upright. |
| **OCR** | images | Reads text out of images (Tesseract): saved as `.txt` beside the image and copied to the clipboard. |
| **Trim** | video, audio | Range slider over a filmstrip or waveform. Frame-accurate, or "Fast cut" without re-encoding. |
| **Mute** / **Audio** | video | Drop the audio track / save just the audio. |
| **Normalize** | audio | Even out loudness (EBU R128). |
| **Merge** | 2+ PDFs/images | One combined PDF. |
| **Split** / **Rotate** / **Images** | PDF | One PDF per page (in a folder) / rotate all pages / pull out the embedded images. |
| **Extract** | zip, tar, tar.gz… | Unpacks next to the archive (no `photos/photos/` nesting). |

### Actions (`Ctrl`)

| Action | What it does |
| :-- | :-- |
| **Float** | Puts the files on a small always-on-top **shelf**. Drag them back out into a browser, chat or another folder later. `Space` previews, `Del` removes. |
| **Copy** / **Move** | Pick a folder (it remembers the last one). |
| **Copy Path** | Full path(s) to the clipboard. |
| **Terminal** | Opens your terminal in that folder (`$TERMINAL`, Ptyxis, GNOME Console, GNOME Terminal, Konsole, kitty, Alacritty, WezTerm, foot, xfce4-terminal…). |
| **ZIP** | One `.zip` next to the files. |
| **SHA-256** | Checksum(s) to the clipboard. |

---

## Other ways to open a wheel

Dragging with a key tap needs global input, which **X11** provides. On **Wayland** (default GNOME
and KDE) apps can't watch global input, so use one of these. Each opens the same wheel:

- **Right-click menu.** In Preferences → System, click **Add to App Menu**. That adds
  *Scripts → Open-Tangerine — Convert/Tools/Actions* to Files (Nautilus), an *Open-Tangerine* submenu
  to Dolphin, and entries to Nemo.
- **Keyboard shortcut.** In your desktop's keyboard settings, bind a key to
  `tangerine-linux --summon convert` (or `tools` / `actions`). The wheel opens under the pointer;
  drag files onto it, or click a slice to pick files.
- **Tray icon.** Click it for the Convert wheel, or use its menu for the others, the shelf and
  recent results.

### Command line

```text
tangerine-linux                         start (lives in the tray)
tangerine-linux FILE… [-m convert|tools|actions]
                                        open a wheel for these files
tangerine-linux --summon [convert|tools|actions]
                                        open an empty wheel under the pointer
tangerine-linux --preferences           open Preferences
tangerine-linux --quit                  quit the running instance
tangerine-linux --version
```

Only one instance runs. Later calls are handed to the running one, so they're instant.

---

## Installation

### 1. System packages

Python 3.10+ and PyQt6 are required. Everything else is optional: missing tools just dim the
slices that need them, and **Preferences → Components** shows what's missing with a copyable
install command.

| Tool | Unlocks |
| :-- | :-- |
| `ffmpeg` | all video/audio conversion, compress, trim, mute, normalize, GIF ↔ video |
| `libreoffice` | Word/ODT/spreadsheet/slide conversion, PDF → DOCX |
| `pandoc` | Markdown/HTML/EPUB ↔ DOCX/EPUB |
| `poppler-utils` (`pdftoppm`) | PDF → PNG/JPG, slides → PNG |
| `ghostscript` | PDF compression |
| `tesseract-ocr` | OCR |
| `pillow-heif` (pip) | opening HEIC photos |

Ubuntu / Debian / Mint / Pop!_OS:
```bash
sudo apt install python3 python3-venv ffmpeg libreoffice pandoc poppler-utils ghostscript tesseract-ocr
```
Fedora (full `ffmpeg` with H.264 comes from [RPM Fusion](https://rpmfusion.org/Configuration)):
```bash
sudo dnf install python3 ffmpeg libreoffice pandoc poppler-utils ghostscript tesseract
```
Arch / Manjaro:
```bash
sudo pacman -S python ffmpeg libreoffice-fresh pandoc poppler ghostscript tesseract tesseract-data-eng
```

### 2. Get the code and install

```bash
git clone https://github.com/usman619/tangerine_linux.git
cd tangerine_linux
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
pip install pillow-heif        # optional, for HEIC
```

### 3. Run

```bash
tangerine-linux
```

The first launch shows a short welcome. Then open **Preferences** from the tray to:

- change the keys for each wheel (or turn drag gestures off)
- save results next to the original or in a fixed folder
- turn on *Replace originals* (originals go to the Trash) and *Show results in the file manager*
- set image quality and PDF → image resolution
- start at login, and **Add to App Menu** (app menu + file-manager right-click entries;
  **Remove** undoes it)

On GNOME the tray icon needs the *AppIndicator and KStatusNotifierItem Support* extension
(preinstalled on Ubuntu). Without a tray, use the command-line options above.

---

## Development

```bash
.venv/bin/python -m unittest discover tests
```

Use the project's virtualenv. A system or Anaconda `python` without PyQt6, Pillow and pypdf
fails with `ModuleNotFoundError`. The tests render offscreen and use temporary settings and XDG
folders, so they never open windows on your desktop or touch your real preferences.
Media tests are skipped if `ffmpeg` isn't installed.

```text
src/tangerine/
├── main.py                    CLI, single instance, wiring
├── config.py                  app constants, wheel geometry, file-type sets
├── settings.py                Preferences (QSettings)
├── core/                      no UI code; everything here runs in a worker thread
│   ├── catalog.py             which slices a selection gets (single source of truth)
│   ├── dispatcher.py          runs a slice: naming, no-overwrite, errors, savings, Trash
│   ├── jobs.py                Job (cancel, progress, subprocess), JobResult, unique_path
│   ├── deps.py                optional tools: detection and per-distro install commands
│   ├── image_worker.py        Pillow: convert, compress, resize, EXIF (animation-aware)
│   ├── media_worker.py        ffmpeg/ffprobe: convert, compress, trim, previews
│   ├── pdf_worker.py          pypdf + poppler + ghostscript
│   ├── doc_worker.py          LibreOffice, pandoc, Qt text→PDF, SVG, subtitles, CSV/JSON
│   ├── archive_worker.py      zip / tar.gz create, extract, repack
│   └── action_worker.py       copy/move, terminal, checksums
├── services/
│   ├── hotkey_listener.py     drag + key-tap detection (pynput, X11)
│   ├── ipc.py                 single-instance socket
│   └── desktop_integration.py app menu, file-manager menus, autostart
├── resources/                 app-icon.png, tray-icon.png (python tools/make_icons.py
│                              rebuilds them from assests/icon-source.png)
└── ui/
    ├── radial_overlay.py      the wheel
    ├── task_runner.py         runs jobs off the UI thread, toasts, history
    ├── dialogs.py             Compress / Resize / Trim
    ├── toast.py, shelf.py, preferences.py, tray_icon.py, desktop.py
    └── theme.py, icons.py     design tokens, QSS, vector icons, app/tray icon
```

## Acknowledgements

- Concept: [Tangerine for Mac](https://tangerineformac.com/).
- Inspired by the open-source [Open-Tangerine](https://github.com/sintaxerrorpvtltd/Open-Tangerine) initiative.
