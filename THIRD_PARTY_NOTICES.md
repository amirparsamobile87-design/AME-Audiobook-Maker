# Third-party notices

Bundled in `vendor/` (for offline use):
| Component | Version | License |
| :-- | :-- | :-- |
| Tailwind CSS (Play CDN build) | 3.4.17 | MIT |
| PDF.js (Mozilla) | 3.11.174 | Apache-2.0 |
| JSZip | 3.10.1 | MIT (or GPLv3) |
| lamejs | 1.2.1 | LGPL-3.0 |
| Vazirmatn font (Saber Rastikerdar) | 33.0.3 | SIL Open Font License 1.1 |

Installed as Python packages (see `requirements-lock.txt`): FastAPI, Uvicorn, Pydantic, Starlette (MIT/BSD),
ONNX Runtime (MIT), NumPy / SciPy (BSD), SentencePiece (Apache-2.0), soundfile (BSD), piper-tts (GPL-3.0),
lameenc (LGPL), imageio-ffmpeg (BSD; downloads/bundles an FFmpeg binary under LGPL/GPL), Pedalboard (GPL-3.0).

Embedded runtime: CPython (PSF License).

Voice models (downloaded separately): ParsiGoo / pocket-tts-farsi-v2 (see its model card on Hugging Face),
Piper voices from `rhasspy/piper-voices` (each voice has its own license / model card).

Optional online features in the browser-only mode (Piper-WASM, transformers.js/MMS, Tesseract.js OCR) are loaded
from public CDNs only when used and require internet.
