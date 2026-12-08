# 🎧 آواکتاب استودیو (AvaKetab Studio)

تبدیل کتاب فارسی (`PDF`، `EPUB`، `DOCX`، `TXT`) به کتاب صوتی — **یک رابط، دو حالت اجرا**:

| حالت | چطور اجرا می‌شود | چه چیزی می‌دهد |
| :-- | :-- | :-- |
| **بدون سرور** (GitHub Pages یا باز کردن `index.html`) | فقط مرورگر | Piper (۵ صدای فارسی) و MMS داخل مرورگر، راوی گوگل، صدای مرورگر، خروجی MP3/WAV/ZIP + زیرنویس، ساخت خودکار کل کتاب، نشانک، هایلایت، تایمر خواب |
| **با سرور محلی** (`start_avaketab`) | Python + FastAPI روی کامپیوتر شما | همه‌ی موارد بالا **به‌علاوه‌ی** پارسی‌گو (لحن طبیعی‌تر + کلون صدا)، Piper بومی سریع، مسترینگ −۱۶٫۵ LUFS، خروجی **M4B فصل‌بندی‌شده**، ترکیب صدای محیطی با Auto-Ducking، پادکست گفت‌وگومحور (Ollama یا موتور آفلاین)، کش دائمی، اتصال گوشی با وای‌فای |

رابط کاربری همان `index.html` است؛ هر بار که باز شود خودش سرور را پیدا می‌کند و اگر بود، تب **«سرور محلی»** سبز می‌شود.

## نصب برای کاربران (ویندوز ۱۰/۱۱، ۶۴ بیتی)
| بسته | روش استفاده |
| :-- | :-- |
| `AvaKetab-Setup-<نسخه>.exe` | نصب با یک کلیک، **بدون نیاز به دسترسی Admin** |
| `AvaKetab-Portable-<نسخه>.zip` | در یک پوشه‌ی قابل نوشتن (مثلاً `D:\AvaKetab`) باز کنید و `AvaKetab.bat` را اجرا کنید |

هر دو بسته Python اختصاصی دارند و نصب هیچ پیش‌نیازی لازم نیست. پس از نصب مدل‌های صوتی، برنامه **بدون اینترنت** کار می‌کند (کتابخانه‌ها و فونت رابط کاربری داخل پوشه‌ی `vendor` است).

- 📘 [راهنمای کاربر (کارکنان)](docs/USER_GUIDE.fa.md)
- 🛠️ [راهنمای نصب برای مدیر سیستم / IT](docs/ADMIN_GUIDE.fa.md) — شامل نصب آفلاین مدل‌ها و ساخت بسته
- English: [README.md](README.md)

## ساخت بسته (Windows PowerShell 5.1)
```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1                    # ساخت با اینترنت
powershell -ExecutionPolicy Bypass -File packaging\prepare_offline.ps1          # تهیه‌ی بسته‌ی آفلاین
powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Offline -IncludeModels
```
خروجی در پوشه‌ی `dist`: پوشه‌ی پرتابل، فایل ZIP و (در صورت نصب بودن Inno Setup 6.3+) فایل نصب‌کننده.

## اجرای نسخه‌ی سورس
```bat
install_dependencies.bat
AvaKetab.bat            :: گزینه‌ها: --lan  --check  --no-browser  --port 8080
```
- لینوکس/مک: `./start_avaketab.sh` (برای شبکه: `./start_avaketab_lan.sh`)
- تنظیمات در `config.ini`، گزارش‌ها در `logs\avaketab.log`، شماره‌ی نسخه در فایل `VERSION`.

سپس `http://127.0.0.1:8000` را باز کنید. در تب «سرور محلی ← مدیریت مدل‌ها» مدل پارسی‌گو و صداهای Piper را با یک کلیک دانلود کنید (مدل‌ها در `persian_tts/model/` و `models/piper/` ذخیره می‌شوند).

> اگر صفحه را از GitHub Pages باز کرده‌اید و سرور روی کامپیوتر خودتان است، آدرس `http://127.0.0.1:8000` را در تب سرور بنویسید و «اتصال» بزنید.
> برای M4B به ffmpeg نیاز است (بسته‌ی `imageio-ffmpeg` آن را فراهم می‌کند).

## انتشار روی GitHub Pages (حالت بدون سرور)
فقط `index.html`، `sw.js`، `manifest.json`، `icon.svg`، پوشه‌ی `vendor` و `.nojekyll` را در ریشه‌ی مخزن بگذارید و Pages را روی `main / root` فعال کنید. بقیه‌ی پوشه‌ها فقط برای سرور محلی‌اند و اگر خواستید می‌توانید آپلودشان نکنید.

## ساختار
```text
index.html              رابط یکپارچه (PWA، RTL، حالت شب) — پایه: آواکتاب ۶
sw.js, manifest.json, icon.svg
avaketab_server.py      سرور FastAPI (پارسی‌گو + Piper + مسترینگ + MP3/M4B + پادکست + دانلود مدل)
vendor/                 کتابخانه‌های JS و فونت وزیرمتن (برای کار بدون اینترنت)
AvaKetab.bat, AvaKetab-LAN.bat, install_dependencies.bat
config.default.ini, VERSION, requirements.txt, requirements-lock.txt
packaging/              build.ps1، prepare_offline.ps1، installer/AvaKetab.iss
docs/                   راهنمای کاربر و مدیر سیستم
persian_tts/            هسته‌ی ONNX و G2P پارسی‌گو + سه صدای مرجع
```

## نکته‌ها
- موتور سرور از ماژول نرمال‌ساز اعداد/تاریخ خودِ رابط استفاده می‌کند (برای جلوگیری از نرمال‌سازی دوباره، سرور با `normalize_numbers=false` صدا زده می‌شود)؛ قوانین تلفظ دلخواه شما هم روی خروجی سرور اعمال می‌شوند.
- «تبدیل فصل به پادکست»: فصل فعلی را به گفت‌وگوی دو نفره تبدیل می‌کند؛ جمله‌های مهمان داخل «...» است و با «صدای دیالوگ» خوانده می‌شود.
- سرور فقط روی `127.0.0.1` گوش می‌دهد مگر اینکه نسخه‌ی `_lan` را اجرا کنید؛ در آن حالت هر دستگاه داخل شبکه‌ی خانگی به آن دسترسی دارد.

## قدردانی
[persian_tts (پارسی‌گو)](https://github.com/nimaone/persian_tts) و [Piper TTS](https://github.com/rhasspy/piper) — هر دو متن‌باز. مجوز: MIT (فایل `LICENSE`). اجزای شخص ثالث: `THIRD_PARTY_NOTICES.md`.
