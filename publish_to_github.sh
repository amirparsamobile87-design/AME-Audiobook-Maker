#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

echo "===================================================================="
echo "  آپلود خودکار پروژه AvaKetab Studio در مخزن پابلیک گیت‌هاب"
echo "===================================================================="
read -rp "آدرس مخزن گیت‌هاب خود را وارد کنید (مثلاً https://github.com/user/AvaKetab-Studio.git): " REPO_URL

if [ -z "$REPO_URL" ]; then
  echo "آدرسی وارد نشد. عملیات لغو شد."
  exit 1
fi

if [ ! -d ".git" ]; then
  git init
fi

git add .
git commit -m "Initial release: AvaKetab Unified Studio v4.2" || true
git branch -M main
git remote remove origin 2>/dev/null || true
git remote add origin "$REPO_URL"
git push -u origin main

echo "آپلود با موفقیت انجام شد!"
