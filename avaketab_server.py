#!/usr/bin/env python3
"""
آواکتاب یکپارچه — استودیو کامل تبدیل کتاب فارسی به کتاب صوتی و پادکست (نسخه ۶)
اصلاحات کلیدی نسخه ۴.۱:
- شناسایی خودکار مدل‌های نصب‌شده پارسی‌گو و Piper در تمام پوشه‌های محتمل پروژه
- تأمین خودکار فایل‌های کمکی پارسی‌گو (normalize_fa.py و tokenizer_ph.model) در صورت ناقص بودن نصب دستی
- بارگذاری سازگار Piper بدون تداخل نسخه قدیمی و جدید (پشتیبانی هم‌زمان از کتابخانه piper-tts و باینری piper)
- تبدیل قطعی خروجی به فرمت MP3 (و M4B) با پشتیبانی سه‌لایه: ffmpeg سیستم، imageio-ffmpeg و کدک داخلی lameenc
"""

import argparse
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import wave
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import configparser
import logging
import logging.handlers

# Windows consoles / redirected output may not be UTF-8: never crash on printing Persian text.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace", line_buffering=True)
    except Exception:
        pass

try:
    import numpy as np
    import uvicorn
    from fastapi import FastAPI, File, HTTPException, UploadFile
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import FileResponse, Response, StreamingResponse
    from pydantic import BaseModel
except ImportError as _imp_err:  # clear message instead of a raw traceback for office users
    print(
        f"[خطا] کتابخانه‌ی لازم نصب نیست: {_imp_err.name}\n"
        "نسخه‌ی نصبی/پرتابل را دوباره نصب کنید، یا برای نسخه‌ی سورس install_dependencies.bat را اجرا کنید.\n"
        f"[ERROR] Missing Python package: {_imp_err.name}. Run install_dependencies.bat or reinstall.",
        file=sys.stderr,
    )
    sys.exit(1)


ROOT_DIR = Path(__file__).resolve().parent
HTML_FILE = ROOT_DIR / "index.html"
MANIFEST_FILE = ROOT_DIR / "manifest.json"
VENDOR_DIR = ROOT_DIR / "vendor"


# ---------------------------------------------------------------------------
# 0. Packaging: version, configuration file and logging
# ---------------------------------------------------------------------------
def _read_version() -> str:
    try:
        return (ROOT_DIR / "VERSION").read_text(encoding="utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"


APP_NAME = "AvaKetab Studio"
APP_VERSION = _read_version()

CONFIG_FILE = ROOT_DIR / "config.ini"
CONFIG_DEFAULT_FILE = ROOT_DIR / "config.default.ini"

_CONFIG_DEFAULTS = {
    "server": {"host": "127.0.0.1", "port": "8000", "lan_access": "false", "open_browser": "true", "auto_port": "true"},
    "paths": {"exports_dir": "exports"},
    "logging": {"level": "INFO", "file": "logs/avaketab.log", "max_mb": "5", "backups": "3"},
    "network": {"allow_online_downloads": "true"},
}


def load_config() -> configparser.ConfigParser:
    """Load config.ini (created from config.default.ini on first run). Never raises."""
    cfg = configparser.ConfigParser()
    cfg.read_dict(_CONFIG_DEFAULTS)
    if not CONFIG_FILE.is_file() and CONFIG_DEFAULT_FILE.is_file():
        try:
            shutil.copy2(CONFIG_DEFAULT_FILE, CONFIG_FILE)
        except OSError:
            pass
    for f in (CONFIG_DEFAULT_FILE, CONFIG_FILE):
        if f.is_file():
            try:
                cfg.read(f, encoding="utf-8-sig")
            except (configparser.Error, UnicodeDecodeError) as e:
                print(f"[هشدار] فایل تنظیمات {f.name} خراب است و نادیده گرفته شد: {e}", file=sys.stderr)
    return cfg


CONFIG = load_config()


def _resolve_dir(value: str) -> Path:
    p = Path(os.path.expandvars(os.path.expanduser(value.strip())))
    return p if p.is_absolute() else ROOT_DIR / p


def setup_logging() -> logging.Logger:
    lg = logging.getLogger("avaketab")
    if lg.handlers:
        return lg
    level = getattr(logging, CONFIG.get("logging", "level", fallback="INFO").upper(), logging.INFO)
    lg.setLevel(level)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).setLevel(level)
    if sys.stderr is not None:
        ch = logging.StreamHandler(sys.stderr)
        ch.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        lg.addHandler(ch)
        logging.getLogger("uvicorn").addHandler(ch)
        logging.getLogger("uvicorn").propagate = False
    log_file = _resolve_dir(CONFIG.get("logging", "file", fallback="logs/avaketab.log"))
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(
            log_file,
            maxBytes=max(1, CONFIG.getint("logging", "max_mb", fallback=5)) * 1024 * 1024,
            backupCount=max(0, CONFIG.getint("logging", "backups", fallback=3)),
            encoding="utf-8",
        )
        fh.setFormatter(fmt)
        lg.addHandler(fh)
        logging.getLogger("uvicorn").addHandler(fh)  # uvicorn.error / uvicorn.access propagate here
    except OSError as e:
        print(f"[هشدار] امکان ساخت فایل گزارش ({log_file}) نیست: {e}", file=sys.stderr)
    return lg


log = setup_logging()
ALLOW_ONLINE_DOWNLOADS = CONFIG.getboolean("network", "allow_online_downloads", fallback=True)


def check_install_dir_writable() -> None:
    """The app stores models/cache/exports next to itself; fail early with a clear message if it cannot."""
    probe = ROOT_DIR / f".write_test_{os.getpid()}"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError:
        msg = (
            f"پوشه‌ی برنامه ({ROOT_DIR}) قابل نوشتن نیست.\n"
            "برنامه را در پوشه‌ای نصب کنید که کاربر اجازه‌ی نوشتن داشته باشد "
            "(نصب‌کننده به‌صورت پیش‌فرض در %LOCALAPPDATA%\\Programs\\AvaKetab نصب می‌کند) "
            "یا نسخه‌ی پرتابل را در درایو D: باز کنید."
        )
        print(msg, file=sys.stderr)
        log.error("Install dir not writable: %s", ROOT_DIR)
        sys.exit(3)


check_install_dir_writable()

PERSIAN_TTS_DIR = ROOT_DIR / "persian_tts"
PERSIAN_SCRIPTS_DIR = PERSIAN_TTS_DIR / "scripts"
PERSIAN_ONNX_DIR = PERSIAN_TTS_DIR / "model" / "onnx"
PERSIAN_V2_DIR = PERSIAN_TTS_DIR / "model" / "v2"
PERSIAN_VOICES_DIR = PERSIAN_TTS_DIR / "voices"
PERSIAN_UPLOADS_DIR = PERSIAN_TTS_DIR / "uploads" / "voices"

PIPER_MODELS_DIR = ROOT_DIR / "models" / "piper"

CACHE_DIR = ROOT_DIR / "cache_audio"
EXPORTS_DIR = _resolve_dir(CONFIG.get("paths", "exports_dir", fallback="exports") or "exports")
AMBIENT_DIR = ROOT_DIR / "ambient_uploads"

for d in (PERSIAN_ONNX_DIR, PERSIAN_V2_DIR, PERSIAN_UPLOADS_DIR, PIPER_MODELS_DIR, CACHE_DIR, EXPORTS_DIR, AMBIENT_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Add persian_tts scripts to the import path (piper-tts comes from pip)
if str(PERSIAN_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(PERSIAN_SCRIPTS_DIR))

# Ensure pure-Python normalize_fa.py exists in PERSIAN_V2_DIR
_NORM_FA_PATH = PERSIAN_V2_DIR / "normalize_fa.py"
if not _NORM_FA_PATH.is_file():
    _NORM_FA_PATH.write_text(
        """import re, unicodedata
_MAP = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه", "ؤ": "و", "إ": "ا", "أ": "ا", "ٱ": "ا"})
_ALLOWED = re.compile(r"[^\\u0621-\\u06CC\\u200c\\s،؛:.!؟\\-–—()«»]")
def normalize_for_model(text: str) -> str:
    if not text: return ""
    s = unicodedata.normalize("NFC", text).translate(_MAP)
    s = re.sub(r"[\\u064B-\\u065F\\u0670]", "", s)
    s = _ALLOWED.sub(" ", s)
    return re.sub(r"\\s+", " ", s).strip()
""",
        encoding="utf-8",
    )

PIPER_VOICE_CATALOG: Dict[str, Dict[str, str]] = {
    "amir": {
        "lang": "fa",
        "label": "امیر (فارسی · مرد استاندارد)",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/fa/fa_IR/amir/medium/fa_IR-amir-medium.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/fa/fa_IR/amir/medium/fa_IR-amir-medium.onnx.json?download=true",
        "filename": "fa_IR-amir-medium.onnx",
    },
    "ganji": {
        "lang": "fa",
        "label": "گنجی (فارسی · کتاب‌خوان)",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/fa/fa_IR/ganji/medium/fa_IR-ganji-medium.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/fa/fa_IR/ganji/medium/fa_IR-ganji-medium.onnx.json?download=true",
        "filename": "fa_IR-ganji-medium.onnx",
    },
    "ganji_adabi": {
        "lang": "fa",
        "label": "گنجی ادبی (فارسی · لحن ادبی)",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/fa/fa_IR/ganji_adabi/medium/fa_IR-ganji_adabi-medium.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/fa/fa_IR/ganji_adabi/medium/fa_IR-ganji_adabi-medium.onnx.json?download=true",
        "filename": "fa_IR-ganji_adabi-medium.onnx",
    },
    "gyro": {
        "lang": "fa",
        "label": "جایرو (فارسی · پرانرژی)",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/fa/fa_IR/gyro/medium/fa_IR-gyro-medium.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/fa/fa_IR/gyro/medium/fa_IR-gyro-medium.onnx.json?download=true",
        "filename": "fa_IR-gyro-medium.onnx",
    },
    "reza_ibrahim": {
        "lang": "fa",
        "label": "رضا ابراهیم (فارسی · ملایم)",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/fa/fa_IR/reza_ibrahim/medium/fa_IR-reza_ibrahim-medium.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/fa/fa_IR/reza_ibrahim/medium/fa_IR-reza_ibrahim-medium.onnx.json?download=true",
        "filename": "fa_IR-reza_ibrahim-medium.onnx",
    },
    "en_lessac": {
        "lang": "en",
        "label": "Lessac (انگلیسی آمریکایی · ویژه متون دوزبانه)",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/medium/en_US-lessac-medium.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json?download=true",
        "filename": "en_US-lessac-medium.onnx",
    },
    "en_amy": {
        "lang": "en",
        "label": "Amy (انگلیسی زن · ویژه متون دوزبانه)",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/amy/medium/en_US-amy-medium.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/amy/medium/en_US-amy-medium.onnx.json?download=true",
        "filename": "en_US-amy-medium.onnx",
    },
}

BUILTIN_VOICE_META = {
    "male_hello.wav": ("آقا · صمیمی", "صدای مرد، لحن آرام و دوستانه"),
    "female_narration.wav": ("بانو · روایت", "صدای زن، روایت‌گر کتاب"),
    "male_news.wav": ("آقا · خبری", "صدای مرد، لحن خبری"),
}

_NON_PIPER_ONNX_PREFIXES = (
    "flow_lm",
    "mimi_",
    "g2p_",
    "silero_vad",
    "test_voice",
)

app = FastAPI(title="آواکتاب استودیو — تبدیل متن و سند فارسی به فایل صوتی", version=APP_VERSION)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Cache", "X-Engine"],
)

# ---------------------------------------------------------------------------
# Global State
# ---------------------------------------------------------------------------
_pocket_engine = None
_pocket_lock = threading.Lock()

_piper_voices: Dict[str, Any] = {}
_active_piper_model: Optional[str] = None
_piper_use_cuda: bool = False
_piper_lock = threading.Lock()

_download_tasks: Dict[str, Dict[str, Any]] = {}
_export_jobs: Dict[str, Dict[str, Any]] = {}
_bound_host: str = "127.0.0.1"
_bound_port: int = 8000


# ---------------------------------------------------------------------------
# 1. Persian Numbers, Dates, Percentages, Times & Symbols Normalizer
# ---------------------------------------------------------------------------
_ONES = ["", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه"]
_TEENS = ["ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده"]
_TENS = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
_HUNDREDS = ["", "صد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"]
_SCALES = ["", "هزار", "میلیون", "میلیارد", "تریلیون"]

_JALALI_MONTHS = [
    "", "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"
]
_GREGORIAN_MONTHS = [
    "", "ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن",
    "ژوئیه", "اوت", "سپتامبر", "اکتبر", "نوامبر", "دسامبر"
]
_ORDINALS_DAY = {
    1: "یکم", 2: "دوم", 3: "سوم", 4: "چهارم", 5: "پنجم", 6: "ششم", 7: "هفتم",
    8: "هشتم", 9: "نهم", 10: "دهم", 11: "یازدهم", 12: "دوازدهم", 13: "سیزدهم",
    14: "چهاردهم", 15: "پانزدهم", 16: "شانزدهم", 17: "هفدهم", 18: "هجدهم",
    19: "نوزدهم", 20: "بیستم", 21: "بیست و یکم", 22: "بیست و دوم",
    23: "بیست و سوم", 24: "بیست و چهارم", 25: "بیست و پنجم", 26: "بیست و ششم",
    27: "بیست و هفتم", 28: "بیست و هشتم", 29: "بیست و نهم", 30: "سی‌ام", 31: "سی و یکم"
}

_PERSIAN_DIGITS_TRANS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _three_digits_to_fa(n: int) -> str:
    parts = []
    h, rem = divmod(n, 100)
    if h:
        parts.append(_HUNDREDS[h])
    if 10 <= rem <= 19:
        parts.append(_TEENS[rem - 10])
    else:
        t, o = divmod(rem, 10)
        if t:
            parts.append(_TENS[t])
        if o:
            parts.append(_ONES[o])
    return " و ".join(parts)


def int_to_persian_words(n: int) -> str:
    if n == 0:
        return "صفر"
    if n < 0:
        return "منفی " + int_to_persian_words(-n)
    if n >= 10**15:
        return " ".join(_ONES[int(d)] if d != "0" else "صفر" for d in str(n))

    groups = []
    scale_idx = 0
    while n > 0:
        n, chunk = divmod(n, 1000)
        if chunk:
            chunk_words = _three_digits_to_fa(chunk)
            if _SCALES[scale_idx]:
                chunk_words = f"{chunk_words} {_SCALES[scale_idx]}"
            groups.append(chunk_words)
        scale_idx += 1
    return " و ".join(reversed(groups))


def number_str_to_persian(num_str: str) -> str:
    s = num_str.translate(_PERSIAN_DIGITS_TRANS).replace(",", "").strip()
    if not s:
        return num_str
    neg = ""
    if s.startswith("-"):
        neg = "منفی "
        s = s[1:]
    if "." in s:
        left, right = s.split(".", 1)
        left_w = int_to_persian_words(int(left)) if left.isdigit() else "صفر"
        right_clean = right.rstrip("0")
        if not right_clean:
            return neg + left_w
        right_w = int_to_persian_words(int(right_clean))
        return f"{neg}{left_w} ممیز {right_w}"
    if s.isdigit():
        return neg + int_to_persian_words(int(s))
    return num_str


def normalize_persian_numbers_and_symbols(text: str) -> str:
    out = text

    def _repl_date(m):
        y_raw, mo_raw, d_raw = (
            int(m.group(1).translate(_PERSIAN_DIGITS_TRANS)),
            int(m.group(2).translate(_PERSIAN_DIGITS_TRANS)),
            int(m.group(3).translate(_PERSIAN_DIGITS_TRANS)),
        )
        if not (1 <= mo_raw <= 12 and 1 <= d_raw <= 31):
            return m.group(0)
        day_w = _ORDINALS_DAY.get(d_raw, int_to_persian_words(d_raw))
        month_w = _JALALI_MONTHS[mo_raw] if y_raw < 1600 else _GREGORIAN_MONTHS[mo_raw]
        year_w = int_to_persian_words(y_raw)
        return f"{day_w} {month_w} {year_w}"

    out = re.sub(
        r"\b([0-9\u06F0-\u06F9]{4})[/\-]([0-9\u06F0-\u06F9]{1,2})[/\-]([0-9\u06F0-\u06F9]{1,2})\b",
        _repl_date,
        out,
    )

    def _repl_time(m):
        hh = int(m.group(1).translate(_PERSIAN_DIGITS_TRANS))
        mm = int(m.group(2).translate(_PERSIAN_DIGITS_TRANS))
        if hh > 23 or mm > 59:
            return m.group(0)
        if mm == 0:
            return f"ساعت {int_to_persian_words(hh)}"
        return f"ساعت {int_to_persian_words(hh)} و {int_to_persian_words(mm)} دقیقه"

    out = re.sub(r"\b([0-9\u06F0-\u06F9]{1,2}):([0-9\u06F0-\u06F9]{2})\b", _repl_time, out)

    out = re.sub(
        r"[%٪]\s*([0-9\u06F0-\u06F9]+(?:[./٫][0-9\u06F0-\u06F9]+)?)",
        lambda m: f"{number_str_to_persian(m.group(1).replace('٫', '.'))} درصد",
        out,
    )
    out = re.sub(
        r"([0-9\u06F0-\u06F9]+(?:[./٫][0-9\u06F0-\u06F9]+)?)\s*[%٪]",
        lambda m: f"{number_str_to_persian(m.group(1).replace('٫', '.'))} درصد",
        out,
    )

    out = re.sub(r"\$\s*([0-9\u06F0-\u06F9]+)", lambda m: f"{number_str_to_persian(m.group(1))} دلار", out)
    out = re.sub(r"€\s*([0-9\u06F0-\u06F9]+)", lambda m: f"{number_str_to_persian(m.group(1))} یورو", out)
    out = out.replace("°C", " درجه سانتی‌گراد ").replace("°F", " درجه فارنهایت ")
    out = out.replace("±", " مثبت یا منفی ").replace("×", " ضربدر ").replace("÷", " تقسیم بر ")

    def _repl_num(m):
        raw = m.group(0).replace("٫", ".")
        return number_str_to_persian(raw)

    out = re.sub(
        r"(?<![A-Za-z0-9\u06F0-\u06F9])-?[0-9\u06F0-\u06F9]+(?:[.,٫][0-9\u06F0-\u06F9]+)?(?![A-Za-z0-9\u06F0-\u06F9])",
        _repl_num,
        out,
    )
    out = re.sub(r"\s+", " ", out).strip()
    return out


# ---------------------------------------------------------------------------
# 2. Bilingual Segmentation
# ---------------------------------------------------------------------------
_EN_RUN_RE = re.compile(r"([A-Za-z][A-Za-z0-9\s.,'’\-:/()]*[A-Za-z0-9)])")


def split_bilingual_segments(text: str) -> List[Tuple[str, bool]]:
    segments: List[Tuple[str, bool]] = []
    last = 0
    for m in _EN_RUN_RE.finditer(text):
        en_chunk = m.group(0).strip()
        if sum(ch.isalpha() for ch in en_chunk) < 2:
            continue
        fa_before = text[last : m.start()].strip()
        if fa_before and any(ch.isalnum() for ch in fa_before):
            segments.append((fa_before, False))
        segments.append((en_chunk, True))
        last = m.end()
    fa_after = text[last:].strip()
    if fa_after and any(ch.isalnum() for ch in fa_after):
        segments.append((fa_after, False))
    return segments if segments else [(text, False)]


# ---------------------------------------------------------------------------
# 3. Studio Mastering, Ambient Auto-Ducking & Guaranteed MP3 Encoding
# ---------------------------------------------------------------------------
def apply_studio_mastering(wav_bytes: bytes, target_rms_db: float = -16.5) -> bytes:
    if importlib.util.find_spec("pedalboard") is not None:
        try:
            from pedalboard import Compressor, Gain, HighpassFilter, Limiter, Pedalboard

            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                sr = wf.getframerate()
                arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
            if len(arr) < 100:
                return wav_bytes
            rms = float(np.sqrt(np.mean(arr**2)) + 1e-8)
            rms_db = 20.0 * math.log10(rms)
            gain_db = max(-12.0, min(18.0, target_rms_db - rms_db))
            board = Pedalboard([
                HighpassFilter(cutoff_frequency_hz=80.0),
                Compressor(threshold_db=-20.0, ratio=2.8, attack_ms=8.0, release_ms=120.0),
                Gain(gain_db=gain_db),
                Limiter(threshold_db=-1.0),
            ])
            processed = board(arr, sr)
            return float_audio_to_wav_bytes(processed, sr)
        except Exception:
            pass

    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sr = wf.getframerate()
        arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

    if len(arr) < 100:
        return wav_bytes

    arr = arr - np.mean(arr)
    rc = 1.0 / (2.0 * math.pi * 80.0)
    dt = 1.0 / sr
    alpha = rc / (rc + dt)
    hp = np.empty_like(arr)
    hp[0] = arr[0]
    for i in range(1, len(arr)):
        hp[i] = alpha * (hp[i - 1] + arr[i] - arr[i - 1])

    rms = float(np.sqrt(np.mean(hp**2)) + 1e-8)
    target_linear = 10.0 ** (target_rms_db / 20.0)
    gain = min(6.0, max(0.25, target_linear / rms))
    normed = hp * gain

    threshold = 0.35
    ratio = 2.5
    abs_x = np.abs(normed)
    over = np.maximum(0.0, abs_x - threshold)
    comp_gain = np.where(abs_x > 1e-6, (threshold + over / ratio) / np.maximum(abs_x, 1e-6), 1.0)
    compressed = normed * comp_gain
    limited = np.tanh(compressed * 1.05) / math.tanh(1.05) * 0.94
    return float_audio_to_wav_bytes(limited, sr)


def generate_ambient_bed(preset: str, num_samples: int, sr: int) -> np.ndarray:
    if preset.startswith("upload:"):
        fpath = AMBIENT_DIR / Path(preset[7:]).name
        if fpath.is_file():
            try:
                import soundfile as sf
                import scipy.signal as sig

                data, file_sr = sf.read(fpath)
                if data.ndim > 1:
                    data = data.mean(axis=1)
                data = data.astype(np.float32)
                if file_sr != sr:
                    g = np.gcd(int(file_sr), sr)
                    data = sig.resample_poly(data, sr // g, file_sr // g).astype(np.float32)
                if len(data) > 0:
                    reps = (num_samples // len(data)) + 1
                    bed = np.tile(data, reps)[:num_samples]
                    peak = float(np.max(np.abs(bed)) + 1e-6)
                    return (bed / peak) * 0.25
            except Exception:
                pass

    rng = np.random.default_rng(42)
    t = np.arange(num_samples, dtype=np.float32) / float(sr)

    if preset == "fireplace":
        white = rng.standard_normal(num_samples).astype(np.float32)
        brown = np.cumsum(white)
        brown = brown - np.linspace(brown[0], brown[-1], num_samples, dtype=np.float32)
        brown /= (np.max(np.abs(brown)) + 1e-6)
        crackles = (rng.random(num_samples) > 0.9994).astype(np.float32) * rng.uniform(0.2, 0.7, num_samples).astype(np.float32)
        return (brown * 0.16 + crackles * 0.12).astype(np.float32)

    if preset == "focus_pad":
        lfo = 0.75 + 0.25 * np.sin(2.0 * math.pi * 0.12 * t)
        pad = (
            0.45 * np.sin(2.0 * math.pi * 110.0 * t)
            + 0.30 * np.sin(2.0 * math.pi * 164.81 * t)
            + 0.20 * np.sin(2.0 * math.pi * 220.0 * t)
            + 0.10 * np.sin(2.0 * math.pi * 277.18 * t)
        ) * lfo
        return (pad * 0.08).astype(np.float32)

    white = rng.standard_normal(num_samples).astype(np.float32)
    kernel = np.ones(12, dtype=np.float32) / 12.0
    rain = np.convolve(white, kernel, mode="same")
    rain /= (np.max(np.abs(rain)) + 1e-6)
    wave_mod = 0.8 + 0.2 * np.sin(2.0 * math.pi * 0.18 * t)
    return (rain * 0.11 * wave_mod).astype(np.float32)


def mix_ambient_with_ducking(wav_bytes: bytes, preset: str, level: float = 0.35) -> bytes:
    if not preset or preset == "none" or level <= 0.0:
        return wav_bytes

    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sr = wf.getframerate()
        speech = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

    if len(speech) == 0:
        return wav_bytes

    bed = generate_ambient_bed(preset, len(speech), sr) * float(min(max(level, 0.05), 1.0))

    win = max(1, int(0.03 * sr))
    pad_len = (win - (len(speech) % win)) % win
    padded = np.pad(speech**2, (0, pad_len))
    block_rms = np.sqrt(padded.reshape(-1, win).mean(axis=1))
    target_env = np.where(block_rms > 0.015, 0.18, 1.0).astype(np.float32)
    smooth_k = np.ones(7, dtype=np.float32) / 7.0
    smooth_env = np.convolve(target_env, smooth_k, mode="same")
    sample_env = np.repeat(smooth_env, win)[: len(speech)]

    mixed = speech + bed * sample_env
    mixed = np.clip(mixed, -0.98, 0.98)
    return float_audio_to_wav_bytes(mixed, sr)


def find_ffmpeg_executable() -> Optional[str]:
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        return sys_ff
    for local_name in ("ffmpeg.exe", "ffmpeg"):
        cand = ROOT_DIR / local_name
        if cand.is_file():
            return str(cand)
    if importlib.util.find_spec("imageio_ffmpeg") is not None:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and Path(exe).is_file():
                return exe
        except Exception:
            pass
    return None


def encode_wav_bytes_to_mp3_bytes(wav_bytes: bytes) -> bytes:
    """تبدیل قطعی WAV به MP3 با استفاده از ffmpeg، imageio-ffmpeg یا کدک داخلی lameenc"""
    ffmpeg_bin = find_ffmpeg_executable()
    if ffmpeg_bin:
        with tempfile.TemporaryDirectory() as tmpdir:
            in_wav = Path(tmpdir) / "in.wav"
            out_mp3 = Path(tmpdir) / "out.mp3"
            in_wav.write_bytes(wav_bytes)
            subprocess.run(
                [ffmpeg_bin, "-y", "-i", str(in_wav), "-codec:a", "libmp3lame", "-b:a", "128k", str(out_mp3)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return out_mp3.read_bytes()

    if importlib.util.find_spec("lameenc") is not None:
        import lameenc

        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            sr = wf.getframerate()
            channels = wf.getnchannels()
            pcm_data = wf.readframes(wf.getnframes())

        encoder = lameenc.Encoder()
        encoder.set_bit_rate(128)
        encoder.set_in_sample_rate(sr)
        encoder.set_channels(channels)
        encoder.set_quality(2)
        mp3_data = encoder.encode(pcm_data) + encoder.flush()
        return bytes(mp3_data)

    raise RuntimeError(
        "ابزار تبدیل MP3 نصب نیست. دستور pip install lameenc imageio-ffmpeg را اجرا کنید."
    )


# ---------------------------------------------------------------------------
# 4. Smart Auto-Discovery & Engine Loaders (Persian TTS + Piper)
# ---------------------------------------------------------------------------
REQUIRED_PERSIAN_ONNX_FILES = [
    "manifest.json",
    "weights.npz",
    "decode_state_init.npz",
    "flow_lm_step.onnx",
    "mimi_encoder.onnx",
    "mimi_decoder_step_kv.onnx",
    "g2p_encoder.onnx",
    "g2p_decoder.onnx",
]


# Folders never worth scanning for model files (embedded Python runtime, venvs, caches...)
_SKIP_SCAN_DIRS = {"runtime", "env", ".venv", "venv", "site-packages", "__pycache__", ".git", "node_modules",
                   "cache_audio", "exports", "logs", "dist", "build", "offline", "vendor"}


def _find_files(root: Path, filename: str, max_depth: int = 4):
    """Bounded replacement for root.glob('**/filename'): skips runtime/venv folders and limits depth,
    so a packaged install (with thousands of files in runtime/) stays fast."""
    if not root.is_dir():
        return
    root_depth = len(root.parts)
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            depth = len(Path(dirpath).parts) - root_depth
            dirnames[:] = [d for d in dirnames if d not in _SKIP_SCAN_DIRS and not d.startswith(".")]
            if depth >= max_depth:
                dirnames[:] = []
            if filename in filenames:
                yield Path(dirpath) / filename
    except OSError:
        return


def _is_valid_persian_onnx_dir(d: Path) -> bool:
    if not d.is_dir():
        return False
    return all((d / fname).is_file() and (d / fname).stat().st_size > 100 for fname in REQUIRED_PERSIAN_ONNX_FILES)


def discover_persian_onnx_dir() -> Optional[Path]:
    """جستجوی هوشمند پوشه مدل پارسی‌گو در پوشه فعلی، پوشه‌های هم‌جوار (مثل v3) و پوشه Downloads"""
    candidates = [
        PERSIAN_ONNX_DIR,
        ROOT_DIR / "model" / "onnx",
        PERSIAN_TTS_DIR,
        ROOT_DIR / "pocket-tts-farsi-v2-onnx",
    ]
    for c in candidates:
        if _is_valid_persian_onnx_dir(c):
            return c

    # Search inside ROOT_DIR
    for p in _find_files(ROOT_DIR, "flow_lm_step.onnx"):
        if _is_valid_persian_onnx_dir(p.parent):
            return p.parent

    # Search sibling folders (e.g. AvaKetab-Unified-v3) & user Downloads
    extra_roots = [ROOT_DIR.parent, Path.home() / "Downloads"]
    for er in extra_roots:
        if not er.is_dir():
            continue
        try:
            for p in er.glob("*/*/model/onnx/flow_lm_step.onnx"):
                if _is_valid_persian_onnx_dir(p.parent):
                    return p.parent
            for p in er.glob("*/flow_lm_step.onnx"):
                if _is_valid_persian_onnx_dir(p.parent):
                    return p.parent
        except Exception:
            pass
    return None


def missing_persian_files_report() -> List[str]:
    check_dir = PERSIAN_ONNX_DIR
    for p in _find_files(ROOT_DIR, "flow_lm_step.onnx"):
        check_dir = p.parent
        break
    missing = []
    for fname in REQUIRED_PERSIAN_ONNX_FILES:
        fp = check_dir / fname
        if not fp.is_file() or fp.stat().st_size <= 100:
            missing.append(fname)
    return missing


def persian_model_ready() -> bool:
    return discover_persian_onnx_dir() is not None


def ensure_persian_v2_assets() -> Path:
    tok_path = PERSIAN_V2_DIR / "tokenizer_ph.model"
    if tok_path.is_file() and tok_path.stat().st_size > 1000:
        return tok_path

    for search_root in (ROOT_DIR, ROOT_DIR.parent, Path.home() / "Downloads"):
        if not search_root.is_dir():
            continue
        try:
            for p in _find_files(search_root, "tokenizer_ph.model", max_depth=5 if search_root == ROOT_DIR else 3):
                if p.stat().st_size > 1000:
                    shutil.copy2(p, tok_path)
                    return tok_path
        except Exception:
            pass

    if not ALLOW_ONLINE_DOWNLOADS:
        raise RuntimeError(
            f"فایل tokenizer_ph.model پیدا نشد و دانلود اینترنتی در config.ini غیرفعال است. "
            f"این فایل را در مسیر {tok_path} کپی کنید."
        )
    url = "https://huggingface.co/mehdi-hf/pocket-tts-farsi-v2/resolve/main/tokenizer_ph.model"
    req = urllib.request.Request(url, headers={"User-Agent": f"AvaKetab/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        tok_path.write_bytes(resp.read())
    return tok_path


def get_pocket_engine():
    global _pocket_engine
    if _pocket_engine is not None:
        return _pocket_engine
    with _pocket_lock:
        if _pocket_engine is not None:
            return _pocket_engine
        onnx_dir = discover_persian_onnx_dir()
        if onnx_dir is None:
            miss = missing_persian_files_report()
            miss_str = ", ".join(miss) if miss else "همه فایل‌ها"
            raise HTTPException(
                status_code=503,
                detail=f"فایل‌های مدل پارسی‌گو در مسیر {PERSIAN_ONNX_DIR} کامل نیستند (فایل‌های ناقص/ناموجود: {miss_str}). از پنجره «📦 مدل‌ها» دکمه دانلود را بزنید تا فایل‌های باقی‌مانده تکمیل شوند.",
            )
        try:
            ensure_persian_v2_assets()
            from tts_onnx import OnnxTts
            from g2p_onnx import OnnxG2P

            eng = OnnxTts(pkg_dir=onnx_dir)
            eng._g2p = OnnxG2P(onnx_dir)
            _pocket_engine = eng
            return _pocket_engine
        except Exception as e:
            raise HTTPException(status_code=503, detail=f"خطا در بارگذاری موتور پارسی‌گو: {e}")


def discover_piper_onnx_files() -> List[Path]:
    found: Dict[str, Path] = {}
    search_dirs = [
        PIPER_MODELS_DIR,
        ROOT_DIR / "models",
        ROOT_DIR,
        Path.home() / "Downloads",
    ]

    for sdir in search_dirs:
        if not sdir.is_dir():
            continue
        for p in sorted(sdir.glob("*.onnx")):
            low = p.name.lower()
            if any(low.startswith(pref) for pref in _NON_PIPER_ONNX_PREFIXES):
                continue
            if p.name not in found and p.stat().st_size > 100_000:
                found[p.name] = p
    return list(found.values())


def resolve_piper_config_path(model_path: Path) -> Optional[Path]:
    for cand in (Path(f"{model_path}.json"), model_path.with_suffix(".json")):
        if cand.is_file():
            return cand
    return None


def list_piper_models() -> List[Dict[str, Any]]:
    models = []
    for p in discover_piper_onnx_files():
        cfg_file = resolve_piper_config_path(p)
        num_speakers = 1
        sample_rate = 22050
        lang = "en" if p.name.lower().startswith("en_") else "fa"
        if cfg_file is not None:
            try:
                cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
                num_speakers = int(cfg.get("num_speakers", 1))
                sample_rate = int(cfg.get("audio", {}).get("sample_rate", 22050))
                espeak_v = str(cfg.get("espeak", {}).get("voice", "")).lower()
                if espeak_v.startswith("en"):
                    lang = "en"
                elif espeak_v.startswith("fa"):
                    lang = "fa"
            except Exception:
                pass
        friendly = p.stem
        for _key, meta in PIPER_VOICE_CATALOG.items():
            if meta["filename"] == p.name:
                friendly = meta["label"]
                lang = meta["lang"]
                break
        models.append({
            "filename": p.name,
            "path": str(p),
            "label": friendly,
            "lang": lang,
            "num_speakers": num_speakers,
            "sample_rate": sample_rate,
            "has_config": cfg_file is not None,
            "size_mb": round(p.stat().st_size / (1024 * 1024), 1),
        })
    return models


def find_piper_model_path(model_filename: Optional[str] = None) -> Tuple[Path, Optional[Path]]:
    files = discover_piper_onnx_files()
    if not files:
        raise HTTPException(
            status_code=503,
            detail="هیچ مدل Piper (.onnx) یافت نشد. مدل را در پوشه models/piper قرار دهید یا از دکمه «📦 مدل‌ها» دانلود کنید.",
        )
    chosen_path = files[0]
    if model_filename:
        target_name = Path(model_filename).name
        for f in files:
            if f.name == target_name:
                chosen_path = f
                break
    cfg_path = resolve_piper_config_path(chosen_path)
    return chosen_path, cfg_path


def get_piper_voice(model_filename: Optional[str] = None):
    global _active_piper_model
    model_path, cfg_path = find_piper_model_path(model_filename or _active_piper_model)
    chosen = model_path.name

    if cfg_path is None:
        raise HTTPException(
            status_code=503,
            detail=f"فایل پیکربندی JSON کنار مدل {chosen} یافت نشد ({chosen}.json).",
        )

    cache_k = f"{chosen}|cuda={_piper_use_cuda}"
    with _piper_lock:
        if not chosen.lower().startswith("en_"):
            _active_piper_model = chosen
        if cache_k in _piper_voices:
            return _piper_voices[cache_k], chosen, model_path, cfg_path
        try:
            try:  # piper-tts >= 1.4 renamed the package to piper_tts ('piper' stays as a deprecated alias)
                from piper_tts.voice import PiperVoice
            except ImportError:
                from piper.voice import PiperVoice

            pv = PiperVoice.load(str(model_path), config_path=str(cfg_path), use_cuda=_piper_use_cuda)
            if len(_piper_voices) >= 3:
                oldest = next(iter(_piper_voices))
                del _piper_voices[oldest]
            _piper_voices[cache_k] = pv
            return pv, chosen, model_path, cfg_path
        except Exception:
            return None, chosen, model_path, cfg_path


# ---------------------------------------------------------------------------
# 5. Core Audio Helpers & Unified Synthesis Pipeline
# ---------------------------------------------------------------------------
def float_audio_to_wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    clipped = np.clip(audio, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype(np.int16)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def make_silence_wav(seconds: float, sample_rate: int = 24000) -> bytes:
    n = max(1, int(seconds * sample_rate))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(n * 2))
    return buf.getvalue()


def merge_wav_bytes(wav_list: List[bytes]) -> bytes:
    valid = [w for w in wav_list if w]
    if not valid:
        return make_silence_wav(0.2)
    if len(valid) == 1:
        return valid[0]

    out_buf = io.BytesIO()
    target_params = None
    frames = []

    for raw in valid:
        with wave.open(io.BytesIO(raw), "rb") as wf:
            params = wf.getparams()
            raw_frames = wf.readframes(wf.getnframes())
            if target_params is None:
                target_params = params
                frames.append(raw_frames)
            else:
                if params.framerate != target_params.framerate:
                    arr = np.frombuffer(raw_frames, dtype=np.int16).astype(np.float32)
                    if len(arr) > 1:
                        new_len = int(round(len(arr) * (target_params.framerate / params.framerate)))
                        x_old = np.linspace(0, 1, len(arr))
                        x_new = np.linspace(0, 1, max(1, new_len))
                        arr_res = np.interp(x_new, x_old, arr).astype(np.int16)
                        frames.append(arr_res.tobytes())
                else:
                    frames.append(raw_frames)

    with wave.open(out_buf, "wb") as out_wf:
        out_wf.setparams(target_params)
        for fr in frames:
            out_wf.writeframes(fr)
    return out_buf.getvalue()


def split_text_chunks(text: str, max_len: int = 620) -> List[str]:
    text = text.strip()
    if len(text) <= max_len:
        return [text] if text else []
    chunks: List[str] = []
    sentences = re.split(r"(?<=[.!؟؛])\s+", text)
    current = ""
    for sent in sentences:
        sent = sent.strip()
        if not sent:
            continue
        if len(sent) > max_len:
            if current:
                chunks.append(current)
                current = ""
            words = sent.split(" ")
            part = ""
            for w in words:
                if len(part) + len(w) + 1 <= max_len:
                    part = f"{part} {w}".strip()
                else:
                    if part:
                        chunks.append(part)
                    part = w
            if part:
                chunks.append(part)
        elif len(current) + len(sent) + 1 <= max_len:
            current = f"{current} {sent}".strip()
        else:
            if current:
                chunks.append(current)
            current = sent
    if current:
        chunks.append(current)
    return chunks


def split_dialogue_segments(text: str) -> List[Tuple[str, bool]]:
    pattern = re.compile(r"(«[^»]+»|\"[^\"]+\")")
    segments: List[Tuple[str, bool]] = []
    last_idx = 0
    for m in pattern.finditer(text):
        narr = text[last_idx : m.start()].strip()
        if narr and any(ch.isalnum() for ch in narr):
            segments.append((narr, False))
        dlg = m.group(0).strip("«»\" ").strip()
        if dlg and any(ch.isalnum() for ch in dlg):
            segments.append((dlg, True))
        last_idx = m.end()
    tail = text[last_idx:].strip()
    if tail and any(ch.isalnum() for ch in tail):
        segments.append((tail, False))
    return segments if segments else [(text, False)]


def cache_key_for(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def resolve_persian_voice_path(voice_id: str) -> Path:
    if voice_id.startswith("upload:"):
        p = PERSIAN_UPLOADS_DIR / Path(voice_id[7:]).name
    else:
        p = PERSIAN_VOICES_DIR / Path(voice_id).name
    if not p.is_file():
        fallback = PERSIAN_VOICES_DIR / "female_narration.wav"
        if fallback.is_file():
            return fallback
        raise HTTPException(status_code=404, detail=f"فایل صدای مرجع یافت نشد: {voice_id}")
    return p


def synthesize_persian_single(text: str, voice_id: str, pace: float, mode: str) -> bytes:
    from tts_onnx import SENTENCE_GAP as PAUSE_S, plan_phrases, pack_phrases

    eng = get_pocket_engine()
    sr = eng.sample_rate
    pace = float(min(max(pace, 0.6), 1.5))
    vpath = resolve_persian_voice_path(voice_id)

    wav_chunks: List[bytes] = []
    with _pocket_lock:
        for chunk in split_text_chunks(text, max_len=620):
            sents = [s.strip() for s in re.split(r"(?<=[.!؟])\s+", chunk) if s.strip()]
            audio_parts = []
            for sent in sents:
                try:
                    plan = plan_phrases(sent, eng._g2p, eng.sp)
                except ValueError:
                    continue
                if mode == "pack":
                    plan = pack_phrases(plan)
                if not plan:
                    continue
                tokens = sum(len(eng.sp.encode(p.replace("1", ""), out_type=int)) for p, _ in plan)
                cap = tokens / eng.tps_est + eng.gen_pad + 1
                audio = None
                for _attempt in range(2):
                    audio = eng.synthesize(plan, vpath, pace=pace)
                    if len(audio) / sr <= cap + 2.0:
                        break
                if audio is not None and len(audio) > 0:
                    audio_parts.append(audio)
                    audio_parts.append(np.zeros(int(PAUSE_S / pace * sr), dtype=audio.dtype))
            if audio_parts:
                combined = np.concatenate(audio_parts[:-1])
                wav_chunks.append(float_audio_to_wav_bytes(combined, sr))

    if not wav_chunks:
        raise HTTPException(status_code=400, detail="متن فارسی معتبری برای تولید صدا پیدا نشد")
    return merge_wav_bytes(wav_chunks)


def synthesize_piper_single(
    text: str,
    model_filename: Optional[str] = None,
    speed: float = 1.0,
    speaker_id: int = 0,
    noise_scale: float = 0.667,
    sentence_silence: float = 0.25,
) -> bytes:
    pv, _chosen, model_path, cfg_path = get_piper_voice(model_filename)
    speed = float(min(max(speed, 0.5), 2.0))

    if pv is not None:
        base_ls = getattr(pv.config, "length_scale", None) or 1.0
        length_scale = base_ls / speed
        with _piper_lock:
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                if hasattr(pv, "synthesize_wav"):
                    # piper-tts >= 1.3 API: synthesize() yields audio chunks, synthesize_wav() writes a WAV file
                    try:
                        from piper_tts.config import SynthesisConfig
                    except ImportError:
                        from piper.config import SynthesisConfig
                    syn_cfg = SynthesisConfig(
                        speaker_id=speaker_id,
                        length_scale=length_scale,
                        noise_scale=noise_scale,
                    )
                    if hasattr(syn_cfg, "sentence_silence"):
                        syn_cfg.sentence_silence = sentence_silence
                    pv.synthesize_wav(text, wf, syn_config=syn_cfg)
                else:  # legacy piper-tts 1.2 API
                    pv.synthesize(
                        text,
                        wf,
                        speaker_id=speaker_id,
                        length_scale=length_scale,
                        noise_scale=noise_scale,
                        sentence_silence=sentence_silence,
                    )
            return buf.getvalue()

    piper_bin = shutil.which("piper")
    if not piper_bin:
        exe_dir = Path(sys.executable).parent
        for scripts_dir in (exe_dir, exe_dir / "Scripts"):  # venv vs. embedded runtime layout
            for cand_name in ("piper.exe", "piper"):
                if (scripts_dir / cand_name).is_file():
                    piper_bin = str(scripts_dir / cand_name)
                    break
            if piper_bin:
                break

    if piper_bin:
        length_scale = 1.0 / speed
        with tempfile.TemporaryDirectory() as tmpdir:
            out_wav = Path(tmpdir) / "piper_out.wav"
            cmd = [
                piper_bin,
                "--model", str(model_path),
                "--config", str(cfg_path),
                "--output_file", str(out_wav),
                "--length_scale", f"{length_scale:.3f}",
                "--sentence_silence", f"{sentence_silence:.3f}",
            ]
            if speaker_id > 0:
                cmd.extend(["--speaker", str(speaker_id)])
            subprocess.run(
                cmd,
                input=text.encode("utf-8"),
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return out_wav.read_bytes()

    raise HTTPException(
        status_code=503,
        detail="پکیج piper-tts نصب نیست. دستور pip install piper-tts را در ترمینال اجرا کنید.",
    )


def _synth_language_aware_unit(
    unit_text: str,
    engine: str,
    persian_voice: str,
    pace: float,
    mode: str,
    piper_model: Optional[str],
    piper_speaker: int,
    bilingual_mode: bool,
    english_piper_model: Optional[str],
) -> bytes:
    en_path = None
    if bilingual_mode and english_piper_model:
        try:
            en_path, _ = find_piper_model_path(english_piper_model)
        except Exception:
            en_path = None

    if bilingual_mode and en_path is not None:
        bi_segs = split_bilingual_segments(unit_text)
    else:
        bi_segs = [(unit_text, False)]

    sub_wavs: List[bytes] = []
    for seg_txt, is_en in bi_segs:
        if is_en and en_path is not None:
            sub_wavs.append(
                synthesize_piper_single(
                    seg_txt,
                    model_filename=en_path.name,
                    speed=pace,
                    speaker_id=0,
                    sentence_silence=0.05,
                )
            )
        elif engine == "piper":
            sub_wavs.append(
                synthesize_piper_single(
                    seg_txt,
                    model_filename=piper_model,
                    speed=pace,
                    speaker_id=piper_speaker,
                )
            )
        else:
            sub_wavs.append(
                synthesize_persian_single(
                    seg_txt,
                    voice_id=persian_voice,
                    pace=pace,
                    mode=mode,
                )
            )
    return merge_wav_bytes(sub_wavs)


def synthesize_unified(
    text: str,
    engine: str = "persian_tts",
    voice: str = "female_narration.wav",
    dialogue_mode: bool = False,
    dialogue_voice: Optional[str] = None,
    pace: float = 1.0,
    mode: str = "split",
    piper_model: Optional[str] = None,
    piper_speaker: int = 0,
    is_heading: bool = False,
    normalize_numbers: bool = True,
    bilingual_mode: bool = False,
    english_piper_model: Optional[str] = None,
    studio_mastering: bool = True,
    use_cache: bool = True,
) -> Tuple[bytes, bool]:
    raw_text = text.strip()
    if not raw_text:
        raise HTTPException(status_code=400, detail="متن خالی است")

    proc_text = normalize_persian_numbers_and_symbols(raw_text) if normalize_numbers else raw_text

    c_payload = {
        "v": 41,
        "text": proc_text,
        "engine": engine,
        "voice": voice,
        "dialogue_mode": dialogue_mode,
        "dialogue_voice": dialogue_voice or "",
        "pace": round(float(pace), 2),
        "mode": mode,
        "piper_model": piper_model or "",
        "piper_speaker": int(piper_speaker),
        "is_heading": bool(is_heading),
        "bilingual_mode": bool(bilingual_mode),
        "english_piper_model": english_piper_model or "",
        "studio_mastering": bool(studio_mastering),
    }
    h = cache_key_for(c_payload)
    cache_file = CACHE_DIR / f"{h}.wav"
    if use_cache and cache_file.is_file():
        return cache_file.read_bytes(), True

    if dialogue_mode and dialogue_voice and dialogue_voice != voice:
        dlg_segments = split_dialogue_segments(proc_text)
    else:
        dlg_segments = [(proc_text, False)]

    part_wavs: List[bytes] = []
    sr = 24000 if engine == "persian_tts" else 22050

    if is_heading:
        part_wavs.append(make_silence_wav(0.55, sr))

    for seg_text, is_dlg in dlg_segments:
        chosen_fa_voice = dialogue_voice if (is_dlg and dialogue_voice) else voice
        chosen_fa_piper = dialogue_voice if (is_dlg and dialogue_voice and engine == "piper") else piper_model
        w = _synth_language_aware_unit(
            unit_text=seg_text,
            engine=engine,
            persian_voice=chosen_fa_voice,
            pace=pace,
            mode=mode,
            piper_model=chosen_fa_piper,
            piper_speaker=piper_speaker,
            bilingual_mode=bilingual_mode,
            english_piper_model=english_piper_model,
        )
        part_wavs.append(w)

    if is_heading:
        part_wavs.append(make_silence_wav(0.75, sr))

    merged = merge_wav_bytes(part_wavs)
    if studio_mastering:
        merged = apply_studio_mastering(merged)

    if use_cache:
        try:
            cache_file.write_bytes(merged)
        except Exception:
            pass
    return merged, False


# ---------------------------------------------------------------------------
# API Schemas
# ---------------------------------------------------------------------------
class TTSRequest(BaseModel):
    text: str
    engine: str = "persian_tts"
    voice: str = "female_narration.wav"
    dialogue_mode: bool = False
    dialogue_voice: Optional[str] = None
    pace: float = 1.0
    mode: str = "split"
    piper_model: Optional[str] = None
    piper_speaker: int = 0
    is_heading: bool = False
    normalize_numbers: bool = True
    bilingual_mode: bool = False
    english_piper_model: Optional[str] = None
    studio_mastering: bool = True


class NormalizePreviewRequest(BaseModel):
    text: str


class PhonemizeRequest(BaseModel):
    text: str
    mode: str = "split"


class PhonemeTTSRequest(BaseModel):
    phonemes: str
    voice: str = "female_narration.wav"
    pace: float = 1.0


class ExportItem(BaseModel):
    text: str
    is_heading: bool = False


class AudiobookExportRequest(BaseModel):
    title: str = "کتاب_صوتی"
    format: str = "mp3"
    engine: str = "persian_tts"
    voice: str = "female_narration.wav"
    dialogue_mode: bool = False
    dialogue_voice: Optional[str] = None
    pace: float = 1.0
    mode: str = "split"
    piper_model: Optional[str] = None
    piper_speaker: int = 0
    normalize_numbers: bool = True
    bilingual_mode: bool = False
    english_piper_model: Optional[str] = None
    studio_mastering: bool = True
    ambient_preset: str = "none"
    ambient_level: float = 0.35
    include_subtitles: bool = True
    items: List[ExportItem]


class ModelDownloadRequest(BaseModel):
    target: str


class HardwareSelectRequest(BaseModel):
    provider: str
    piper_cuda: bool = False


class PodcastRequest(BaseModel):
    text: str
    model: str = "auto"
    host_name: str = "سارا"
    guest_name: str = "امیر"


# ---------------------------------------------------------------------------
# Basic Routes & Status
# ---------------------------------------------------------------------------
@app.get("/")
async def serve_frontend():
    return FileResponse(HTML_FILE, headers={"Cache-Control": "no-cache"})


# App-shell files of the PWA front-end (index.html is the same file GitHub Pages serves)
@app.get("/manifest.json")
async def serve_manifest():
    return FileResponse(MANIFEST_FILE, media_type="application/manifest+json")


@app.get("/sw.js")
async def serve_sw():
    return FileResponse(ROOT_DIR / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/icon.svg")
async def serve_icon():
    return FileResponse(ROOT_DIR / "icon.svg", media_type="image/svg+xml")


# Locally bundled front-end libraries & fonts (offline operation, no CDN needed)
if VENDOR_DIR.is_dir():
    from fastapi.staticfiles import StaticFiles

    app.mount("/vendor", StaticFiles(directory=str(VENDOR_DIR)), name="vendor")


@app.get("/api/version")
async def api_version():
    return {"name": APP_NAME, "version": APP_VERSION}


@app.exception_handler(Exception)
async def _unhandled_exception(request, exc):
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    from fastapi.responses import JSONResponse

    return JSONResponse(
        status_code=500,
        content={"detail": f"خطای داخلی برنامه: {exc}. جزئیات در پوشه‌ی logs ثبت شد."},
    )


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


@app.get("/api/status")
async def api_status():
    import onnxruntime as ort

    onnx_dir = discover_persian_onnx_dir()
    p_ready = onnx_dir is not None
    piper_list = list_piper_models()
    fa_piper = [m for m in piper_list if m["lang"] == "fa"]
    en_piper = [m for m in piper_list if m["lang"] == "en"]
    ffmpeg_bin = find_ffmpeg_executable()
    mp3_ready = ffmpeg_bin is not None or (importlib.util.find_spec("lameenc") is not None)
    ocr_engine = detect_ocr_backend()

    cache_files = list(CACHE_DIR.glob("*.wav"))
    cache_mb = round(sum(f.stat().st_size for f in cache_files) / (1024 * 1024), 2)

    lan_ip = get_lan_ip()
    return {
        "version": APP_VERSION,
        "gateway": "online",
        "single_process": True,
        "persian_tts": {
            "online": p_ready,
            "onnx_dir": str(onnx_dir) if onnx_dir else None,
            "loaded": _pocket_engine is not None,
            "device": _pocket_engine.device_label if _pocket_engine is not None else None,
        },
        "piper": {
            "online": len(fa_piper) > 0,
            "active_model": _active_piper_model or (fa_piper[0]["filename"] if fa_piper else None),
            "models": fa_piper,
            "english_models": en_piper,
            "cuda": _piper_use_cuda,
        },
        "hardware": {
            "available_providers": ort.get_available_providers(),
            "selected_ep": os.environ.get("PARSIGO_EP", "auto"),
            "active_device": _pocket_engine.device_label if _pocket_engine is not None else "آماده بارگذاری",
        },
        "network": {
            "bound_host": _bound_host,
            "port": _bound_port,
            "lan_ip": lan_ip,
            "lan_url": f"http://{lan_ip}:{_bound_port}",
            "lan_accessible": _bound_host == "0.0.0.0",
        },
        "ffmpeg_available": ffmpeg_bin is not None,
        "mp3_encoder_ready": mp3_ready,
        "server_ocr": ocr_engine,
        "cache": {
            "count": len(cache_files),
            "size_mb": cache_mb,
        },
    }


@app.post("/api/normalize-preview")
async def api_normalize_preview(req: NormalizePreviewRequest):
    return {"normalized": normalize_persian_numbers_and_symbols(req.text)}


@app.post("/api/tts")
async def api_tts(req: TTSRequest):
    wav_bytes, hit = synthesize_unified(
        text=req.text,
        engine=req.engine,
        voice=req.voice,
        dialogue_mode=req.dialogue_mode,
        dialogue_voice=req.dialogue_voice,
        pace=req.pace,
        mode=req.mode,
        piper_model=req.piper_model,
        piper_speaker=req.piper_speaker,
        is_heading=req.is_heading,
        normalize_numbers=req.normalize_numbers,
        bilingual_mode=req.bilingual_mode,
        english_piper_model=req.english_piper_model,
        studio_mastering=req.studio_mastering,
        use_cache=True,
    )
    return Response(
        content=wav_bytes,
        media_type="audio/wav",
        headers={"X-Cache": "HIT" if hit else "MISS", "X-Engine": req.engine},
    )


@app.post("/api/tts/mp3")
async def api_tts_mp3(req: TTSRequest):
    wav_bytes, hit = synthesize_unified(
        text=req.text,
        engine=req.engine,
        voice=req.voice,
        dialogue_mode=req.dialogue_mode,
        dialogue_voice=req.dialogue_voice,
        pace=req.pace,
        mode=req.mode,
        piper_model=req.piper_model,
        piper_speaker=req.piper_speaker,
        is_heading=req.is_heading,
        normalize_numbers=req.normalize_numbers,
        bilingual_mode=req.bilingual_mode,
        english_piper_model=req.english_piper_model,
        studio_mastering=req.studio_mastering,
        use_cache=True,
    )
    try:
        mp3_bytes = encode_wav_bytes_to_mp3_bytes(wav_bytes)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return Response(
        content=mp3_bytes,
        media_type="audio/mpeg",
        headers={"X-Cache": "HIT" if hit else "MISS", "X-Engine": req.engine},
    )


@app.post("/api/tts/stream")
async def api_tts_stream(req: TTSRequest):
    text = req.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="متن خالی است")

    clauses = [c.strip() for c in re.split(r"(?<=[،؛:!؟.])\s+", text) if c.strip()]
    if not clauses:
        clauses = [text]

    def _chunk_generator():
        for idx, clause in enumerate(clauses):
            wav_b, _hit = synthesize_unified(
                text=clause,
                engine=req.engine,
                voice=req.voice,
                dialogue_mode=req.dialogue_mode,
                dialogue_voice=req.dialogue_voice,
                pace=req.pace,
                mode=req.mode,
                piper_model=req.piper_model,
                piper_speaker=req.piper_speaker,
                is_heading=(req.is_heading and idx == 0),
                normalize_numbers=req.normalize_numbers,
                bilingual_mode=req.bilingual_mode,
                english_piper_model=req.english_piper_model,
                studio_mastering=req.studio_mastering,
                use_cache=True,
            )
            yield struct.pack(">I", len(wav_b)) + wav_b

    return StreamingResponse(_chunk_generator(), media_type="application/octet-stream")


# ---------------------------------------------------------------------------
# Voices, Ambient Upload & G2P Phoneme Routes
# ---------------------------------------------------------------------------
@app.get("/api/voices")
async def api_voices():
    out = []
    if PERSIAN_VOICES_DIR.is_dir():
        for f in sorted(PERSIAN_VOICES_DIR.glob("*.wav")):
            name, desc = BUILTIN_VOICE_META.get(f.name, (f.stem, ""))
            out.append({"id": f.name, "name": name, "desc": desc, "builtin": True})
    if PERSIAN_UPLOADS_DIR.is_dir():
        for f in sorted(PERSIAN_UPLOADS_DIR.glob("*.wav")):
            out.append({
                "id": f"upload:{f.name}",
                "name": f.name[:22],
                "desc": "صدای کلون‌شده کاربر",
                "builtin": False,
            })
    return {"voices": out}


@app.post("/api/voice/upload")
async def api_upload_voice(file: UploadFile = File(...)):
    import soundfile as sf
    import scipy.signal as sig

    data = await file.read()
    try:
        wav, sr = sf.read(io.BytesIO(data))
    except Exception:
        raise HTTPException(status_code=400, detail="فایل صوتی خوانده نشد — فرمت WAV پیشنهاد می‌شود")

    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    wav = wav.astype(np.float32)

    target_sr = 24000
    onnx_dir = discover_persian_onnx_dir()
    if onnx_dir and (onnx_dir / "manifest.json").is_file():
        try:
            target_sr = int(
                json.loads((onnx_dir / "manifest.json").read_text(encoding="utf-8"))["constants"]["sample_rate"]
            )
        except Exception:
            pass

    if sr != target_sr:
        g = np.gcd(int(sr), target_sr)
        wav = sig.resample_poly(wav, target_sr // g, sr // g).astype(np.float32)
    if len(wav) < target_sr:
        raise HTTPException(status_code=400, detail="صدای مرجع باید حداقل ۱ ثانیه باشد")
    wav = wav[: 5 * target_sr]

    vid = f"upload:{uuid.uuid4().hex[:8]}.wav"
    sf.write(PERSIAN_UPLOADS_DIR / vid[7:], wav, target_sr, format="WAV")
    return {"id": vid, "name": vid[7:], "seconds": round(len(wav) / target_sr, 1)}


@app.post("/api/ambient/upload")
async def api_upload_ambient(file: UploadFile = File(...)):
    data = await file.read()
    ext = Path(file.filename or "ambient.wav").suffix.lower() or ".wav"
    aid = f"ambient_{uuid.uuid4().hex[:8]}{ext}"
    (AMBIENT_DIR / aid).write_bytes(data)
    return {"id": f"upload:{aid}", "name": file.filename or aid}


@app.post("/api/piper/select-model")
async def api_select_piper_model(payload: dict):
    model_name = payload.get("model")
    if not model_name:
        raise HTTPException(status_code=400, detail="نام مدل مشخص نشده است")
    _pv, chosen, _mp, _cp = get_piper_voice(model_name)
    return {"active_model": chosen}


@app.post("/api/phonemize")
async def api_phonemize(req: PhonemizeRequest):
    from tts_onnx import plan_phrases, pack_phrases

    text = req.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="متن خالی است")
    eng = get_pocket_engine()
    phonemes_all = []
    with _pocket_lock:
        for sent in re.split(r"(?<=[.!؟])\s+", text):
            sent = sent.strip()
            if not sent:
                continue
            try:
                plan = plan_phrases(sent, eng._g2p, eng.sp)
            except ValueError as e:
                raise HTTPException(status_code=400, detail="متن فارسی معتبری پیدا نشد") from e
            if req.mode == "pack":
                plan = pack_phrases(plan)
            phonemes_all.extend(p.replace("1", "") for p, _ in plan)
    return {"phonemes": " ".join(phonemes_all).strip()}


@app.post("/api/tts-phonemes")
async def api_tts_phonemes(req: PhonemeTTSRequest):
    phonemes = req.phonemes.strip()
    if not phonemes:
        raise HTTPException(status_code=400, detail="فونم خالی است")
    if any("\u0600" <= ch <= "\u06FF" for ch in phonemes):
        raise HTTPException(status_code=400, detail="در کادر واج‌ها فقط واج‌های لاتین وارد کنید")

    eng = get_pocket_engine()
    vpath = resolve_persian_voice_path(req.voice)
    pace = float(min(max(req.pace, 0.6), 1.5))
    with _pocket_lock:
        audio = eng.synthesize(phonemes, vpath, pace=pace)
    if len(audio) == 0:
        raise HTTPException(status_code=400, detail="صوتی تولید نشد")
    wav_bytes = float_audio_to_wav_bytes(audio, eng.sample_rate)
    return Response(content=wav_bytes, media_type="audio/wav")


# ---------------------------------------------------------------------------
# Hardware Acceleration Control & Live RTF Benchmark
# ---------------------------------------------------------------------------
@app.post("/api/hardware/select")
async def api_hardware_select(req: HardwareSelectRequest):
    global _pocket_engine, _piper_use_cuda
    ep = req.provider.lower()
    if ep not in ("auto", "cpu", "cuda", "dml"):
        raise HTTPException(status_code=400, detail="ارائه‌دهنده سخت‌افزاری نامعتبر است")
    os.environ["PARSIGO_EP"] = ep
    with _pocket_lock:
        _pocket_engine = None
    with _piper_lock:
        _piper_use_cuda = bool(req.piper_cuda)
        _piper_voices.clear()

    device_msg = "تنظیم شد"
    if persian_model_ready():
        eng = get_pocket_engine()
        device_msg = eng.device_label
    return {"selected_ep": ep, "active_device": device_msg, "piper_cuda": _piper_use_cuda}


@app.post("/api/hardware/benchmark")
async def api_hardware_benchmark():
    sample = "سلام، این یک آزمایش سرعت پردازش صدا در آواکتاب است."
    t0 = time.perf_counter()
    if persian_model_ready():
        wav_b, _ = synthesize_unified(sample, engine="persian_tts", use_cache=False)
    elif list_piper_models():
        wav_b, _ = synthesize_unified(sample, engine="piper", use_cache=False)
    else:
        raise HTTPException(status_code=400, detail="هیچ مدل محلی برای بنچمارک نصب نیست")
    elapsed = time.perf_counter() - t0
    with wave.open(io.BytesIO(wav_b), "rb") as wf:
        audio_dur = wf.getnframes() / float(wf.getframerate())
    rtf = round(elapsed / max(0.01, audio_dur), 3)
    return {
        "audio_seconds": round(audio_dur, 2),
        "compute_seconds": round(elapsed, 2),
        "rtf": rtf,
        "speed_multiplier": round(1.0 / max(0.01, rtf), 2),
    }


# ---------------------------------------------------------------------------
# Podcast Dialogue Generator
# ---------------------------------------------------------------------------
@app.get("/api/ollama/models")
async def api_ollama_models():
    try:
        req = urllib.request.Request("http://127.0.0.1:11434/api/tags")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = [m["name"] for m in data.get("models", [])]
        return {"online": True, "models": models}
    except Exception:
        return {"online": False, "models": []}


def _offline_podcast_script(text: str, host: str, guest: str) -> str:
    sents = [s.strip() for s in re.split(r"(?<=[.!؟])\s+", text.strip()) if len(s.strip()) > 10]
    if not sents:
        return text
    lines = [
        f"# پادکست مرور عمیق با اجرای {host} و {guest}",
        f"{host}: سلام و خوش آمدید! امروز می‌خواهیم نکات کلیدی این بخش از کتاب را با هم مرور کنیم.",
    ]
    prompts = [
        f"{host}: نکته اصلی که در این قسمت مطرح می‌شود چیست؟",
        f"{host}: چه توضیح بیشتری درباره این موضوع وجود دارد؟",
        f"{host}: چطور می‌توانیم این مفهوم را بهتر به خاطر بسپاریم؟",
        f"{host}: و در ادامه نویسنده به چه نتیجه‌ای می‌رسد؟",
    ]
    step = max(1, len(sents) // 4)
    p_idx = 0
    for i in range(0, len(sents), step):
        chunk = " ".join(sents[i : i + step])
        lines.append(prompts[p_idx % len(prompts)])
        lines.append(f"«{chunk}»")
        p_idx += 1
    lines.append(f"{host}: سپاسگزارم {guest} جان، جمع‌بندی بسیار روشنی بود.")
    return "\n".join(lines)


@app.post("/api/podcast/generate")
async def api_podcast_generate(req: PodcastRequest):
    raw = req.text.strip()[:4500]
    if not raw:
        raise HTTPException(status_code=400, detail="متن خالی است")

    ollama_info = await api_ollama_models()
    if ollama_info["online"] and ollama_info["models"]:
        chosen_model = req.model if (req.model != "auto" and req.model in ollama_info["models"]) else ollama_info["models"][0]
        prompt = (
            f"متن زیر را به یک گفت‌وگوی آموزشی کوتاه، روان و جذاب فارسی بین دو مجری پادکست ({req.host_name} و {req.guest_name}) تبدیل کن. "
            f"قانون بسیار مهم: تمام جملات {req.host_name} را بدون گیومه بنویس و تمام جملات {req.guest_name} را دقیقاً داخل گیومه «...» قرار بده تا سیستم دوصدا بتواند صدای هر کدام را جداگانه بخواند.\n\n"
            f"متن کتاب:\n{raw}"
        )
        try:
            body = json.dumps({"model": chosen_model, "prompt": prompt, "stream": False}).encode("utf-8")
            http_req = urllib.request.Request(
                "http://127.0.0.1:11434/api/generate",
                data=body,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(http_req, timeout=90) as resp:
                res_data = json.loads(resp.read().decode("utf-8"))
            script = res_data.get("response", "").strip()
            if script:
                return {"script": script, "source": f"Ollama ({chosen_model})"}
        except Exception:
            pass

    return {
        "script": _offline_podcast_script(raw, req.host_name, req.guest_name),
        "source": "موتور آفلاین داخلی",
    }


# ---------------------------------------------------------------------------
# Cache Management & Document Extraction
# ---------------------------------------------------------------------------
@app.delete("/api/cache/clear")
async def api_cache_clear():
    removed = 0
    for f in CACHE_DIR.glob("*.wav"):
        try:
            f.unlink()
            removed += 1
        except Exception:
            pass
    return {"removed": removed}


@app.post("/api/extract-doc")
async def api_extract_doc(file: UploadFile = File(...)):
    filename = (file.filename or "").lower()
    raw = await file.read()

    blocks: List[Dict[str, Any]] = []
    title = Path(file.filename or "کتاب").stem

    if filename.endswith(".docx"):
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        for p in root.findall(".//w:body/w:p", ns):
            texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
            para = "".join(texts).strip()
            if not para:
                continue
            pstyle = p.find(".//w:pPr/w:pStyle", ns)
            style_val = pstyle.attrib.get(f"{{{ns['w']}}}val", "") if pstyle is not None else ""
            is_h = style_val.lower().startswith("heading") or bool(re.match(r"^(فصل|بخش|گفتار)\s+", para))
            blocks.append({"text": para, "is_heading": is_h})

    elif filename.endswith(".epub"):
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            container_xml = ET.fromstring(zf.read("META-INF/container.xml"))
            rootfile = container_xml.find(".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
            opf_path = rootfile.attrib["full-path"]
            opf_dir = str(Path(opf_path).parent)
            opf_dir = "" if opf_dir == "." else opf_dir

            opf_xml = ET.fromstring(zf.read(opf_path))
            ns_opf = {"opf": "http://www.idpf.org/2007/opf"}
            manifest = {}
            for item in opf_xml.findall(".//opf:manifest/opf:item", ns_opf):
                manifest[item.attrib["id"]] = item.attrib["href"]

            spine_items = []
            for itemref in opf_xml.findall(".//opf:spine/opf:itemref", ns_opf):
                idref = itemref.attrib.get("idref")
                if idref in manifest:
                    href = manifest[idref]
                    full_href = f"{opf_dir}/{href}" if opf_dir else href
                    spine_items.append(full_href)

            for href in spine_items:
                if href not in zf.namelist():
                    continue
                xhtml = zf.read(href).decode("utf-8", errors="ignore")
                for m in re.finditer(r"<(h[1-4]|p|div|li)\b[^>]*>(.*?)</\1>", xhtml, flags=re.I | re.S):
                    tag = m.group(1).lower()
                    inner = re.sub(r"<[^>]+>", " ", m.group(2))
                    inner = re.sub(r"\s+", " ", inner).strip()
                    if len(inner) < 2:
                        continue
                    is_h = tag in ("h1", "h2", "h3") or bool(re.match(r"^(فصل|بخش|گفتار)\s+", inner))
                    blocks.append({"text": inner, "is_heading": is_h})
    else:
        raise HTTPException(status_code=400, detail="فرمت فایل پشتیبانی نمی‌شود (فقط .epub و .docx)")

    if not blocks:
        raise HTTPException(status_code=400, detail="متن قابل خواندنی در فایل یافت نشد")

    return {"title": title, "blocks": blocks}


def detect_ocr_backend() -> Optional[str]:
    if importlib.util.find_spec("rapidocr_onnxruntime") is not None:
        return "rapidocr"
    if importlib.util.find_spec("pytesseract") is not None and shutil.which("tesseract"):
        return "tesseract"
    if importlib.util.find_spec("easyocr") is not None:
        return "easyocr"
    return None


@app.post("/api/ocr")
async def api_ocr(file: UploadFile = File(...)):
    backend = detect_ocr_backend()
    if backend is None:
        raise HTTPException(status_code=501, detail="موتور OCR سمت سرور نصب نیست")
    img_bytes = await file.read()
    try:
        if backend == "rapidocr":
            from rapidocr_onnxruntime import RapidOCR

            ocr = RapidOCR()
            res, _ = ocr(img_bytes)
            lines = [item[1] for item in (res or []) if len(item) >= 2]
            return {"text": "\n".join(lines), "backend": "rapidocr"}
        elif backend == "tesseract":
            import pytesseract
            from PIL import Image

            img = Image.open(io.BytesIO(img_bytes))
            txt = pytesseract.image_to_string(img, lang="fas+eng")
            return {"text": txt.strip(), "backend": "tesseract"}
        elif backend == "easyocr":
            import easyocr

            reader = easyocr.Reader(["fa", "en"], gpu=False)
            res = reader.readtext(img_bytes, detail=0)
            return {"text": "\n".join(res), "backend": "easyocr"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"خطا در پردازش OCR: {e}")


# ---------------------------------------------------------------------------
# Full Audiobook Export (Guaranteed MP3 + WAV + M4B + .SRT & .LRC)
# ---------------------------------------------------------------------------
def _fmt_srt_time(sec: float) -> str:
    ms_total = int(round(max(0.0, sec) * 1000))
    hh, rem = divmod(ms_total, 3600000)
    mm, rem = divmod(rem, 60000)
    ss, ms = divmod(rem, 1000)
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def _fmt_lrc_time(sec: float) -> str:
    cs_total = int(round(max(0.0, sec) * 100))
    mm, rem = divmod(cs_total, 6000)
    ss, cs = divmod(rem, 100)
    return f"[{mm:02d}:{ss:02d}.{cs:02d}]"


def _run_audiobook_export(job_id: str, req: AudiobookExportRequest):
    job = _export_jobs[job_id]
    try:
        total = len(req.items)
        wav_segments: List[bytes] = []
        chapters: List[Tuple[str, float, float]] = []
        subtitle_entries: List[Tuple[int, float, float, str]] = []

        elapsed_sec = 0.0
        current_chap_title = "شروع کتاب"
        current_chap_start = 0.0

        for idx, item in enumerate(req.items):
            if job.get("cancelled"):
                job["status"] = "cancelled"
                return
            job["current"] = idx + 1
            job["percent"] = int(((idx + 1) / max(1, total)) * 88)
            job["stage"] = f"در حال تولید صوت جمله {idx + 1} از {total}..."

            if item.is_heading and elapsed_sec > current_chap_start + 0.5:
                chapters.append((current_chap_title, current_chap_start, elapsed_sec))
                current_chap_title = item.text[:60]
                current_chap_start = elapsed_sec
            elif item.is_heading and idx == 0:
                current_chap_title = item.text[:60]

            w, _hit = synthesize_unified(
                text=item.text,
                engine=req.engine,
                voice=req.voice,
                dialogue_mode=req.dialogue_mode,
                dialogue_voice=req.dialogue_voice,
                pace=req.pace,
                mode=req.mode,
                piper_model=req.piper_model,
                piper_speaker=req.piper_speaker,
                is_heading=item.is_heading,
                normalize_numbers=req.normalize_numbers,
                bilingual_mode=req.bilingual_mode,
                english_piper_model=req.english_piper_model,
                studio_mastering=req.studio_mastering,
                use_cache=True,
            )
            wav_segments.append(w)
            with wave.open(io.BytesIO(w), "rb") as wf:
                dur = wf.getnframes() / float(wf.getframerate())
            subtitle_entries.append((idx + 1, elapsed_sec, elapsed_sec + dur, item.text))
            elapsed_sec += dur

        chapters.append((current_chap_title, current_chap_start, elapsed_sec))

        job["stage"] = "در حال ادغام قطعات صوتی..."
        job["percent"] = 90
        merged_wav = merge_wav_bytes(wav_segments)

        if req.ambient_preset and req.ambient_preset != "none":
            job["stage"] = "در حال میکس صدای محیطی با Auto-Ducking..."
            job["percent"] = 93
            merged_wav = mix_ambient_with_ducking(merged_wav, req.ambient_preset, req.ambient_level)

        safe_title = re.sub(r"[^\w\u0600-\u06FF\-_ ]+", "", req.title).strip() or "audiobook"
        wav_out = EXPORTS_DIR / f"{job_id}_{safe_title}.wav"
        wav_out.write_bytes(merged_wav)

        if req.include_subtitles:
            srt_lines = []
            lrc_lines = [f"[ti:{safe_title}]", "[ar:آواکتاب]"]
            for s_idx, s_start, s_end, s_txt in subtitle_entries:
                srt_lines.append(f"{s_idx}\n{_fmt_srt_time(s_start)} --> {_fmt_srt_time(s_end)}\n{s_txt}\n")
                lrc_lines.append(f"{_fmt_lrc_time(s_start)}{s_txt}")
            srt_file = EXPORTS_DIR / f"{job_id}_{safe_title}.srt"
            lrc_file = EXPORTS_DIR / f"{job_id}_{safe_title}.lrc"
            srt_file.write_text("\n".join(srt_lines), encoding="utf-8")
            lrc_file.write_text("\n".join(lrc_lines), encoding="utf-8")
            job["srt_filename"] = srt_file.name
            job["srt_url"] = f"/api/audiobook/file/{srt_file.name}"
            job["lrc_filename"] = lrc_file.name
            job["lrc_url"] = f"/api/audiobook/file/{lrc_file.name}"

        fmt = req.format.lower()
        final_file = wav_out

        if fmt == "mp3":
            job["stage"] = "در حال تبدیل نهایی به فرمت MP3..."
            job["percent"] = 96
            try:
                mp3_bytes = encode_wav_bytes_to_mp3_bytes(merged_wav)
                mp3_out = EXPORTS_DIR / f"{job_id}_{safe_title}.mp3"
                mp3_out.write_bytes(mp3_bytes)
                final_file = mp3_out
            except Exception as mp3_err:
                job["warning"] = f"تبدیل MP3 ناموفق بود ({mp3_err})؛ خروجی WAV ذخیره شد."

        elif fmt == "m4b":
            ffmpeg_bin = find_ffmpeg_executable()
            if not ffmpeg_bin:
                job["warning"] = "ابزار ffmpeg یافت نشد؛ خروجی صوتی با فرمت WAV ذخیره شد."
            else:
                job["stage"] = "در حال ساخت کتاب صوتی فصل‌بندی‌شده M4B..."
                job["percent"] = 96
                m4b_out = EXPORTS_DIR / f"{job_id}_{safe_title}.m4b"
                meta_file = EXPORTS_DIR / f"{job_id}_chapters.txt"
                lines = [";FFMETADATA1", f"title={safe_title}", "artist=آواکتاب"]
                for c_title, c_start, c_end in chapters:
                    lines.extend([
                        "[CHAPTER]",
                        "TIMEBASE=1/1000",
                        f"START={int(c_start * 1000)}",
                        f"END={int(max(c_start + 0.1, c_end) * 1000)}",
                        f"title={c_title}",
                    ])
                meta_file.write_text("\n".join(lines), encoding="utf-8")
                subprocess.run(
                    [
                        ffmpeg_bin, "-y",
                        "-i", str(wav_out),
                        "-i", str(meta_file),
                        "-map_metadata", "1",
                        "-c:a", "aac", "-b:a", "96k",
                        str(m4b_out),
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                final_file = m4b_out

        job["status"] = "completed"
        job["percent"] = 100
        job["stage"] = f"فایل {final_file.suffix.upper().lstrip('.')} کتاب صوتی آماده دانلود است!"
        job["filename"] = final_file.name
        job["download_url"] = f"/api/audiobook/file/{final_file.name}"
    except Exception as e:
        job["status"] = "failed"
        job["error"] = str(e)


@app.post("/api/audiobook/export")
async def api_audiobook_export(req: AudiobookExportRequest):
    if not req.items:
        raise HTTPException(status_code=400, detail="هیچ جمله‌ای برای تبدیل وجود ندارد")
    job_id = uuid.uuid4().hex[:10]
    _export_jobs[job_id] = {
        "job_id": job_id,
        "status": "running",
        "current": 0,
        "total": len(req.items),
        "percent": 1,
        "stage": "آماده‌سازی صف پردازش...",
    }
    threading.Thread(target=_run_audiobook_export, args=(job_id, req), daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/audiobook/status/{job_id}")
async def api_audiobook_status(job_id: str):
    job = _export_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="شناسه پردازش یافت نشد")
    return job


@app.get("/api/audiobook/file/{filename}")
async def api_audiobook_file(filename: str):
    safe_name = Path(filename).name
    fpath = EXPORTS_DIR / safe_name
    if not fpath.is_file():
        raise HTTPException(status_code=404, detail="فایل روی دیسک یافت نشد")
    return FileResponse(fpath, filename=safe_name)


# ---------------------------------------------------------------------------
# In-App Model Downloader
# ---------------------------------------------------------------------------
@app.get("/api/models/status")
async def api_models_status():
    installed_files = {p.name for p in discover_piper_onnx_files()}
    piper_catalog = []
    for key, meta in PIPER_VOICE_CATALOG.items():
        piper_catalog.append({
            "key": key,
            "lang": meta["lang"],
            "label": meta["label"],
            "filename": meta["filename"],
            "installed": meta["filename"] in installed_files,
        })
    custom_models = [
        m for m in list_piper_models()
        if m["filename"] not in {v["filename"] for v in PIPER_VOICE_CATALOG.values()}
    ]
    return {
        "persian_tts_installed": persian_model_ready(),
        "missing_persian_files": missing_persian_files_report(),
        "persian_onnx_dir": str(discover_persian_onnx_dir() or PERSIAN_ONNX_DIR),
        "piper_models_dir": str(PIPER_MODELS_DIR),
        "piper_voices": piper_catalog,
        "custom_piper_models": custom_models,
        "tasks": _download_tasks,
    }


def _download_with_progress(url: str, dest: Path, task: dict, base_pct: float, span_pct: float, label: str):
    tmp_dest = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(4):
        try:
            existing_bytes = tmp_dest.stat().st_size if tmp_dest.is_file() else 0
            headers = {"User-Agent": "AvaKetab-Unified/4.2"}
            if existing_bytes > 0:
                headers["Range"] = f"bytes={existing_bytes}-"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=180) as resp:
                status = getattr(resp, "status", 200)
                if status == 200:
                    existing_bytes = 0
                content_len = int(resp.headers.get("Content-Length") or 0)
                total_bytes = existing_bytes + content_len if content_len > 0 else 0
                downloaded = existing_bytes
                mode = "ab" if (existing_bytes > 0 and status == 206) else "wb"
                with open(tmp_dest, mode) as out:
                    while True:
                        chunk = resp.read(1024 * 256)
                        if not chunk:
                            break
                        out.write(chunk)
                        downloaded += len(chunk)
                        if total_bytes > 0:
                            frac = min(1.0, downloaded / total_bytes)
                            task["percent"] = round(base_pct + frac * span_pct, 1)
                            mb_done = round(downloaded / (1024 * 1024), 1)
                            mb_tot = round(total_bytes / (1024 * 1024), 1)
                            task["message"] = f"{label} ({mb_done} / {mb_tot} MB)"
            tmp_dest.replace(dest)
            return
        except Exception as e:
            if attempt == 3:
                raise
            task["message"] = f"تلاش مجدد ({attempt + 2}/4) برای {label}..."
            time.sleep(2)


def _worker_download_model(target: str):
    task = _download_tasks[target]
    try:
        if target == "persian_tts":
            task["message"] = "در حال دریافت فهرست فایل‌های پارسی‌گو از HuggingFace..."
            api_url = "https://huggingface.co/api/models/Nimaone/pocket-tts-farsi-v2-onnx"
            req = urllib.request.Request(api_url, headers={"User-Agent": "AvaKetab-Unified/4.1"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                info = json.loads(resp.read().decode("utf-8"))
            siblings = [
                s["rfilename"]
                for s in info.get("siblings", [])
                if not s["rfilename"].startswith(".") and s["rfilename"] != "README.md"
            ]
            total_steps = len(siblings) + 1
            step = 0

            for fname in siblings:
                dest = PERSIAN_ONNX_DIR / fname
                dest.parent.mkdir(parents=True, exist_ok=True)
                url = f"https://huggingface.co/Nimaone/pocket-tts-farsi-v2-onnx/resolve/main/{fname}"
                _download_with_progress(
                    url, dest, task,
                    base_pct=(step / total_steps) * 100,
                    span_pct=(1 / total_steps) * 100,
                    label=f"دانلود {fname}",
                )
                step += 1

            tok_dest = PERSIAN_V2_DIR / "tokenizer_ph.model"
            _download_with_progress(
                "https://huggingface.co/mehdi-hf/pocket-tts-farsi-v2/resolve/main/tokenizer_ph.model",
                tok_dest, task,
                base_pct=(step / total_steps) * 100,
                span_pct=(1 / total_steps) * 100,
                label="دانلود tokenizer_ph.model",
            )

            task["status"] = "completed"
            task["percent"] = 100
            task["message"] = "مدل ONNX پارسی‌گو با موفقیت نصب شد!"

        elif target in PIPER_VOICE_CATALOG:
            meta = PIPER_VOICE_CATALOG[target]
            onnx_dest = PIPER_MODELS_DIR / meta["filename"]
            json_dest = PIPER_MODELS_DIR / f"{meta['filename']}.json"
            _download_with_progress(
                meta["onnx_url"], onnx_dest, task,
                base_pct=0, span_pct=95,
                label=f"دانلود مدل {meta['label']}",
            )
            _download_with_progress(
                meta["json_url"], json_dest, task,
                base_pct=95, span_pct=5,
                label="دانلود پیکربندی مدل",
            )
            task["status"] = "completed"
            task["percent"] = 100
            task["message"] = f"صدای {meta['label']} نصب شد!"
        else:
            raise ValueError(f"مدل ناشناخته: {target}")
    except Exception as e:
        log.exception("Model download failed: %s", target)
        task["status"] = "failed"
        task["message"] = f"خطا در دانلود (اتصال اینترنت را بررسی کنید یا مدل را آفلاین نصب کنید): {e}"


@app.post("/api/models/download")
async def api_models_download(req: ModelDownloadRequest):
    if not ALLOW_ONLINE_DOWNLOADS:
        raise HTTPException(
            status_code=403,
            detail="دانلود اینترنتی مدل‌ها در config.ini غیرفعال است. مدل‌ها را به‌صورت آفلاین نصب کنید (راهنمای مدیر سیستم).",
        )
    target = req.target
    if target != "persian_tts" and target not in PIPER_VOICE_CATALOG:
        raise HTTPException(status_code=400, detail="مدل درخواستی نامعتبر است")
    existing = _download_tasks.get(target)
    if existing and existing.get("status") == "downloading":
        return existing
    _download_tasks[target] = {
        "target": target,
        "status": "downloading",
        "percent": 0,
        "message": "شروع دانلود...",
    }
    threading.Thread(target=_worker_download_model, args=(target,), daemon=True).start()
    return _download_tasks[target]


@app.get("/api/models/progress")
async def api_models_progress():
    return {"tasks": _download_tasks}


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------
def _port_is_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("0.0.0.0" if host == "0.0.0.0" else host, port))
            return True
        except OSError:
            return False


def _open_browser_when_ready(url: str, host: str, port: int, timeout: float = 60.0) -> None:
    def _worker():
        import webbrowser

        probe_host = "127.0.0.1" if host in ("0.0.0.0", "") else host
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with socket.create_connection((probe_host, port), timeout=1):
                    break
            except OSError:
                time.sleep(0.5)
        try:
            webbrowser.open(url)
        except Exception:
            log.warning("Could not open the browser automatically")

    threading.Thread(target=_worker, daemon=True).start()


def run_self_check() -> int:
    """Dependency/installation check used by the launcher and the build script. Returns exit code."""
    print(f"{APP_NAME} {APP_VERSION} — بررسی نصب")
    print(f"  Python: {sys.version.split()[0]} ({sys.executable})")
    ok = True
    required = ["fastapi", "uvicorn", "pydantic", "multipart", "onnxruntime", "numpy", "scipy",
                "sentencepiece", "soundfile"]
    optional = {"piper": "موتور Piper", "lameenc": "تبدیل MP3", "imageio_ffmpeg": "خروجی M4B",
                "pedalboard": "تنظیم سرعت/مسترینگ"}
    for mod in required:
        try:
            importlib.import_module(mod)  # a real import also catches missing DLLs (e.g. VC++ runtime)
            print(f"  [OK] {mod}")
        except Exception as e:
            ok = False
            print(f"  [X ] {mod}: {e}")
            if "DLL" in str(e):
                print("       → «Microsoft Visual C++ 2015-2022 Redistributable (x64)» را نصب کنید.")
    for mod, label in optional.items():
        found = importlib.util.find_spec(mod) is not None
        print(f"  [{'OK' if found else '--'}] {mod} ({label}{'' if found else ' — غیرفعال'})")
    for f in ("index.html", "vendor/tailwindcss.js", "persian_tts/scripts/tts_onnx.py"):
        exists = (ROOT_DIR / f).is_file()
        ok &= exists
        print(f"  [{'OK' if exists else 'X '}] {f}")
    print(f"  مدل پارسی‌گو: {'نصب است' if persian_model_ready() else 'نصب نیست (اختیاری)'}")
    print(f"  صداهای Piper: {len(list_piper_models())} مدل")
    print(f"  ffmpeg: {find_ffmpeg_executable() or 'پیدا نشد'}")
    if not ok:
        print("نتیجه: نصب ناقص است. requirements.txt را نصب کنید یا نسخه‌ی کامل برنامه را دوباره نصب کنید.")
        return 1
    print("نتیجه: همه‌چیز آماده است.")
    return 0


def cli_download(target: str) -> int:
    if target == "all-fa":
        targets = ["persian_tts"] + [k for k, m in PIPER_VOICE_CATALOG.items() if m["lang"] == "fa"]
    elif target == "all":
        targets = ["persian_tts"] + list(PIPER_VOICE_CATALOG.keys())
    else:
        targets = [target]
    failed = 0
    for t in targets:
        print(f"دانلود {t} ...", flush=True)
        _download_tasks[t] = {"target": t, "status": "downloading", "percent": 0, "message": ""}
        _worker_download_model(t)
        print("  " + _download_tasks[t]["message"], flush=True)
        failed += _download_tasks[t]["status"] != "completed"
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=f"آواکتاب استودیو {APP_VERSION} — تبدیل متن و سند فارسی به فایل صوتی")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION}")
    parser.add_argument("--host", default=None, help="آدرس میزبان (پیش‌فرض از config.ini)")
    parser.add_argument("--port", type=int, default=None, help="پورت اجرا (پیش‌فرض از config.ini)")
    parser.add_argument("--lan", action="store_true", help="دسترسی از سایر رایانه‌های شبکه (0.0.0.0)")
    parser.add_argument("--no-browser", action="store_true", help="مرورگر خودکار باز نشود")
    parser.add_argument("--check", action="store_true", help="فقط بررسی نصب و وابستگی‌ها")
    parser.add_argument(
        "--download-model",
        choices=["persian_tts", "all-fa", "all"] + list(PIPER_VOICE_CATALOG.keys()),
        help="دانلود مدل‌ها (برای آماده‌سازی بسته‌ی آفلاین روی رایانه‌ی دارای اینترنت)",
    )
    parser.add_argument("--download-piper-voice", choices=list(PIPER_VOICE_CATALOG.keys()), help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.check:
        sys.exit(run_self_check())

    if args.download_model or args.download_piper_voice:
        sys.exit(cli_download(args.download_model or args.download_piper_voice))

    host = args.host or ("0.0.0.0" if (args.lan or CONFIG.getboolean("server", "lan_access", fallback=False))
                         else CONFIG.get("server", "host", fallback="127.0.0.1"))
    port = args.port or CONFIG.getint("server", "port", fallback=8000)
    if not _port_is_free(host, port):
        if CONFIG.getboolean("server", "auto_port", fallback=True):
            new_port = next((p for p in range(port + 1, port + 21) if _port_is_free(host, p)), None)
            if new_port is None:
                print(f"[خطا] پورت {port} و ۲۰ پورت بعدی اشغال هستند. شاید برنامه از قبل باز است.", file=sys.stderr)
                sys.exit(2)
            print(f"[توجه] پورت {port} اشغال بود؛ برنامه روی پورت {new_port} اجرا می‌شود.")
            port = new_port
        else:
            print(f"[خطا] پورت {port} اشغال است. شاید برنامه از قبل باز است؛ یا port را در config.ini عوض کنید.",
                  file=sys.stderr)
            sys.exit(2)

    _bound_host = host
    _bound_port = port
    local_url = f"http://127.0.0.1:{port}"
    lan = get_lan_ip()
    log.info("Starting %s %s on %s:%s (root=%s)", APP_NAME, APP_VERSION, host, port, ROOT_DIR)
    print("==========================================================")
    print(f"  آواکتاب استودیو نسخه {APP_VERSION} آماده است: {local_url}")
    print(f"  مدل پارسی‌گو: {'شناسایی شد' if persian_model_ready() else 'نصب نشده'}")
    print(f"  مدل‌های Piper: {len(list_piper_models())} مدل شناسایی شد")
    if host == "0.0.0.0":
        print(f"  آدرس برای سایر رایانه‌ها/گوشی‌های شبکه (LAN): http://{lan}:{port}")
    print("  برای بستن برنامه این پنجره را ببندید.")
    print("==========================================================")
    if not args.no_browser and CONFIG.getboolean("server", "open_browser", fallback=True):
        _open_browser_when_ready(local_url, host, port)
    try:
        uvicorn.run(app, host=host, port=port, log_config=None)
    except Exception:
        log.exception("Server crashed")
        raise
