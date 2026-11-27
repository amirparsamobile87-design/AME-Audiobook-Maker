@echo off
chcp 65001 >nul
title آپلود خودکار آواکتاب استودیو روی گیت‌هاب
cd /d "%~dp0"

echo ====================================================================
echo   آپلود خودکار پروژه AvaKetab Studio در مخزن پابلیک گیت‌هاب
echo ====================================================================
echo.

where git >nul 2>nul
if %errorlevel% neq 0 (
    echo [خطا] برنامه Git روی سیستم شما نصب نیست.
    echo لطفاً ابتدا از آدرس https://git-scm.com/downloads آن را نصب کنید.
    pause
    exit /b 1
)

set /p REPO_URL="آدرس مخزن گیت‌هاب خود را وارد کنید (مثلاً https://github.com/user/AvaKetab-Studio.git): "
if "%REPO_URL%"=="" (
    echo آدرسی وارد نشد. عملیات لغو شد.
    pause
    exit /b 1
)

if not exist ".git" (
    git init
)

git add .
git commit -m "Initial release: AvaKetab Unified Studio v4.2"
git branch -M main

git remote remove origin >nul 2>nul
git remote add origin "%REPO_URL%"

echo.
echo در حال ارسال فایل‌ها به گیت‌هاب... (در صورت باز شدن پنجره ورود، Authorize را بزنید)
git push -u origin main

echo.
echo ====================================================================
echo   عملیات به پایان رسید! صفحه مخزن خود را در گیت‌هاب رفرش کنید.
echo ====================================================================
pause
