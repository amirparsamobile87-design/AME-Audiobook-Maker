# راهنمای نصب برای مدیر سیستم / واحد فناوری اطلاعات

## خلاصه
| مورد | توضیح |
| :-- | :-- |
| سیستم‌عامل | Windows 10 / 11 نسخه‌ی ۶۴ بیتی |
| دسترسی مدیر (Admin) | **لازم نیست** (نصب برای کاربر جاری در `%LOCALAPPDATA%\Programs\AvaKetab`) |
| پیش‌نیاز | ندارد؛ Python اختصاصی داخل پوشه‌ی `runtime` همراه برنامه است |
| اینترنت | برای اجرا **لازم نیست**؛ فقط برای دانلود مدل‌ها از داخل برنامه (یا از بسته‌ی آفلاین استفاده کنید) |
| فضای دیسک | حدود ۵۰۰ مگابایت بدون مدل؛ با مدل‌های فارسی حدود ۱ تا ۱٫۵ گیگابایت |
| شبکه | فقط `127.0.0.1:8000` (محلی). حالت LAN اختیاری است |

## روش ۱: نصب‌کننده (پیشنهادی)
1. فایل `AvaKetab-Setup-<نسخه>.exe` را اجرا کنید → Next → Install.
2. میان‌برها در منوی Start (و در صورت انتخاب، دسکتاپ) ساخته می‌شوند.
3. نصب بی‌صدا برای استقرار گروهی: `AvaKetab-Setup-1.0.0.exe /VERYSILENT /SUPPRESSMSGBOXES /TASKS="desktopicon"`
4. حذف: از Settings → Apps یا میان‌بر Uninstall (پوشه‌ی `exports` حفظ می‌شود).

> نصب‌کننده عمداً در پوشه‌ی کاربر نصب می‌کند چون برنامه مدل‌ها، کش و خروجی را کنار خودش ذخیره می‌کند. اگر برنامه در مسیر فقط‌خواندنی (مثل `Program Files`) کپی شود، با پیام واضح متوقف می‌شود.

## روش ۲: نسخه‌ی پرتابل (بدون نصب)
فایل `AvaKetab-Portable-<نسخه>.zip` را در مسیری قابل نوشتن (مثلاً `D:\AvaKetab`) از حالت فشرده خارج کنید و `AvaKetab.bat` را اجرا کنید. برای چند کاربر روی یک سیستم، هر کاربر نسخه‌ی خودش را داشته باشد.

## نصب مدل‌های صوتی در شبکه‌ی بدون اینترنت
مدل‌ها حجیم‌اند و ممکن است داخل بسته نباشند. سه راه:
1. **بسته‌ای که مدل‌ها را دارد:** اگر بسته با گزینه‌ی `-IncludeModels` ساخته شده باشد، کاری لازم نیست.
2. **کپی دستی:** روی رایانه‌ای با اینترنت، برنامه را اجرا کنید و از «سرور محلی ← مدیریت مدل‌ها» مدل‌ها را دانلود کنید (یا `AvaKetab.bat --download-model all-fa`). سپس این دو پوشه را به همان مسیر در سیستم مقصد کپی کنید:
   - `persian_tts\model\` (مدل پارسی‌گو)
   - `models\piper\` (صداهای Piper؛ هر صدا یک فایل `.onnx` و یک `.onnx.json`)
3. **بسته‌ی آفلاین کامل:** بخش «ساخت بسته» را ببینید.

برای جلوگیری از هرگونه تلاش اتصال به اینترنت، در `config.ini`:
```ini
[network]
allow_online_downloads = false
```

## تنظیمات (`config.ini`)
در اولین اجرا از روی `config.default.ini` ساخته می‌شود (میان‌بر Settings در منوی Start).

| کلید | پیش‌فرض | توضیح |
| :-- | :-- | :-- |
| `server.port` | `8000` | پورت؛ اگر اشغال باشد و `auto_port = true`، پورت آزاد بعدی انتخاب می‌شود |
| `server.lan_access` | `false` | `true` = دسترسی از شبکه‌ی داخلی (مثل `AvaKetab-LAN.bat`) |
| `server.open_browser` | `true` | باز شدن خودکار مرورگر |
| `paths.exports_dir` | `exports` | محل ذخیره‌ی خروجی‌ها؛ مثال: `%USERPROFILE%\Documents\AvaKetab` |
| `logging.level` | `INFO` | برای عیب‌یابی `DEBUG` بگذارید |
| `network.allow_online_downloads` | `true` | در شبکه‌ی بسته `false` |

## عیب‌یابی
- **بررسی نصب:** در پوشه‌ی برنامه `AvaKetab.bat --check` را اجرا کنید (وضعیت Python، کتابخانه‌ها، مدل‌ها و ffmpeg).
- **گزارش‌ها:** `logs\avaketab.log` (چرخشی، حداکثر ۵ مگابایت × ۳ فایل).
- **حالت LAN و فایروال:** در اولین اجرا ویندوز اجازه می‌خواهد. یا دستی: `netsh advfirewall firewall add rule name="AvaKetab" dir=in action=allow protocol=TCP localport=8000 profile=private`
- **خطای «DLL load failed» برای onnxruntime:** اسکریپت ساخت، DLLهای Visual C++ را کنار Python اختصاصی قرار می‌دهد؛ اگر روی رایانه‌ی سازنده نبودند، «Microsoft Visual C++ 2015-2022 Redistributable (x64)» را روی سیستم مقصد نصب کنید.
- **آنتی‌ویروس:** اجرای `runtime\python.exe` از پوشه‌ی کاربر ممکن است توسط برخی آنتی‌ویروس‌ها بررسی شود؛ در صورت نیاز پوشه‌ی برنامه را استثنا کنید.
- **نسخه:** فایل `VERSION` یا آدرس `http://127.0.0.1:8000/api/version`.

## ساخت بسته از روی سورس (برای توسعه‌دهنده)
پیش‌نیاز روی رایانه‌ی سازنده: Windows PowerShell 5.1 (پیش‌فرض ویندوز)، و برای ساخت نصب‌کننده [Inno Setup 6.3+](https://jrsoftware.org/isdl.php). نصب Python روی رایانه‌ی سازنده لازم نیست.

```powershell
# با اینترنت: پوشه‌ی پرتابل + ZIP + نصب‌کننده در پوشه‌ی dist
powershell -ExecutionPolicy Bypass -File packaging\build.ps1

# آماده‌سازی بسته‌ی آفلاین روی رایانه‌ی دارای اینترنت (Python + همه‌ی کتابخانه‌ها + مدل‌های فارسی)
powershell -ExecutionPolicy Bypass -File packaging\prepare_offline.ps1

# ساخت روی رایانه‌ی بدون اینترنت، همراه با مدل‌ها
powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Offline -IncludeModels
```

گزینه‌های `build.ps1`: `-Offline`، `-IncludeModels`، `-SkipInstaller`، `-SkipZip`، `-PythonVersion 3.11.9`، `-OfflineDir <مسیر>`.

خروجی‌ها:
- `dist\AvaKetab\` — پوشه‌ی پرتابل
- `dist\AvaKetab-Portable-<نسخه>.zip`
- `dist\AvaKetab-Setup-<نسخه>.exe` — فقط اگر Inno Setup نصب باشد

### نسخه‌ی سورس (بدون بسته‌سازی)
Python 3.11 (64 بیتی) نصب کنید، سپس `install_dependencies.bat` (اگر پوشه‌ی `offline\wheels` موجود باشد بدون اینترنت نصب می‌کند) و بعد `AvaKetab.bat`.

### تغییر نسخه
عدد نسخه فقط در فایل `VERSION` است؛ اسکریپت ساخت و نصب‌کننده آن را می‌خوانند. تغییرات را در `CHANGELOG.md` ثبت کنید.
