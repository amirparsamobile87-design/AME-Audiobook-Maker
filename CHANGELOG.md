# Changelog

## 1.0.0 — 2026-12-08 — first packaged release
### Added
- Windows packaging: `packaging/build.ps1` (PowerShell 5.1) builds a portable folder with a private embedded Python,
  a portable ZIP and an Inno Setup installer (per-user, no admin rights).
- Offline kit: `packaging/prepare_offline.ps1` (Python, all wheels, voice models) and `build.ps1 -Offline -IncludeModels`.
- `AvaKetab.bat` launcher with Python/dependency checks, `AvaKetab-LAN.bat`, `install_dependencies.bat`.
- `config.ini` (from `config.default.ini`): port, LAN, auto-open browser, export folder, logging, `allow_online_downloads`.
- Rotating log file `logs/avaketab.log`; global error handler with clear Persian messages.
- `VERSION` file, `--version`, `--check` (self-test), `--lan`, `--no-browser`, `--download-model`, `/api/version`.
- Automatic free-port selection when port 8000 is busy; browser opens when the server is actually ready.
- Front-end libraries and Vazirmatn font bundled in `vendor/` — the UI works without internet.
- Pinned dependencies (`requirements.txt`, `requirements-lock.txt`), Persian user & admin guides, English README.
### Fixed
- Model discovery no longer scans the whole program folder recursively on every status request
  (would be very slow with a bundled Python runtime); bounded search that skips runtime/venv folders.
- No more silent `pip install` at runtime (hung for up to 90 s on offline networks).
- Piper command-line fallback also finds `piper.exe` in the embedded runtime's `Scripts` folder.
- Printing Persian text no longer crashes on non-UTF-8 Windows consoles.
