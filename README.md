# AvaKetab Studio

Convert Persian text and documents (`PDF`, `DOCX`, `EPUB`, `TXT`) into audio (MP3 / WAV / chaptered M4B + subtitles).
Runs **fully on the local PC** — the text never leaves the machine, and after the voice models are installed
**no internet connection is required** (all UI libraries and fonts are bundled in `vendor/`).

Persian documentation: [README.fa.md](README.fa.md) · [User guide](docs/USER_GUIDE.fa.md) · [Admin / IT guide](docs/ADMIN_GUIDE.fa.md)

## For end users (Windows 10/11, 64-bit)
| Package | How to use |
| :-- | :-- |
| `AvaKetab-Setup-<version>.exe` | One-click installer, **no admin rights needed** (installs to `%LOCALAPPDATA%\Programs\AvaKetab`) |
| `AvaKetab-Portable-<version>.zip` | Unzip to a writable folder (e.g. `D:\AvaKetab`) and double-click `AvaKetab.bat` |

Both contain a private Python runtime — nothing else has to be installed. The browser opens at `http://127.0.0.1:8000`.
`AvaKetab-LAN.bat` makes the app reachable from other PCs/phones on the local network.

## Building the deliverables (Windows PowerShell 5.1)
```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1                 # online build
powershell -ExecutionPolicy Bypass -File packaging\prepare_offline.ps1       # make an offline kit (python, wheels, models)
powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Offline -IncludeModels
```
Output goes to `dist\`: portable folder, portable ZIP and (if [Inno Setup 6.3+](https://jrsoftware.org/isdl.php) is installed) the installer.
Options: `-Offline`, `-IncludeModels`, `-SkipInstaller`, `-SkipZip`, `-PythonVersion`, `-OfflineDir`.

## Running from source
```bat
install_dependencies.bat   :: creates .\env, installs requirements-lock.txt (offline if offline\wheels exists)
AvaKetab.bat               :: or: AvaKetab.bat --lan | --check | --no-browser | --port 8080
```
Linux/macOS: `python3 -m venv env && env/bin/pip install -r requirements-lock.txt && ./start_avaketab.sh`

Command-line options of `avaketab_server.py`: `--version`, `--check` (installation self-test), `--host`, `--port`, `--lan`,
`--no-browser`, `--download-model {persian_tts,all-fa,all,<piper-voice>}`.

## Configuration, logs, version
- `config.ini` (created from `config.default.ini` on first run): port, LAN access, auto-open browser, export folder,
  log level, `allow_online_downloads` (set `false` on air-gapped networks).
- Logs: `logs/avaketab.log` (rotating). Version: `VERSION` file, `/api/version`.

## Project layout
```text
avaketab_server.py        FastAPI server (Persian neural TTS + Piper + mastering + MP3/M4B + model downloader)
index.html, sw.js, ...    front-end (PWA, RTL); vendor/ = bundled JS libraries and Vazirmatn font
persian_tts/              ParsiGoo ONNX inference + G2P + reference voices
AvaKetab.bat, AvaKetab-LAN.bat, install_dependencies.bat
config.default.ini, VERSION, requirements.txt, requirements-lock.txt
packaging/build.ps1, packaging/prepare_offline.ps1, packaging/installer/AvaKetab.iss
docs/                     Persian user and admin guides (.md + .html)
```

## License
MIT (see `LICENSE`). Third-party components: `THIRD_PARTY_NOTICES.md`.
